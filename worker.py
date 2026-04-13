"""standalone team worker. each team runs as its own process to avoid blocking other teams.

usage:
    uv run python worker.py --team content --port 7778
    uv run python worker.py --team engineering --port 7779
    uv run python worker.py --team hr --port 7780
"""

import argparse
import importlib
import os

from dotenv import load_dotenv

load_dotenv()

from agno.os.app import AgentOS  # noqa: E402
from agno.os.interfaces.slack import Slack  # noqa: E402

from tools.heartbeat import heartbeat_lifespan  # noqa: E402

TEAM_REGISTRY = {
    "content": {
        "import": ("agents.content", "content_team"),
        "prefix": "/slack/content",
    },
    "engineering": {
        "import": ("agents.engineering", "engineering_team"),
        "prefix": "/slack/engineering",
    },
    "hr": {
        "import": ("agents.hr", "hr_team"),
        "prefix": "/slack/hr",
    },
    "quant": {
        "import": ("agents.quant", "quant_team"),
        "prefix": "/slack/quant",
    },
}


def load_team(name: str):
    """dynamically import a team by name."""
    cfg = TEAM_REGISTRY[name]
    module_path, attr = cfg["import"]
    module = importlib.import_module(module_path)
    return getattr(module, attr)


def create_app(team_name: str):
    cfg = TEAM_REGISTRY[team_name]
    team = load_team(team_name)

    agent_os = AgentOS(
        teams=[team],
        interfaces=[
            Slack(
                team=team,
                token=os.getenv("SLACK_TOKEN"),
                signing_secret=os.getenv("SLACK_SIGNING_SECRET"),
                prefix=cfg["prefix"],
            ),
        ],
    )
    app = agent_os.get_app()

    # hourly self-directed work loop for the team lead.
    # see tools/heartbeat.py. override schedule with HEARTBEAT_CRON / HEARTBEAT_HOURS /
    # HEARTBEAT_DAYS / HEARTBEAT_TZ, or disable with HEARTBEAT_DISABLED=1.
    app.router.lifespan_context = lambda a: heartbeat_lifespan(a, team, team_name)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a team worker")
    parser.add_argument("--team", required=True, choices=TEAM_REGISTRY.keys())
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()

    import uvicorn

    app = create_app(args.team)
    uvicorn.run(
        app,
        host=os.getenv("HOST", "127.0.0.1"),
        port=args.port,
        timeout_graceful_shutdown=300,  # wait up to 5 min for in-flight tasks
    )
