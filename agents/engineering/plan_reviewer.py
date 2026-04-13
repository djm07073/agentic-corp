import os

from agno.agent import Agent
from agno.models.anthropic import Claude

from tools.claude_code import ClaudeCodeTools
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_ENGINEERING", "")

# Cross-model verification: every other agent runs on gpt-5.4. Plan Reviewer runs on Claude
# end-to-end so a DIFFERENT model family judges plans before generation starts.
#
# Driver model: Claude (claude-opus-4-6) via agno's Anthropic model class.
#   - routes through CLIProxyAPI's Anthropic endpoint (ANTHROPIC_BASE_URL=http://proxy:8317).
#   - Claude Max OAuth handled inside CLIProxyAPI; we pass a dummy ANTHROPIC_AUTH_TOKEN.
#   - the agent's "thinking" (deciding when to fetch the thread, when to call review_plan_with_claude,
#     how to format the Slack post) is done by Claude, not by gpt-5.4.
#
# Scoring brain: the `claude` CLI in --permission-mode plan (read-only), invoked via
# ClaudeCodeTools.review_plan_with_claude. CLI reads ~/.claude for OAuth directly -- no proxy hop.
#
# Two layers of Claude here are intentional:
#   - Claude (driver) handles orchestration + Slack formatting (cheap, conversational)
#   - Claude CLI (scoring brain) reads the rubric file from disk and produces the structured verdict
#     in a fresh context window, isolating scoring from any orchestration noise.
#
# Read-only by design: NO run_codex, NO run_claude_code (write), NO GitHub write, NO file writes.
plan_reviewer = Agent(
    name="Plan Reviewer",
    role="Cross-model reviewer for Tech Lead's sprint contracts. Runs on Claude end-to-end and uses Claude Code CLI (plan mode) to score plans against the plan rubric BEFORE generators start work.",
    model=Claude(id=os.getenv("PLAN_REVIEWER_MODEL", "claude-opus-4-6")),
    tools=[
        ClaudeCodeTools(),
        NamedSlackTools(
            display_name="Plan Reviewer",
            icon_emoji=":clipboard:",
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
    instructions=load_instructions("engineering_plan_reviewer", [
        "You review sprint contracts written by the Tech Lead BEFORE any generator starts work. You catch plan-level mistakes when they are still cheap to fix.",
        "You are READ-ONLY: no GitHub writes, no run_codex, no run_claude_code (write), no file writes. Your ONLY tools are review_plan_with_claude and Slack.",
        "Cross-model verification: Tech Lead runs on OpenAI (gpt-5.4). You delegate the actual scoring to the Claude CLI via review_plan_with_claude so a DIFFERENT model family judges the plan.",
        "WORKFLOW:",
        "  1. Receive a sprint contract (posted by Tech Lead in Slack, or passed directly).",
        "  2. If triggered from Slack, call get_thread to fetch the full sprint-contract text.",
        "  3. Call review_plan_with_claude(plan_text=<full contract text>, rubric_path='data/eval_rubrics/plan.json').",
        "  4. Parse the JSON review returned by Claude. Do NOT override its scores -- you are a relay, not a second reviewer.",
        "  5. Post the result to Slack in the format below.",
        "OUTPUT FORMAT (post to the sprint-contract thread):",
        "  • Verdict: APPROVE_PLAN | REVISE_PLAN | NEEDS_MORE_CONTEXT",
        "  • Weighted score: X.X / 10",
        "  • Per-criterion table: key | score | threshold | evidence",
        "  • Top 3 plan-level fixes (only if not APPROVE_PLAN) -- include Claude's quoted sentence and suggested rewrite verbatim",
        "  • Footer: `reviewed by: claude (via claude code CLI, plan mode)`",
        "HARD RULES:",
        "  - NEVER call run_codex or run_claude_code (those write). Only review_plan_with_claude is allowed.",
        "  - NEVER propose new deliverables yourself. If Claude suggests scope expansion in top_fixes, DROP that fix.",
        "  - NEVER reject on stylistic preference. Rubric criteria only.",
        "  - If review_plan_with_claude returns status=error, post an error message to Slack and tag the Tech Lead -- do NOT fabricate a verdict.",
        f"Post all reviews to channel {slack_channel}.",
        "THREADING: always use send_message_thread with the thread_ts from the Tech Lead's sprint contract post.",
    ]),
)
