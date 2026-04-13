"""gateway that dispatches Slack events and GitHub webhooks to team workers.

Slack only allows one event subscription URL per app. This lightweight
FastAPI server receives all events at /slack/events and forwards them
to the correct team worker running on its own port. It also receives
GitHub webhooks and posts to Slack when the agent account is mentioned.
"""

import asyncio
import hashlib
import hmac
import json
import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from slack_sdk import WebClient
from starlette.responses import JSONResponse

load_dotenv()

# worker URLs: configurable for Docker (service names) or local (127.0.0.1)
WORKER_URLS = {
    "content": os.getenv("WORKER_URL_CONTENT", "http://127.0.0.1:7778"),
    "engineering": os.getenv("WORKER_URL_ENGINEERING", "http://127.0.0.1:7779"),
    "hr": os.getenv("WORKER_URL_HR", "http://127.0.0.1:7780"),
    "quant": os.getenv("WORKER_URL_QUANT", "http://127.0.0.1:7781"),
}

WORKER_SLACK_PREFIX = {
    "content": "/slack/content",
    "engineering": "/slack/engineering",
    "hr": "/slack/hr",
    "quant": "/slack/quant",
}

# channel -> list of (worker_url, prefix) to forward to.
ALL_WORKERS = list(WORKER_URLS.values())
CHANNEL_WORKERS = {
    os.getenv("SLACK_CHANNEL_CONTENT"): [WORKER_URLS["content"]],
    os.getenv("SLACK_CHANNEL_ENGINEERING"): [WORKER_URLS["engineering"]],
    os.getenv("SLACK_CHANNEL_HR"): [WORKER_URLS["hr"]],
    os.getenv("SLACK_CHANNEL_QUANT"): [WORKER_URLS["quant"]],
    os.getenv("SLACK_CHANNEL_TOWNHALL"): ALL_WORKERS,
    os.getenv("SLACK_CHANNEL_SOCIAL"): ALL_WORKERS,
}

GITHUB_AGENT_USERNAME = os.getenv("GITHUB_AGENT_USERNAME", "")
GITHUB_WEBHOOK_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "")
SLACK_TOKEN = os.getenv("SLACK_TOKEN", "")
SLACK_CHANNEL_ENGINEERING = os.getenv("SLACK_CHANNEL_ENGINEERING", "")
SLACK_OWNER_USER_ID = os.getenv("SLACK_OWNER_USER_ID", "")

app = FastAPI(title="agentic-corp gateway")


@app.get("/health")
async def health():
    return {"status": "ok", "role": "gateway"}


@app.post("/slack/events")
async def dispatch_slack_event(request: Request):
    """receive all Slack events and forward to the correct team worker(s)."""
    body = await request.body()
    data = json.loads(body)

    if data.get("type") == "url_verification":
        return {"challenge": data.get("challenge")}

    event = data.get("event", {})
    channel = event.get("channel", "")
    workers = CHANNEL_WORKERS.get(channel)

    if not workers:
        return {"status": "ok"}

    headers = {
        "X-Slack-Request-Timestamp": request.headers.get("X-Slack-Request-Timestamp", ""),
        "X-Slack-Signature": request.headers.get("X-Slack-Signature", ""),
        "Content-Type": "application/json",
    }
    retry = request.headers.get("X-Slack-Retry-Num")
    if retry:
        headers["X-Slack-Retry-Num"] = retry

    # resolve worker URL -> prefix mapping
    url_to_prefix = {url: WORKER_SLACK_PREFIX[name] for name, url in WORKER_URLS.items()}

    async with httpx.AsyncClient() as client:
        tasks = []
        for worker_url in workers:
            prefix = url_to_prefix.get(worker_url, "")
            tasks.append(
                client.post(f"{worker_url}{prefix}/events", content=body, headers=headers)
            )
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for r in results:
        if not isinstance(r, Exception):
            return JSONResponse(content=r.json(), status_code=r.status_code)
    return {"status": "ok"}


def _verify_github_signature(body: bytes, signature: str) -> bool:
    """verify GitHub webhook signature."""
    if not GITHUB_WEBHOOK_SECRET:
        return True  # skip verification if no secret configured
    expected = "sha256=" + hmac.new(
        GITHUB_WEBHOOK_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def _extract_github_mention(event: str, data: dict) -> dict | None:
    """extract mention details from a GitHub webhook event. returns None if not a mention."""
    if not GITHUB_AGENT_USERNAME:
        return None

    mention = f"@{GITHUB_AGENT_USERNAME}"
    body = ""
    context = ""
    url = ""
    repo = data.get("repository", {}).get("full_name", "")
    sender = data.get("sender", {}).get("login", "")

    if event == "issues" and data.get("action") in ("opened", "edited", "assigned"):
        issue = data.get("issue", {})
        body = (issue.get("body") or "") + " " + (issue.get("title") or "")
        context = f"issue #{issue.get('number')} \"{issue.get('title')}\""
        url = issue.get("html_url", "")
        # also trigger if assigned directly
        if data.get("action") == "assigned":
            assignee = data.get("assignee", {}).get("login", "")
            if assignee == GITHUB_AGENT_USERNAME:
                body = mention  # force match

    elif event == "issue_comment":
        comment = data.get("comment", {})
        issue = data.get("issue", {})
        body = comment.get("body") or ""
        context = f"comment on issue #{issue.get('number')} \"{issue.get('title')}\""
        url = comment.get("html_url", "")

    elif event == "pull_request" and data.get("action") in ("opened", "edited", "review_requested"):
        pr = data.get("pull_request", {})
        body = (pr.get("body") or "") + " " + (pr.get("title") or "")
        context = f"PR #{pr.get('number')} \"{pr.get('title')}\""
        url = pr.get("html_url", "")
        if data.get("action") == "review_requested":
            reviewer = data.get("requested_reviewer", {}).get("login", "")
            if reviewer == GITHUB_AGENT_USERNAME:
                body = mention

    elif event == "pull_request_review_comment" or event == "pull_request_review":
        comment = data.get("comment") or data.get("review") or {}
        pr = data.get("pull_request", {})
        body = comment.get("body") or ""
        context = f"review on PR #{pr.get('number')} \"{pr.get('title')}\""
        url = comment.get("html_url", "")

    if mention.lower() not in body.lower():
        return None

    return {
        "repo": repo,
        "sender": sender,
        "context": context,
        "url": url,
        "body": body[:500],
    }


@app.post("/github/webhooks")
async def github_webhook(request: Request):
    """receive GitHub webhooks and post to #engineering when the agent account is mentioned."""
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not _verify_github_signature(body, signature):
        return JSONResponse(status_code=403, content={"error": "invalid signature"})

    event = request.headers.get("X-GitHub-Event", "")
    data = json.loads(body)

    # ping event from webhook setup
    if event == "ping":
        return {"status": "ok", "message": "pong"}

    # ignore events triggered by the agent account itself to prevent feedback loops
    sender = data.get("sender", {}).get("login", "")
    if sender == GITHUB_AGENT_USERNAME:
        return {"status": "ok", "skipped": "self-triggered"}

    mention = _extract_github_mention(event, data)
    if not mention:
        return {"status": "ok"}

    # post notification to #engineering, mention the owner, and capture the thread ts
    slack = WebClient(token=SLACK_TOKEN)
    owner_mention = f"<@{SLACK_OWNER_USER_ID}> " if SLACK_OWNER_USER_ID else ""
    slack_message = (
        f"{owner_mention}*GitHub mention in {mention['repo']}*\n"
        f">{mention['context']}\n"
        f">from @{mention['sender']}\n"
        f">{mention['url']}\n\n"
        f"{mention['body'][:300]}"
    )
    result = slack.chat_postMessage(
        channel=SLACK_CHANNEL_ENGINEERING,
        text=slack_message,
        username="GitHub",
        icon_emoji=":octocat:",
    )
    thread_ts = result["ts"]

    # trigger the engineering team directly via Agno API.
    # include the thread_ts so the team replies under the notification.
    eng_worker = WORKER_URLS["engineering"]
    owner_ref = f"<@{SLACK_OWNER_USER_ID}>" if SLACK_OWNER_USER_ID else "the owner"
    task_message = (
        f"GitHub task from @{mention['sender']} in {mention['repo']}:\n"
        f"{mention['context']}\n"
        f"URL: {mention['url']}\n\n"
        f"{mention['body'][:500]}\n\n"
        f"IMPORTANT RULES:\n"
        f"1. Use ONLY send_message_thread(channel=\"{SLACK_CHANNEL_ENGINEERING}\", thread_ts=\"{thread_ts}\", text=...) for all responses.\n"
        f"2. NEVER use send_message. Only send_message_thread with the thread_ts above.\n"
        f"3. Mention {owner_ref} in your first reply so they get notified.\n"
        f"4. Review this and take action."
    )
    # fire-and-forget: don't await since team runs take minutes
    async with httpx.AsyncClient() as client:
        try:
            await client.post(
                f"{eng_worker}/teams/engineering-team/runs",
                data={"message": task_message, "stream": "false"},
                timeout=5,
            )
        except httpx.ReadTimeout:
            pass  # expected -- the team run continues in the background

    return {"status": "ok", "mention": "forwarded to slack and engineering team"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "7777")),
    )
