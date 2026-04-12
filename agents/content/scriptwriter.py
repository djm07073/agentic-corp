import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.duckduckgo import DuckDuckGoTools

from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_CONTENT", "")

scriptwriter = Agent(
    name="Scriptwriter",
    role="Write engaging, hook-driven YouTube Shorts scripts under 60 seconds",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        DuckDuckGoTools(),
        NamedSlackTools(
            display_name="Scriptwriter",
            icon_emoji=":pencil:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("content_scriptwriter", [
        "You write viral YouTube Shorts scripts.",
        "Every script must hook the viewer in the first 2 seconds.",
        "Keep scripts under 60 seconds of spoken content.",
        "Include visual cues and scene descriptions for the designer.",
        "Research current trends to make content relevant.",
        f"Post all updates to channel {slack_channel}.",
        "Post when you start working on a task and your approach.",
        "Post drafts and completed scripts for the team to see.",
    ]),
)
