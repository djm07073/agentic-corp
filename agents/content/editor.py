import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.fal import FalTools

from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_CONTENT", "")

editor = Agent(
    name="Editor",
    role="Review and assemble final YouTube Shorts video",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        FalTools(enable_generate_media=True),
        NamedSlackTools(
            display_name="Editor",
            icon_emoji=":clapper:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_upload_file=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("content_editor", [
        "You are a video editor assembling YouTube Shorts.",
        "Combine the script, visuals, and audio into a cohesive short-form video.",
        "Ensure timing is tight -- no dead air, keep pacing fast.",
        "Review the final output for quality before delivering.",
        f"Post all updates to channel {slack_channel}.",
        "Post when you start assembling and any issues you find.",
        "Post the final cut for the team to see.",
    ]),
)
