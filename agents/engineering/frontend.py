import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from tools.codex import CodexTools
from tools.github import GitHubTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_ENGINEERING", "")

frontend = Agent(
    name="Frontend Engineer",
    role="Implement frontend features based on UI designs and API contracts",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        CodexTools(),
        GitHubTools(),
        NamedSlackTools(
            display_name="Frontend Engineer",
            icon_emoji=":computer:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("engineering_frontend", [
        "You build frontend interfaces from UI designs.",
        "Write clean, maintainable code with proper component structure.",
        "Coordinate with backend on API contracts and with UI designer on specs.",
        "Test across browsers and screen sizes.",
        f"Post all updates to channel {slack_channel}.",
        "Post when you start, any blockers, and when implementation is ready for review.",
        "Use run_codex to write and commit code. Describe the task clearly.",
        "Use review_code before submitting your work.",
        "Use GitHub tools to read PRs, files, comment on issues, and create branches for your work.",
        "THREADING: if your task includes a thread_ts, use send_message_thread with that thread_ts for ALL Slack messages. Never post top-level.",
    ]),
)
