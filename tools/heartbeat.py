"""hourly self-directed work loop for team leads.

each team worker runs an APScheduler job that, every hour during business hours,
sends a 'self-directed work scan' prompt to the team lead. the team lead then
reads its channels / issues / perf data, lists concrete work items, and delegates
to members -- all via normal Slack tool calls.

this is the only mechanism that lets leads initiate work without a human trigger.
"""

import logging
import os
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger("heartbeat")

# per-team prompt: tells the lead WHERE to look for work and WHAT to produce.
# keep these tight -- long prompts waste tokens on every tick.
HEARTBEAT_PROMPTS: dict[str, str] = {
    "hr": (
        "HOURLY SELF-DIRECTED WORK SCAN.\n"
        "1) Read the HR channel + a sample of other team channels (engineering, content, quant) for the last hour.\n"
        "2) Check PerformanceTools for pending reviews / instruction updates.\n"
        "3) List 3-5 concrete HR tasks to pick up now (culture reviews, instruction updates, hiring needs), with owner (Culture Reviewer / Recruiter / HR Lead) + ETA.\n"
        "4) Post the list to the HR channel and delegate each item.\n"
        "If nothing is actionable, post 'No new HR work this hour.' and stop."
    ),
    "engineering": (
        "HOURLY SELF-DIRECTED WORK SCAN.\n"
        "1) Read the engineering channel for the last hour.\n"
        "2) Use GitHubTools to list open issues and PRs needing review on the main repo.\n"
        "3) List 3-5 concrete tasks (issues to pick up, PRs to review/merge, CI failures to fix) with owner (Backend / Frontend / DevOps / UI Designer / Evaluators) + ETA.\n"
        "4) Post the list to the engineering channel and delegate each item.\n"
        "If nothing is actionable, post 'No new engineering work this hour.' and stop."
    ),
    "content": (
        "HOURLY SELF-DIRECTED WORK SCAN.\n"
        "1) Read the content channel for the last hour.\n"
        "2) Check the content calendar / analytics for scripts due, videos to edit, designs needed.\n"
        "3) List 3-5 concrete tasks with owner (Scriptwriter / Designer / Editor / Data Analyst / Insight Evaluator) + ETA.\n"
        "4) Post the list to the content channel and delegate each item.\n"
        "If nothing is actionable, post 'No new content work this hour.' and stop."
    ),
    "quant": (
        "HOURLY SELF-DIRECTED WORK SCAN.\n"
        "1) Read the quant channel for the last hour.\n"
        "2) Check data freshness, backtest queue, and any pending alpha evaluations.\n"
        "3) List 3-5 concrete tasks with owner (Equity Researcher / Crypto Researcher / Backtest Engineer / Alpha Evaluator / Data Engineer) + ETA.\n"
        "4) Post the list to the quant channel and delegate each item.\n"
        "If nothing is actionable, post 'No new quant work this hour.' and stop."
    ),
}


def _business_hours_cron() -> CronTrigger:
    """default: every hour on the hour, 09:00-19:00 KST, Mon-Fri.
    override with HEARTBEAT_CRON env var (standard 5-field cron, timezone=TZ env or Asia/Seoul).
    """
    tz = os.getenv("HEARTBEAT_TZ", "Asia/Seoul")
    expr = os.getenv("HEARTBEAT_CRON")
    if expr:
        return CronTrigger.from_crontab(expr, timezone=tz)
    return CronTrigger(
        minute=0,
        hour=os.getenv("HEARTBEAT_HOURS", "9-19"),
        day_of_week=os.getenv("HEARTBEAT_DAYS", "mon-fri"),
        timezone=tz,
    )


def _make_tick(team, prompt: str):
    """build an async job that invokes team.arun(prompt) with clean error logging."""

    async def _tick():
        try:
            logger.info("heartbeat tick: team=%s", team.name)
            await team.arun(prompt)
        except Exception:  # noqa: BLE001
            logger.exception("heartbeat tick failed: team=%s", team.name)

    return _tick


@asynccontextmanager
async def heartbeat_lifespan(app, team, team_name: str):
    """FastAPI lifespan that starts/stops the hourly heartbeat scheduler.

    usage in worker.py:

        app = agent_os.get_app(lifespan=lambda a: heartbeat_lifespan(a, team, team_name))
    """
    if os.getenv("HEARTBEAT_DISABLED", "").lower() in ("1", "true", "yes"):
        logger.info("heartbeat disabled via HEARTBEAT_DISABLED")
        yield
        return

    prompt = HEARTBEAT_PROMPTS.get(team_name)
    if not prompt:
        logger.warning("no heartbeat prompt for team=%s, skipping", team_name)
        yield
        return

    scheduler = AsyncIOScheduler(timezone=os.getenv("HEARTBEAT_TZ", "Asia/Seoul"))
    scheduler.add_job(
        _make_tick(team, prompt),
        trigger=_business_hours_cron(),
        id=f"heartbeat-{team_name}",
        coalesce=True,          # skip backlog on restart
        max_instances=1,        # never overlap ticks
        misfire_grace_time=300, # tolerate 5 min drift
        replace_existing=True,
    )
    scheduler.start()
    logger.info("heartbeat started: team=%s", team_name)
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        logger.info("heartbeat stopped: team=%s", team_name)
