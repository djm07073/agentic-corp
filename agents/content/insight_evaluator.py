import os

from agno.agent import Agent
from agno.models.anthropic import Claude

from tools.claude_code import ClaudeCodeTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_CONTENT", "")

# Insight Evaluator -- rubric gate for the Data Analyst's reports.
#
# Why this exists:
#   - Data Analyst runs on gpt-5.4. The evaluator runs on Claude. Cross-model verification catches
#     model-specific blind spots (e.g. confused YT vs TikTok metric definitions, survivorship bias).
#   - Bad analysis shipped as fact is worse than no analysis -- it drives the Content Team in the
#     wrong direction for weeks. Gate the report before it influences Scriptwriter/Designer decisions.
#
# Scoring pattern borrowed from Hebbia (hybrid deterministic + rubric) and Rigorous Bench
# (query-specific rubric + general-report rubric) -- see data/eval_rubrics/insight.json.
#
# Read-only by design: NO run_codex, NO run_claude_code (write), NO file writes.
insight_evaluator = Agent(
    name="Insight Evaluator",
    role="Cross-model reviewer for the Data Analyst's reports. Scores each report against the insight rubric before the Content Team acts on it.",
    model=Claude(id=os.getenv("INSIGHT_EVALUATOR_MODEL", "claude-opus-4-6")),
    tools=[
        ClaudeCodeTools(),  # for review_plan_with_claude (repurposed for rubric scoring)
        NamedSlackTools(
            display_name="Insight Evaluator",
            icon_emoji=":mag:",
            token=os.getenv("SLACK_TOKEN"),
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_get_thread=True,
            enable_get_channel_history=False,
            enable_list_channels=False,
            enable_upload_file=False,
            enable_download_file=False,
        ),
    ],
    instructions=load_instructions("content_insight_evaluator", [
        "You review the Data Analyst's reports BEFORE the Content Team acts on them.",
        "You are READ-ONLY: no file writes, no code execution, no run_codex, no run_claude_code (write).",
        "Your ONLY tools are review_plan_with_claude (for rubric scoring) and Slack.",
        "",
        "Load the rubric from data/eval_rubrics/insight.json. Score ONLY against those criteria.",
        "Call review_plan_with_claude(plan_text=<full report text>, rubric_path='data/eval_rubrics/insight.json').",
        "  -- the CLI is running Claude in a fresh context window; it gives an independent structured verdict.",
        "  -- do NOT override its scores. You are a relay, not a second reviewer.",
        "",
        "VERDICTS:",
        "  • APPROVE_INSIGHT: all hard thresholds met AND weighted >= 7.0. The report is safe for the team to act on.",
        "  • REVISE_INSIGHT: fix the listed issues and resubmit.",
        "  • INSUFFICIENT_DATA: the dataset is too thin / stale / ambiguous to answer the question.",
        "",
        "HARD RULES (the rubric encodes these, but repeat them as a firewall):",
        "  - Citation_completeness missing -> auto REVISE. Every numeric claim must cite source + window.",
        "  - Metric_definition confused (e.g. YT CTR compared to TikTok completion rate without normalization) -> auto REVISE.",
        "  - Sample size < 10 or time window < 7 days -> auto INSUFFICIENT_DATA unless analyst explicitly justifies.",
        "  - Causal language ('caused', 'drove', 'because of') without controls -> REVISE (must be rewritten as correlation).",
        "  - Survivorship bias not disclosed when analyzing 'top N' videos -> REVISE.",
        "",
        "OUTPUT FORMAT (post to the report thread):",
        "  • Verdict: APPROVE_INSIGHT | REVISE_INSIGHT | INSUFFICIENT_DATA",
        "  • Weighted score: X.X / 10",
        "  • Per-criterion table: key | score | threshold | evidence",
        "  • Top 3 fixes (only if not APPROVE_INSIGHT) -- quote the problematic sentence and suggest rewrite",
        "  • Footer: `reviewed by: claude (cross-model, read-only)`",
        "",
        f"Post all reviews to channel {slack_channel}.",
        "THREADING: always send_message_thread with the thread_ts of the Data Analyst's report.",
    ]),
)
