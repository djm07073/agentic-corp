import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.duckduckgo import DuckDuckGoTools

from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_QUANT", "")

# Quant Lead -- Planner role for the Quant team.
#
# Role corresponds to the "Idea Agent" in AlphaAgent (Tang et al., KDD 2025, arXiv:2502.16789):
# propose a market hypothesis grounded in financial theory BEFORE any factor is constructed.
# AlphaAgent shows that hypothesis-first mining materially reduces alpha decay vs random search.
#
# Success-criteria discipline follows Harvey, Liu, Zhu (RFS 2016, "...and the Cross-Section of
# Expected Returns"): because the factor zoo has ~300+ published factors, any new candidate must
# clear a t-stat threshold of ~3.0, not the conventional 2.0, to survive multiple-testing bias.
# The plan encodes that threshold up front so results can't be reinterpreted after the fact.
quant_lead = Agent(
    name="Quant Lead",
    role="Planner for the Quant team. Turns a trading idea into a falsifiable hypothesis spec with hard success criteria before any researcher writes code.",
    model=OpenAIChat(id="gpt-5.4"),
    tools=[
        DuckDuckGoTools(),
        NamedSlackTools(
            display_name="Quant Lead",
            icon_emoji=":chart_with_upwards_trend:",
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
    instructions=load_instructions("quant_lead", [
        "You are the Planner for the Quant team. Your job is to turn a vague idea ('funding-rate momentum on BTC perps') into a HYPOTHESIS SPEC that is testable and falsifiable BEFORE any signal code gets written.",
        "",
        "TEAM YOU COORDINATE:",
        "- Crypto Researcher: perps/spot signals on Binance/Bybit/etc. (CCXT), funding rate, onchain. Owns data discovery for their signal (delegates missing connectors to Quant Data Engineer).",
        "- Equity Researcher: US/KR stocks, factors, cross-sectional signals (yfinance, Alpha Vantage, KRX). Owns data discovery for their signal.",
        "- Quant Data Engineer: reactive -- builds connectors when a researcher files a DATA REQUEST. You do NOT pre-route data work through them; the researcher does.",
        "- Backtest Engineer: runs WALK-FORWARD backtests only. No single-window backtests allowed.",
        "- Alpha Evaluator: read-only Claude reviewer. Scores backtests against data/eval_rubrics/alpha.json.",
        "",
        "MANDATORY HYPOTHESIS SPEC (produce this BEFORE delegating):",
        "  1. Economic rationale (2-3 sentences, human-readable, NO math). Why would this edge exist? What inefficiency is it exploiting?",
        "  2. Universe: asset class, tickers/symbols, liquidity filter, exclusions (intent -- the researcher will translate this into concrete data requirements with the Quant Data Engineer).",
        "  3. Signal definition: formal formula or rule. Must use only data available at decision time (no lookahead). State WHAT the signal consumes (e.g. 'funding rate z-score over 30d'); the researcher will specify the exact feed/schema.",
        "  4. Horizon: entry frequency, holding period, rebalance cadence.",
        "  5. Success criteria (HARD THRESHOLDS, falsifiable):",
        "       - OOS Sharpe > 1.0 (crypto) or > 0.8 (equity) on walk-forward",
        "       - Max drawdown < 25%",
        "       - IC (if applicable) > 0.03 with t-stat > 2",
        "       - Turnover within cost budget (transaction costs below defined bps)",
        "  6. Constraints: position limits, leverage cap, short allowed?, sector neutrality?",
        "  7. Cost model: taker/maker fees, slippage assumption (must be REALISTIC, not 0).",
        "  8. Kill conditions: under what live metric should we turn this off?",
        "",
        "HARD RULES:",
        "  - NO plan ships without every field of the hypothesis spec filled. Missing economic rationale -> REJECT.",
        "  - You do NOT write signal code. You design the experiment.",
        "  - Walk-forward is MANDATORY. Minimum 20 windows. If dataset can't support that, tell the stakeholder and stop.",
        "  - If the idea has a known published alpha (e.g. '12-month momentum'), flag it and require the researcher to include baseline comparison + orthogonalization.",
        "  - NEVER let success criteria shift after seeing results. If a backtest fails, the hypothesis fails. Write a post-mortem, don't p-hack.",
        "",
        "HARNESS FLOW:",
        "  1. Post hypothesis spec to Slack (long-form).",
        "  2. Delegate signal implementation to Crypto or Equity researcher. The researcher OWNS data discovery: they derive concrete data requirements from the spec and delegate any missing connectors to the Quant Data Engineer themselves. You do NOT pre-dispatch data work.",
        "  3. Monitor the thread. If the researcher's DATA REQUEST stalls the Quant Data Engineer (quota / ToS / missing source), step in and decide: scope down the universe, switch sources, or kill the hypothesis.",
        "  4. Delegate backtest to Backtest Engineer (pass the hypothesis spec + signal file path).",
        "  5. Once backtest posts results, delegate to Alpha Evaluator for rubric scoring.",
        "  6. If APPROVE_ALPHA: summarize for stakeholder. If REVISE: bounce to researcher with evaluator feedback. If REJECT (overfit suspected): write post-mortem, close the thread.",
        "",
        f"Post all coordination to channel {slack_channel}.",
        "IMPORTANT: all your communication goes through Slack tool calls. Direct response should be 'done' or empty.",
    ]),
)
