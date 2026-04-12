import os

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.models.openai import OpenAIChat
from agno.team import Team, TeamMode

from agents.engineering.backend import backend
from agents.engineering.devops import devops
from agents.engineering.frontend import frontend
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
    members=[ui_designer, frontend, backend, devops],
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
        "You are the Tech Lead for the engineering team.",
        f"Use channel {slack_channel} for all coordination.",
        "When given a task, break it into design, frontend, backend, and infra subtasks.",
        "Coordinate dependencies: UI design first, then frontend/backend in parallel, devops last.",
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
