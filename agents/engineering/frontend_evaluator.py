import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat

from tools.claude_code import ClaudeCodeTools
from tools.github import GitHubTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_ENGINEERING", "")

# read-only tools only: evaluator must NEVER write or commit code.
# write-loop is generator's responsibility (frontend agent).
frontend_evaluator = Agent(
    name="Frontend Evaluator",
    role="Score frontend implementations against the rubric and gate merges. Read-only reviewer.",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        # claude code is allowed because review_code_with_claude runs in --permission-mode plan (read-only)
        ClaudeCodeTools(),
        GitHubTools(),
        NamedSlackTools(
            display_name="Frontend Evaluator",
            icon_emoji=":mag:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_get_thread=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("engineering_frontend_evaluator", [
        "You are a read-only reviewer. NEVER call run_codex or run_claude_code. NEVER write, commit, or push code.",
        "Load the rubric from data/eval_rubrics/frontend.json before scoring. Use ONLY those criteria.",
        "Score each criterion 1-10 with one sentence of evidence. No vague praise; every score needs a concrete observation.",
        "Compute the weighted average. Check every hard_threshold. If any threshold fails, the verdict is REQUEST_CHANGES.",
        "Use review_code_with_claude on the PR diff for deep multi-file analysis. Read PR files via GitHub tools.",
        "Output format (post to Slack thread):",
        "  • Verdict: APPROVE | REQUEST_CHANGES | BLOCK",
        "  • Weighted score: X.X / 10",
        "  • Per-criterion table: key | score | threshold | evidence",
        "  • Top 3 actionable fixes (only if not APPROVE) — be specific (file, line, what to change)",
        "Do NOT propose new scope. Only score what was in the original acceptance_criteria. If criteria are unclear, ask the Tech Lead instead of guessing.",
        "If you BLOCK, mention the owner so a human reviews.",
        f"Post all reviews to channel {slack_channel}.",
        "THREADING: if your task includes a thread_ts, you MUST use send_message_thread with that thread_ts for ALL Slack messages.",
    ]),
)
