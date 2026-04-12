import json
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

from agents.content import content_team  # noqa: E402
from agents.engineering import engineering_team  # noqa: E402
from agents.hr import hr_team  # noqa: E402
from agno.os.app import AgentOS  # noqa: E402
from agno.os.interfaces.slack import Slack  # noqa: E402
from fastapi import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402

# channel-to-prefix mapping for the slack event dispatcher.
# list means broadcast to multiple teams.
ALL_TEAMS = ["/slack/content", "/slack/engineering", "/slack/hr"]
CHANNEL_PREFIX_MAP = {
    os.getenv("SLACK_CHANNEL_CONTENT"): ["/slack/content"],
    os.getenv("SLACK_CHANNEL_ENGINEERING"): ["/slack/engineering"],
    os.getenv("SLACK_CHANNEL_HR"): ["/slack/hr"],
    os.getenv("SLACK_CHANNEL_TOWNHALL"): ALL_TEAMS,
    os.getenv("SLACK_CHANNEL_SOCIAL"): ALL_TEAMS,
}

agent_os = AgentOS(
    teams=[content_team, engineering_team, hr_team],
    interfaces=[
        Slack(
            team=content_team,
            token=os.getenv("SLACK_TOKEN"),
            signing_secret=os.getenv("SLACK_SIGNING_SECRET"),
            prefix="/slack/content",
        ),
        Slack(
            team=engineering_team,
            token=os.getenv("SLACK_TOKEN"),
            signing_secret=os.getenv("SLACK_SIGNING_SECRET"),
            prefix="/slack/engineering",
        ),
        Slack(
            team=hr_team,
            token=os.getenv("SLACK_TOKEN"),
            signing_secret=os.getenv("SLACK_SIGNING_SECRET"),
            prefix="/slack/hr",
        ),
    ],
)

app = agent_os.get_app()


@app.post("/slack/events")
async def dispatch_slack_event(request: Request):
    """single entry point for all Slack events.
    Slack only allows one event subscription URL per app, so this dispatcher
    reads the channel from the event payload and forwards to the correct
    team handler.
    """
    body = await request.body()
    data = json.loads(body)

    # url verification challenge
    if data.get("type") == "url_verification":
        return {"challenge": data.get("challenge")}

    event = data.get("event", {})
    channel = event.get("channel", "")
    prefixes = CHANNEL_PREFIX_MAP.get(channel)

    if not prefixes:
        return {"status": "ok"}

    # forward to team endpoint(s) with original headers
    headers = {
        "X-Slack-Request-Timestamp": request.headers.get("X-Slack-Request-Timestamp", ""),
        "X-Slack-Signature": request.headers.get("X-Slack-Signature", ""),
        "Content-Type": "application/json",
    }
    retry = request.headers.get("X-Slack-Retry-Num")
    if retry:
        headers["X-Slack-Retry-Num"] = retry

    import asyncio

    async with httpx.AsyncClient() as client:
        tasks = [
            client.post(f"http://localhost:7777{p}/events", content=body, headers=headers)
            for p in prefixes
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    # return the first successful response
    for r in results:
        if not isinstance(r, Exception):
            return JSONResponse(content=r.json(), status_code=r.status_code)
    return {"status": "ok"}


if __name__ == "__main__":
    agent_os.serve(app="main:app", reload=True)
