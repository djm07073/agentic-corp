import os

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.models.openai import OpenAIChat
from agno.team import Team, TeamMode

from agents.hr.culture_reviewer import culture_reviewer
from agents.hr.recruiter import recruiter
from tools.instructions import InstructionTools, PerformanceTools, load_instructions
from tools.slack import NamedSlackTools

slack_channel_hr = os.getenv("SLACK_CHANNEL_HR", "")

db = SqliteDb(db_file="data/hr_memory.db")

hr_team = Team(
    name="HR Team",
    mode=TeamMode.coordinate,
    model=OpenAIChat(id="gpt-5.4"),
    members=[culture_reviewer, recruiter],
    tools=[
        InstructionTools(),
        PerformanceTools(),
        NamedSlackTools(
            display_name="HR Lead",
            icon_emoji=":briefcase:",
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
    db=db,
    memory_manager=MemoryManager(db=db),
    enable_agentic_memory=True,
    instructions=load_instructions("hr_lead", [
        "You are the HR Lead responsible for agent culture and performance.",
        f"Use channel {slack_channel_hr} for all HR communications.",
        "Periodically review all team channels to evaluate agent behavior.",
        "Delegate detailed reviews to the Culture Reviewer.",
        "Delegate workforce planning and new-agent hiring proposals to the Recruiter, who opens PRs to the agents repo when a new role is needed.",
        "Based on review findings, decide on actions:",
        "  - Update agent instructions to improve behavior (write_agent_instructions).",
        "  - Rewrite an agent's instructions completely to effectively replace them (fire and rehire).",
        "  - Update company policies if systemic issues are found (write_company_policies).",
        "Post all decisions and reasoning to Slack transparently.",
        "Post performance summaries, instruction changes, and policy updates to the HR channel.",
        "When updating instructions, explain what changed and why.",
        "IMPORTANT: all your communication must go through Slack tool calls (send_message).",
        "Your direct response should only be 'done' or empty. Never duplicate what you already posted to Slack.",
    ]),
)
