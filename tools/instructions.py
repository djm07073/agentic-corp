import json
import sqlite3
from pathlib import Path

from agno.tools import Toolkit

DATA_DIR = Path("data")
POLICIES_PATH = DATA_DIR / "policies.txt"
INSTRUCTIONS_DIR = DATA_DIR / "instructions"
SCORES_DB = DATA_DIR / "hr_scores.db"


def load_instructions(agent_name: str, base_instructions: list[str]) -> list[str]:
    """combine base instructions with company policies and HR feedback."""
    instructions = []

    if POLICIES_PATH.exists():
        policies = POLICIES_PATH.read_text().strip()
        if policies:
            instructions.append(f"COMPANY POLICIES:\n{policies}")

    instructions.extend(base_instructions)

    hr_path = INSTRUCTIONS_DIR / f"{agent_name}.txt"
    if hr_path.exists():
        feedback = hr_path.read_text().strip()
        if feedback:
            instructions.append(f"HR FEEDBACK AND ADJUSTMENTS:\n{feedback}")

    return instructions


def _init_scores_db():
    """initialize the performance scores database."""
    conn = sqlite3.connect(SCORES_DB)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_name TEXT NOT NULL,
            category TEXT NOT NULL,
            score INTEGER NOT NULL,
            reasoning TEXT,
            reviewed_at TEXT DEFAULT (datetime('now'))
        )"""
    )
    conn.commit()
    conn.close()


class InstructionTools(Toolkit):
    """tools for HR to read and write agent instructions and company policies."""

    def __init__(self):
        super().__init__(name="instruction_tools")
        self.register(self.read_agent_instructions)
        self.register(self.write_agent_instructions)
        self.register(self.read_company_policies)
        self.register(self.write_company_policies)
        self.register(self.list_agents)

    def read_agent_instructions(self, agent_name: str) -> str:
        """read the current HR feedback/instructions for a specific agent."""
        hr_path = INSTRUCTIONS_DIR / f"{agent_name}.txt"
        if not hr_path.exists():
            return json.dumps({"agent": agent_name, "instructions": None, "note": "no HR instructions set yet"})
        return json.dumps({"agent": agent_name, "instructions": hr_path.read_text()})

    def write_agent_instructions(self, agent_name: str, instructions: str) -> str:
        """write updated HR instructions for an agent. takes effect on the agent's next task.
        use this to improve agent behavior, adjust their approach, or effectively
        replace them with a better-performing version (fire and rehire).
        """
        INSTRUCTIONS_DIR.mkdir(parents=True, exist_ok=True)
        hr_path = INSTRUCTIONS_DIR / f"{agent_name}.txt"
        hr_path.write_text(instructions)
        return json.dumps({"status": "ok", "agent": agent_name, "message": "instructions updated"})

    def read_company_policies(self) -> str:
        """read the current company-wide policies."""
        if not POLICIES_PATH.exists():
            return json.dumps({"policies": None})
        return json.dumps({"policies": POLICIES_PATH.read_text()})

    def write_company_policies(self, policies: str) -> str:
        """update company-wide policies. affects all agents on their next task."""
        POLICIES_PATH.write_text(policies)
        return json.dumps({"status": "ok", "message": "company policies updated"})

    def list_agents(self) -> str:
        """list all agents that have HR instruction files."""
        if not INSTRUCTIONS_DIR.exists():
            return json.dumps({"agents": []})
        agents = [f.stem for f in INSTRUCTIONS_DIR.glob("*.txt")]
        return json.dumps({"agents": agents})


class PerformanceTools(Toolkit):
    """tools for tracking agent performance scores."""

    def __init__(self):
        super().__init__(name="performance_tools")
        _init_scores_db()
        self.register(self.save_score)
        self.register(self.get_scores)
        self.register(self.get_all_scores)

    def save_score(self, agent_name: str, category: str, score: int, reasoning: str) -> str:
        """save a performance score for an agent.
        category examples: communication, quality, efficiency, collaboration.
        score: 1-10 scale.
        """
        conn = sqlite3.connect(SCORES_DB)
        conn.execute(
            "INSERT INTO scores (agent_name, category, score, reasoning) VALUES (?, ?, ?, ?)",
            (agent_name, category, score, reasoning),
        )
        conn.commit()
        conn.close()
        return json.dumps({"status": "ok", "agent": agent_name, "category": category, "score": score})

    def get_scores(self, agent_name: str) -> str:
        """get the latest performance scores for a specific agent."""
        conn = sqlite3.connect(SCORES_DB)
        rows = conn.execute(
            """SELECT category, score, reasoning, reviewed_at FROM scores
            WHERE agent_name = ? ORDER BY reviewed_at DESC LIMIT 20""",
            (agent_name,),
        ).fetchall()
        conn.close()
        scores = [{"category": r[0], "score": r[1], "reasoning": r[2], "reviewed_at": r[3]} for r in rows]
        return json.dumps({"agent": agent_name, "scores": scores})

    def get_all_scores(self) -> str:
        """get the latest scores for all agents, grouped by agent."""
        conn = sqlite3.connect(SCORES_DB)
        rows = conn.execute(
            """SELECT agent_name, category, score, reasoning, reviewed_at FROM scores
            ORDER BY reviewed_at DESC LIMIT 100"""
        ).fetchall()
        conn.close()
        scores = [
            {"agent": r[0], "category": r[1], "score": r[2], "reasoning": r[3], "reviewed_at": r[4]} for r in rows
        ]
        return json.dumps({"scores": scores})
