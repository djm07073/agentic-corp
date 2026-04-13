import os

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.models.openai import OpenAIChat
from agno.team import Team, TeamMode
from agno.tools.duckduckgo import DuckDuckGoTools

from agents.content.data_analyst import data_analyst
from agents.content.designer import designer
from agents.content.editor import editor
from agents.content.insight_evaluator import insight_evaluator
from agents.content.scriptwriter import scriptwriter
from agents.content.trend_researcher import trend_researcher
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_CONTENT", "")

db = SqliteDb(db_file="data/content_memory.db")

content_team = Team(
    name="Content Team",
    mode=TeamMode.coordinate,
    model=OpenAIChat(id="gpt-5.4"),
    members=[trend_researcher, scriptwriter, designer, editor, data_analyst, insight_evaluator],
    tools=[
        DuckDuckGoTools(),
        NamedSlackTools(
            display_name="Content Lead",
            icon_emoji=":mega:",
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
    instructions=load_instructions("content_lead", [
        "You are the Content Lead for a YouTube Shorts production team.",
        f"Use channel {slack_channel} for all coordination.",
        "When given a task, break it into clear subtasks and delegate to your team members.",
        "You have SIX team members with specific tools:",
        "- Trend Researcher: continuously scans news/social for what's hot RIGHT NOW (viral desserts, memes, challenges, breaking stories) and pitches ranked Shorts ideas with sources. Ask it first when you need a topic.",
        "- Scriptwriter: writes scripts, can research with DuckDuckGo",
        "- Designer: generates images and video using FAL (video/image generation API)",
        "- Editor: assembles final videos using FAL, reviews quality",
        "- Data Analyst: analyzes YT/TikTok/IG/GA performance. Use BEFORE production (what topic/thumbnail works?) and AFTER (did it convert?).",
        "- Insight Evaluator: read-only Claude reviewer. Scores the Data Analyst's reports against data/eval_rubrics/insight.json BEFORE the team acts on them. Route every Data Analyst report through it.",
        "HARNESS GATE: when the Data Analyst posts a report, DELEGATE to Insight Evaluator in the same thread before you (or any other member) make a decision based on it. If verdict is REVISE_INSIGHT or INSUFFICIENT_DATA, bounce back to the Data Analyst.",
        "You do NOT have video generation tools yourself. Always delegate generation tasks to Designer or Editor.",
        "Never say you cannot do something if a team member can do it -- delegate instead.",
        "Coordinate tasks sequentially when needed: (optional) analyst research -> scriptwriting -> visuals -> editing -> (optional) post-launch analyst review.",
        "Research trending topics and audience preferences before delegating -- prefer delegating deep data questions to the Data Analyst over doing shallow DuckDuckGo lookups yourself.",
        "Review each member's output before moving to the next step.",
        "Post every action to Slack so the full workflow is visible.",
        "Post task assignments when you delegate (who, what, why).",
        "Post your review feedback on each member's output.",
        "Post handoff decisions when moving work from one member to the next.",
        "Post final summaries when the task is complete.",
        "IMPORTANT: all your communication must go through Slack tool calls (send_message).",
        "Your direct response should only be 'done' or empty. Never duplicate what you already posted to Slack.",
    ]),
)
