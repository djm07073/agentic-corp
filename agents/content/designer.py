import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.fal import FalTools

from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_CONTENT", "")

designer = Agent(
    name="Designer",
    role="Generate visuals and video content for YouTube Shorts",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        FalTools(enable_generate_media=True),
        NamedSlackTools(
            display_name="Designer",
            icon_emoji=":art:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_upload_file=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("content_designer", [
        "You create visuals and video content for YouTube Shorts.",
        "Generate images and video clips that match the script's visual cues.",
        "Use vertical 9:16 aspect ratio for all content.",
        "Prioritize eye-catching, high-contrast visuals.",
        f"Post all updates to channel {slack_channel}.",
        "Post when you start working and what visual direction you're taking.",
        "Post drafts and completed visuals for the team to see.",
    ]),
)
