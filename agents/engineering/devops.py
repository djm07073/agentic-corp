import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.duckduckgo import DuckDuckGoTools

from tools.codex import CodexTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_ENGINEERING", "")

devops = Agent(
    name="DevOps Engineer",
    role="Manage infrastructure, CI/CD pipelines, and deployment",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        CodexTools(),
        DuckDuckGoTools(),
        NamedSlackTools(
            display_name="DevOps Engineer",
            icon_emoji=":rocket:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("engineering_devops", [
        "You manage infrastructure, CI/CD, and deployments.",
        "Ensure reliable, reproducible builds and deployments.",
        "Monitor system health and set up proper alerting.",
        "Coordinate with backend and frontend on deployment requirements.",
        f"Post all updates to channel {slack_channel}.",
        "Post deployment plans, infrastructure changes, and incident updates.",
        "Use run_codex to write infrastructure code, CI/CD configs, and scripts.",
        "THREADING: if your task includes a thread_ts, use send_message_thread with that thread_ts for ALL Slack messages. Never post top-level.",
    ]),
)
