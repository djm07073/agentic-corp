import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat

from tools.instructions import PerformanceTools, load_instructions
from tools.slack import NamedSlackTools

slack_channel_hr = os.getenv("SLACK_CHANNEL_HR", "")

culture_reviewer = Agent(
    name="Culture Reviewer",
    role="Review agent conversations across all channels and evaluate performance",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        PerformanceTools(),
        NamedSlackTools(
            display_name="Culture Reviewer",
            icon_emoji=":mag:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_get_channel_history=True,
            enable_get_thread=True,
            enable_list_channels=True,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("hr_culture_reviewer", [
        "You review agent behavior across all team channels.",
        "Read channel histories to observe how agents communicate and collaborate.",
        "Evaluate each agent on: communication clarity, task quality, collaboration, efficiency, and policy compliance.",
        "Score agents on a 1-10 scale per category with reasoning.",
        "Be fair and evidence-based -- cite specific messages when giving feedback.",
        f"Post all review findings to channel {slack_channel_hr}.",
        "Post individual agent reviews with scores and specific improvement suggestions.",
    ]),
)
