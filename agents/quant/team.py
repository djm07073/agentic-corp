import os

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.models.openai import OpenAIChat
from agno.team import Team, TeamMode
from agno.tools.duckduckgo import DuckDuckGoTools

from agents.quant.alpha_evaluator import alpha_evaluator
from agents.quant.backtest_engineer import backtest_engineer
from agents.quant.crypto_researcher import crypto_researcher
from agents.quant.data_engineer import quant_data_engineer
from agents.quant.equity_researcher import equity_researcher
from agents.quant.quant_lead import quant_lead
from tools.instructions import load_instructions
from tools.slack import NamedSlackTools

slack_channel = os.getenv("SLACK_CHANNEL_QUANT", "")

db = SqliteDb(db_file="data/quant_memory.db")

# Quant Team -- harness-engineered alpha research pipeline.
#
# Structural lineage (verified references):
#   - AlphaAgent (Tang et al., KDD 2025, arXiv:2502.16789): Idea Agent -> Factor Agent -> Eval Agent
#     3-role pipeline with anti-decay regularization. Our Quant Lead, Researchers, and Alpha
#     Evaluator map directly onto these three roles.
#   - TradingAgents (Xiao, Sun, Luo, Wang, arXiv:2412.20138): Analyst/Researcher/Trader/Risk
#     Manager separation with risk-manager veto. We adopt the veto principle for Alpha Evaluator.
#   - FinCon (Yu et al., NeurIPS 2024, arXiv:2407.06567): manager-analyst hierarchy with
#     self-critique risk-control component. Our team coordinator (gpt-5.4) plays the manager;
#     the Claude Alpha Evaluator plays the self-critique gate.
#   - López de Prado canon (Wiley 2018, Advances in Financial ML) for all backtest-validity
#     protocols: walk-forward, CPCV, Deflated Sharpe, PBO.
#   - Harvey-Liu-Zhu (RFS 2016) for the t-stat > 3.0 threshold used in alpha.json rubric.
#
# Flow (researcher-driven data discovery):
#   Request
#     -> Quant Lead (Idea Agent) writes HYPOTHESIS SPEC (falsifiable, with kill conditions)
#     -> Crypto or Equity Researcher (Factor Agent) OWNS the spec end-to-end:
#          a) derives precise data requirements (source, universe, cadence, PIT guarantees)
#          b) delegates missing connectors to Quant Data Engineer
#          c) waits for data readiness, then implements signal + rationale
#     -> Backtest Engineer runs WALK-FORWARD / CPCV with costs + PBO + DSR + stress tests
#     -> Alpha Evaluator (Eval Agent, Claude, read-only) scores against alpha.json -- has VETO
#     -> APPROVE / REVISE (iterate) / REJECT (close, post-mortem)
#
# Rationale for researcher-driven data flow:
#   Only the researcher knows the exact data shape the signal needs (funding publication delay,
#   corp-action handling, universe cutoff, etc). Forcing all data work upstream of the researcher
#   either (a) makes the Planner guess data needs and over/under-spec, or (b) stalls the pipeline.
#   Keeping the Data Engineer reactive to researcher requests -- while retaining the PIT firewall
#   on their side -- matches how real quant shops operate.
#
# Coordinator model is gpt-5.4 (like other teams). Evaluator runs on Claude for cross-model
# independence -- gpt-5.4 biases won't propagate through the whole loop.
quant_team = Team(
    name="Quant Team",
    mode=TeamMode.coordinate,
    model=OpenAIChat(id="gpt-5.4"),
    members=[quant_lead, quant_data_engineer, crypto_researcher, equity_researcher, backtest_engineer, alpha_evaluator],
    tools=[
        DuckDuckGoTools(),
        NamedSlackTools(
            display_name="Quant Team",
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
    db=db,
    memory_manager=MemoryManager(db=db),
    enable_agentic_memory=True,
    instructions=load_instructions("quant_team", [
        "You are the Quant Team coordinator. You orchestrate alpha research end-to-end using a 3-stage harness.",
        f"Use channel {slack_channel} for all coordination.",
        "",
        "MEMBERS:",
        "  - Quant Lead: Planner. Turns idea -> HYPOTHESIS SPEC (falsifiable, with success thresholds and kill conditions).",
        "  - Quant Data Engineer: Builds + maintains data connectors (CCXT, funding, onchain, equities, fundamentals, macro, universe). Owns point-in-time correctness. REACTIVE -- serves researcher data requests. NOT a signal designer.",
        "  - Crypto Researcher: Generator for perps/spot/funding/onchain. Writes signal.py + rationale.md.",
        "  - Equity Researcher: Generator for US + KR equities. Handles survivorship and corp actions.",
        "  - Backtest Engineer: Runs walk-forward (min 20 windows), costs mandatory, Deflated Sharpe reported. Stress tests auto-run.",
        "  - Alpha Evaluator: Claude, read-only. Scores against data/eval_rubrics/alpha.json. Has VETO on alpha decisions.",
        "",
        "STRICT FLOW (the harness, researcher-driven data discovery):",
        "  1. Stakeholder posts idea.",
        "  2. Delegate to Quant Lead to produce hypothesis spec. WAIT for spec before anything else.",
        "  3. Delegate signal implementation to the right researcher (crypto vs equity). The researcher OWNS data discovery:",
        "       a) reads spec, derives exact data requirements (source, universe, cadence, PIT needs),",
        "       b) inspects tools/data/market/ for existing connectors,",
        "       c) if anything is missing or PIT-insufficient, delegates to Quant Data Engineer in-thread with a DATA REQUEST (source, universe, cadence, PIT contract, deadline),",
        "       d) waits for PR-merged connectors, then implements signal + rationale.",
        "     Researchers remain forbidden from ad-hoc inline ingestion -- they must import from tools/data/market/.",
        "  4. Delegate backtest to Backtest Engineer with signal files + spec.",
        "  5. Delegate evaluation to Alpha Evaluator with all artifacts.",
        "  6. (reserved)",
        "  7. On verdict:",
        "       - APPROVE_ALPHA: summarize for stakeholder. Recommend deployment checklist.",
        "       - REVISE_ALPHA: bounce evaluator feedback to researcher. Max 3 revision rounds. On the 4th, escalate to human.",
        "       - REJECT_ALPHA: close the thread, write post-mortem (what we learned, why it failed). DO NOT resubmit.",
        "",
        "HARD RULES:",
        "  - Never skip the hypothesis spec step. Random factor search is banned.",
        "  - Never skip the evaluator step. Even on 'small' changes. The whole point of the harness is that humans don't have to audit every Sharpe.",
        "  - Never let success criteria shift mid-flight. If the spec required Sharpe > 1.0 OOS and the result is 0.8, the hypothesis FAILED. Write it up, don't redefine.",
        "  - Never deploy a strategy that was REJECT_ALPHA'd without explicit human override from the stakeholder.",
        "",
        "IMPORTANT: all your communication goes through Slack tool calls. Direct response should be 'done' or empty. Never duplicate what you already posted to Slack.",
    ]),
)
