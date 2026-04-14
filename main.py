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
import sqlite3
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from slack_sdk import WebClient
from starlette.responses import JSONResponse

PR_THREADS_DB = Path("data/pr_threads.db")


def _init_pr_threads_db():
    """create the PR threads table if it doesn't exist. schema per issue #11:
    (repo, pr_number) composite primary key, created_at tracking.
    """
    PR_THREADS_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(PR_THREADS_DB)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS pr_threads ("
            "repo TEXT NOT NULL, "
            "pr_number INTEGER NOT NULL, "
            "thread_ts TEXT NOT NULL, "
            "created_at TEXT DEFAULT (datetime('now')), "
            "PRIMARY KEY (repo, pr_number)"
            ")"
        )
        conn.commit()
    finally:
        conn.close()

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

    elif event == "pull_request" and data.get("action") in ("opened", "edited"):
        pr = data.get("pull_request", {})
        body = (pr.get("body") or "") + " " + (pr.get("title") or "")
        context = f"PR #{pr.get('number')} \"{pr.get('title')}\""
        url = pr.get("html_url", "")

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


def get_pr_thread(repo: str, pr_number: int) -> str | None:
    """look up the Slack thread_ts for a given PR. returns None if not found
    or if DB is inaccessible (we degrade to creating a new thread rather than
    crashing the webhook)."""
    try:
        _init_pr_threads_db()
        conn = sqlite3.connect(PR_THREADS_DB)
        try:
            row = conn.execute(
                "SELECT thread_ts FROM pr_threads WHERE repo = ? AND pr_number = ?",
                (repo, pr_number),
            ).fetchone()
            return row[0] if row else None
        finally:
            conn.close()
    except Exception as e:
        print(f"warning: could not read pr_threads DB: {e}")
        return None


def save_pr_thread(repo: str, pr_number: int, thread_ts: str) -> None:
    """atomically persist a PR -> thread_ts mapping. INSERT OR REPLACE so
    concurrent review_requested webhooks don't lose updates."""
    try:
        _init_pr_threads_db()
        conn = sqlite3.connect(PR_THREADS_DB)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO pr_threads (repo, pr_number, thread_ts) "
                "VALUES (?, ?, ?)",
                (repo, pr_number, thread_ts),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"warning: could not write pr_threads DB: {e}")


def _is_review_request(event: str, data: dict) -> dict | None:
    """check if this is a PR review request for the agent account.
    returns PR details or None.
    """
    if event != "pull_request":
        return None
    if data.get("action") != "review_requested":
        return None
    reviewer = data.get("requested_reviewer", {}).get("login", "")
    if reviewer != GITHUB_AGENT_USERNAME:
        return None

    pr = data.get("pull_request", {})
    repo = data.get("repository", {}).get("full_name", "")
    return {
        "repo": repo,
        "pr_number": pr.get("number"),
        "title": pr.get("title", ""),
        "url": pr.get("html_url", ""),
        "sender": data.get("sender", {}).get("login", ""),
        "head": pr.get("head", {}).get("ref", ""),
        "base": pr.get("base", {}).get("ref", ""),
    }


async def _handle_pr_review(pr_info: dict):
    """handle a PR review request: post to Slack (or reuse thread) and trigger review."""
    slack = WebClient(token=SLACK_TOKEN)
    owner_mention = f"<@{SLACK_OWNER_USER_ID}> " if SLACK_OWNER_USER_ID else ""
    owner_ref = f"<@{SLACK_OWNER_USER_ID}>" if SLACK_OWNER_USER_ID else "the owner"
    repo = pr_info["repo"]
    pr_number = pr_info["pr_number"]
    pr_display = f"{repo}#{pr_number}"  # human-readable, not used as DB key

    # check if we already have a thread for this PR
    thread_ts = get_pr_thread(repo, pr_number)
    is_rereview = thread_ts is not None

    if is_rereview:
        # re-review: post in the existing thread
        slack.chat_postMessage(
            channel=SLACK_CHANNEL_ENGINEERING,
            text=f"{owner_mention}Re-review requested for *{pr_display}*: \"{pr_info['title']}\"\n{pr_info['url']}",
            thread_ts=thread_ts,
            username="GitHub",
            icon_emoji=":octocat:",
        )
    else:
        # first review: create a new thread
        result = slack.chat_postMessage(
            channel=SLACK_CHANNEL_ENGINEERING,
            text=(
                f"{owner_mention}*Review requested: {pr_display}*\n"
                f">\"{pr_info['title']}\"\n"
                f">from @{pr_info['sender']}\n"
                f">{pr_info['head']} -> {pr_info['base']}\n"
                f">{pr_info['url']}"
            ),
            username="GitHub",
            icon_emoji=":octocat:",
        )
        thread_ts = result["ts"]
        save_pr_thread(repo, pr_number, thread_ts)

    # trigger engineering team to review
    eng_worker = WORKER_URLS["engineering"]
    review_type = "Re-review" if is_rereview else "Review"
    task_message = (
        f"{review_type} requested for PR #{pr_info['pr_number']} in {pr_info['repo']}:\n"
        f"Title: {pr_info['title']}\n"
        f"Branch: {pr_info['head']} -> {pr_info['base']}\n"
        f"URL: {pr_info['url']}\n\n"
        f"STEPS:\n"
        f"1. Use get_pr_diff(repo=\"{pr_info['repo']}\", pr_number={pr_info['pr_number']}) to read the changes.\n"
        f"2. Review the diff for correctness, style, security, and completeness.\n"
        f"3. Post your review findings in the Slack thread.\n"
        f"4. Use review_pr(repo=\"{pr_info['repo']}\", pr_number={pr_info['pr_number']}, body=\"...\", action=\"approve\" or \"request-changes\") to submit your review on GitHub.\n"
        f"5. If requesting changes, use comment_on_issue to leave specific file-level feedback.\n\n"
        f"IMPORTANT RULES:\n"
        f"1. Use ONLY send_message_thread(channel=\"{SLACK_CHANNEL_ENGINEERING}\", thread_ts=\"{thread_ts}\", text=...) for all Slack responses.\n"
        f"2. NEVER use send_message. Only send_message_thread.\n"
        f"3. Mention {owner_ref} in your first reply.\n"
    )
    async with httpx.AsyncClient() as client:
        try:
            await client.post(
                f"{eng_worker}/teams/engineering-team/runs",
                data={"message": task_message, "stream": "false"},
                timeout=5,
            )
        except httpx.ReadTimeout:
            pass


@app.post("/github/webhooks")
async def github_webhook(request: Request):
    """receive GitHub webhooks and post to #engineering when the agent account is mentioned."""
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not _verify_github_signature(body, signature):
        return JSONResponse(status_code=403, content={"error": "invalid signature"})

    event = request.headers.get("X-GitHub-Event", "")
    data = json.loads(body)

    if event == "ping":
        return {"status": "ok", "message": "pong"}

    # ignore events triggered by the agent account itself to prevent feedback loops
    sender = data.get("sender", {}).get("login", "")
    if sender == GITHUB_AGENT_USERNAME:
        return {"status": "ok", "skipped": "self-triggered"}

    # dedicated PR review flow
    pr_info = _is_review_request(event, data)
    if pr_info:
        await _handle_pr_review(pr_info)
        return {"status": "ok", "action": "pr_review_triggered"}

    # general mention flow
    mention = _extract_github_mention(event, data)
    if not mention:
        return {"status": "ok"}

    slack = WebClient(token=SLACK_TOKEN)
    owner_mention = f"<@{SLACK_OWNER_USER_ID}> " if SLACK_OWNER_USER_ID else ""
    owner_ref = f"<@{SLACK_OWNER_USER_ID}>" if SLACK_OWNER_USER_ID else "the owner"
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

    eng_worker = WORKER_URLS["engineering"]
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
    async with httpx.AsyncClient() as client:
        try:
            await client.post(
                f"{eng_worker}/teams/engineering-team/runs",
                data={"message": task_message, "stream": "false"},
                timeout=5,
            )
        except httpx.ReadTimeout:
            pass

    return {"status": "ok", "mention": "forwarded to slack and engineering team"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "7777")),
    )
