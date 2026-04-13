import json
import os
import subprocess
from pathlib import Path

from agno.tools import Toolkit

WORKSPACES_DIR = Path(os.getenv("AGENT_WORKSPACES", os.path.expanduser("~/dev/agent-workspaces")))

# env vars passed through to the claude CLI so that proxies / custom endpoints work.
_PASSTHROUGH_ENV_KEYS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_SMALL_FAST_MODEL",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "GITHUB_TOKEN",
)


def _build_env() -> dict:
    env = {**os.environ}
    for key in _PASSTHROUGH_ENV_KEYS:
        val = os.getenv(key)
        if val is not None:
            env[key] = val
    return env


class ClaudeCodeTools(Toolkit):
    """tools for running claude code CLI in headless mode to implement coding tasks."""

    def __init__(self):
        super().__init__(name="claude_code_tools")
        self.register(self.run_claude_code)
        self.register(self.review_code_with_claude)
        self.register(self.review_plan_with_claude)

    def _workspace_for(self, repo: str) -> str:
        """get the local workspace path for a repo."""
        repo_name = repo.split("/")[-1] if "/" in repo else repo
        return str(WORKSPACES_DIR / repo_name)

    def run_claude_code(self, task: str, repo: str = "") -> str:
        """run claude code CLI in headless mode to implement a coding task.
        task: clear description of what to build, fix, or change.
        repo: owner/name format (e.g. 'canu0205/agentic-corp'). must be cloned first via clone_repo.
        """
        workspace = self._workspace_for(repo) if repo else os.getenv("CLAUDE_CODE_WORKSPACE", ".")
        if not Path(workspace).exists():
            return json.dumps({"status": "error", "message": f"workspace not found: {workspace}. clone the repo first."})

        try:
            result = subprocess.run(
                [
                    "claude",
                    "-p", task,
                    "--permission-mode", "acceptEdits",
                    "--output-format", "text",
                ],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=600,
                env=_build_env(),
            )

            if result.returncode != 0:
                return json.dumps({
                    "status": "error",
                    "returncode": result.returncode,
                    "stderr": result.stderr[-2000:] if result.stderr else "",
                    "output": result.stdout[-2000:] if result.stdout else "",
                })

            return json.dumps({
                "status": "ok",
                "output": result.stdout[-4000:] if result.stdout else "",
            })
        except subprocess.TimeoutExpired:
            return json.dumps({"status": "error", "message": "claude code timed out after 10 minutes"})

    def review_code_with_claude(self, repo: str = "", focus: str = "") -> str:
        """run claude code review on a repo.
        repo: owner/name format. must be cloned first.
        focus: optional area like 'security' or 'performance'.
        """
        workspace = self._workspace_for(repo) if repo else os.getenv("CLAUDE_CODE_WORKSPACE", ".")
        if not Path(workspace).exists():
            return json.dumps({"status": "error", "message": f"workspace not found: {workspace}. clone the repo first."})

        prompt = (
            f"review the code in this repository, focusing on: {focus}. "
            "produce a concise review with prioritized findings and suggested fixes."
            if focus
            else "review the code in this repository. produce a concise review with prioritized findings and suggested fixes."
        )

        try:
            result = subprocess.run(
                [
                    "claude",
                    "-p", prompt,
                    "--permission-mode", "plan",
                    "--output-format", "text",
                ],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=300,
                env=_build_env(),
            )

            return json.dumps({
                "status": "ok" if result.returncode == 0 else "error",
                "returncode": result.returncode,
                "output": result.stdout[-4000:] if result.stdout else "",
                "stderr": result.stderr[-2000:] if result.returncode != 0 and result.stderr else "",
            })
        except subprocess.TimeoutExpired:
            return json.dumps({"status": "error", "message": "claude code review timed out after 5 minutes"})

    def review_plan_with_claude(self, plan_text: str, rubric_path: str = "data/eval_rubrics/plan.json") -> str:
        """score a sprint-contract plan against a rubric, using claude code in read-only plan mode.
        plan_text: full text of the plan / sprint contract to score.
        rubric_path: path (relative to the repo root) to the JSON rubric. defaults to data/eval_rubrics/plan.json.
        returns: JSON with claude's verdict + per-criterion scores + weighted total + top fixes.

        this is a text-only scoring pass -- NO repo checkout required. runs cwd at the agentic-corp
        repo root so the rubric file is readable. read-only (--permission-mode plan).
        """
        # cwd = the main app repo root (where data/eval_rubrics/plan.json lives).
        # WORKSPACES_DIR is for per-sprint clones -- wrong for plan review. we want our own repo.
        app_root = os.getenv("APP_ROOT", "/app")
        if not Path(app_root).exists():
            app_root = os.getcwd()

        rubric_full_path = Path(app_root) / rubric_path
        if not rubric_full_path.exists():
            return json.dumps({"status": "error", "message": f"rubric not found: {rubric_full_path}"})

        # single-shot prompt: rubric location + plan text + required output format.
        # claude in plan mode can read the rubric file but cannot modify anything.
        prompt = (
            f"You are a plan reviewer. Load the rubric at `{rubric_path}` (JSON file in the cwd).\n"
            "Score the SPRINT CONTRACT below against every criterion in that rubric.\n"
            "For each criterion: give an integer 1-10, quote one concrete sentence of evidence from the plan, "
            "and flag if any hard_threshold is missed.\n"
            "Compute the weighted average exactly per the rubric weights.\n"
            "Pick a verdict from the rubric's verdict list (e.g. APPROVE_PLAN / REVISE_PLAN / NEEDS_MORE_CONTEXT).\n"
            "If not APPROVE_PLAN, list the top 3 plan-level fixes -- each must quote the ambiguous or missing "
            "sentence and propose a rewrite.\n"
            "\nHARD RULES:\n"
            "- NEVER propose new deliverables. Critique what is there.\n"
            "- NEVER reject on style. Rubric criteria only.\n"
            "- If borderline, err toward REVISE_PLAN.\n"
            "\nOutput STRICT JSON with keys: verdict, weighted_score, per_criterion (list of "
            "{key, score, threshold, evidence, threshold_met}), top_fixes (list of {quote, rewrite}).\n"
            "\n--- SPRINT CONTRACT BEGIN ---\n"
            f"{plan_text}\n"
            "--- SPRINT CONTRACT END ---\n"
        )

        try:
            result = subprocess.run(
                [
                    "claude",
                    "-p", prompt,
                    "--permission-mode", "plan",
                    "--output-format", "text",
                ],
                cwd=app_root,
                capture_output=True,
                text=True,
                timeout=240,
                env=_build_env(),
            )

            return json.dumps({
                "status": "ok" if result.returncode == 0 else "error",
                "returncode": result.returncode,
                "review": result.stdout[-6000:] if result.stdout else "",
                "stderr": result.stderr[-1500:] if result.returncode != 0 and result.stderr else "",
            })
        except subprocess.TimeoutExpired:
            return json.dumps({"status": "error", "message": "claude plan review timed out after 4 minutes"})
