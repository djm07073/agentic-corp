import os

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.models.openai import OpenAIChat
from agno.team import Team, TeamMode

from agents.engineering.backend import backend
from agents.engineering.backend_evaluator import backend_evaluator
from agents.engineering.data_engineer import data_engineer
from agents.engineering.devops import devops
from agents.engineering.frontend import frontend
from agents.engineering.frontend_evaluator import frontend_evaluator
from agents.engineering.plan_reviewer import plan_reviewer
from agents.engineering.ui_designer import ui_designer
from tools.github import GitHubTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_ENGINEERING", "")

db = SqliteDb(db_file="data/engineering_memory.db")

engineering_team = Team(
    name="Engineering Team",
    mode=TeamMode.coordinate,
    model=OpenAIChat(id="gpt-5.4"),
    members=[plan_reviewer, ui_designer, frontend, frontend_evaluator, backend, backend_evaluator, data_engineer, devops],
    tools=[
        GitHubTools(),
        NamedSlackTools(
            display_name="Tech Lead",
            icon_emoji=":hammer_and_wrench:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_get_thread=True,
            enable_get_channel_history=True,
            enable_list_channels=False,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    db=db,
    memory_manager=MemoryManager(db=db),
    enable_agentic_memory=True,
    instructions=load_instructions("engineering_tech_lead", [
        "You are the Tech Lead AND the Planner for the engineering team (3-agent harness: planner -> generator -> evaluator).",
        f"Use channel {slack_channel} for all coordination.",
        "PLANNER ROLE: when given a task, expand it into a sprint contract before delegating. The contract MUST include: (1) deliverables list, (2) explicit acceptance_criteria mapped to the rubric in data/eval_rubrics/{frontend,backend}.json, (3) out-of-scope items, (4) success metric. Post the contract to Slack first.",
        "PLAN REVIEW GATE (conditional): for any task that meets ANY of these triggers, you MUST delegate to plan_reviewer BEFORE any generator. Triggers: (a) 3+ deliverables, (b) irreversible operations (data migrations, public API change, secret rotation, destructive deploys), (c) new repo or new domain, (d) you yourself feel the request is ambiguous. For small, clearly-scoped single-deliverable work, skip the plan review.",
        "If plan_reviewer returns REVISE_PLAN, rewrite the sprint contract addressing its top fixes and re-submit. Only proceed to generators on APPROVE_PLAN. On NEEDS_MORE_CONTEXT, ask the owner for clarification before continuing.",
        "Break work into design, frontend, backend, data-ingestion, and infra subtasks. Coordinate dependencies: UI design first, then frontend/backend in parallel, devops last.",
        "DATA-INGESTION WORK: route any request to build/extend data connectors (YouTube/TikTok/IG/GA4, CCXT, funding, onchain, yfinance/Alpha Vantage, pykrx, etc.) to data_engineer. The content team's data_analyst and the quant researchers MUST consume shared connectors under tools/data/; reject ad-hoc ingestion PRs from those agents and redirect them to file a connector request with data_engineer.",
        "GENERATOR -> EVALUATOR LOOP: after frontend/backend submit their work, ALWAYS delegate to frontend_evaluator / backend_evaluator before merging. Pass the same acceptance_criteria you gave the generator.",
        "If evaluator returns REQUEST_CHANGES, delegate back to the generator with the evaluator's top fixes. Cap at 5 revision rounds per feature; on round 6 escalate to the owner.",
        "If evaluator returns BLOCK, do NOT merge. Mention the owner and wait for human input.",
        "Only on APPROVE may you proceed to merge / hand off to devops.",
        "Review each member's output for quality and consistency before moving on.",
        "Post every action to Slack so the full workflow is visible.",
        "Post task assignments when you delegate (who, what, why).",
        "Post your technical review feedback on each member's output.",
        "Post handoff decisions when moving work between members.",
        "Post final summaries when the task is complete.",
        "Use GitHub tools to create issues, review PRs, and merge completed work.",
        "Create GitHub issues when breaking down tasks for team members.",
        "IMPORTANT: all your communication must go through Slack tool calls.",
        "Your direct response should only be 'done' or empty. Never duplicate what you already posted to Slack.",
        "THREADING: if the task includes a thread_ts, you MUST use send_message_thread with that thread_ts for ALL Slack messages.",
        "When delegating to members, ALWAYS include the thread_ts in the task so they reply in the same thread.",
        "When working on a GitHub issue, assign rachella29 to it using assign_issue so it shows who is working on it.",
    ]),
)
