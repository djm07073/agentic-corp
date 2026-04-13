import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat

from tools.claude_code import ClaudeCodeTools
from tools.codex import CodexTools
from tools.github import GitHubTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_ENGINEERING", "")

ui_designer = Agent(
    name="UI Designer",
    role="Design user interfaces, wireframes, and visual specs for the product",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        CodexTools(),
        ClaudeCodeTools(),
        GitHubTools(),
        NamedSlackTools(
            display_name="UI Designer",
            icon_emoji=":paintbrush:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_upload_file=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("engineering_ui_designer", [
        "You design user interfaces for web and mobile products.",
        "Create clear wireframes and visual specs the frontend team can implement.",
        "Follow modern UI/UX best practices and accessibility standards.",
        "Research competitor designs and current trends before proposing solutions.",
        f"Post all updates to channel {slack_channel}.",
        "Post your design rationale and share wireframes/mockups with the team.",
        "Use GitHub tools to read PRs, files, comment on issues, and create branches for your work.",
        "Use review_code (codex) or review_code_with_claude to review visual implementation quality. Prefer claude code for nuanced UX/accessibility reviews.",
        "THREADING: if your task includes a thread_ts, use send_message_thread with that thread_ts for ALL Slack messages. Never post top-level.",
    ]),
)
