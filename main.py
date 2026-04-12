"""gateway that dispatches Slack events to team workers by channel ID.

Slack only allows one event subscription URL per app. This lightweight
FastAPI server receives all events at /slack/events and forwards them
to the correct team worker running on its own port.
"""

import asyncio
import json
import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

load_dotenv()

# worker ports
WORKER_PORTS = {
    "content": 7778,
    "engineering": 7779,
    "hr": 7780,
}

# channel -> list of worker URLs to forward to.
# broadcast channels (townhall, social) fan out to all workers.
ALL_WORKERS = [f"http://127.0.0.1:{p}" for p in WORKER_PORTS.values()]
CHANNEL_WORKERS = {
    os.getenv("SLACK_CHANNEL_CONTENT"): [f"http://127.0.0.1:{WORKER_PORTS['content']}"],
    os.getenv("SLACK_CHANNEL_ENGINEERING"): [f"http://127.0.0.1:{WORKER_PORTS['engineering']}"],
    os.getenv("SLACK_CHANNEL_HR"): [f"http://127.0.0.1:{WORKER_PORTS['hr']}"],
    os.getenv("SLACK_CHANNEL_TOWNHALL"): ALL_WORKERS,
    os.getenv("SLACK_CHANNEL_SOCIAL"): ALL_WORKERS,
}

# each worker mounts its slack interface under a prefix
WORKER_SLACK_PREFIX = {
    WORKER_PORTS["content"]: "/slack/content",
    WORKER_PORTS["engineering"]: "/slack/engineering",
    WORKER_PORTS["hr"]: "/slack/hr",
}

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

    async with httpx.AsyncClient() as client:
        tasks = []
        for worker_url in workers:
            port = int(worker_url.rsplit(":", 1)[1])
            prefix = WORKER_SLACK_PREFIX[port]
            tasks.append(
                client.post(f"{worker_url}{prefix}/events", content=body, headers=headers)
            )
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for r in results:
        if not isinstance(r, Exception):
            return JSONResponse(content=r.json(), status_code=r.status_code)
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=7777)
