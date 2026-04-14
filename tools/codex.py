import json
import os
import subprocess
import tempfile
from pathlib import Path

from agno.tools import Toolkit

WORKSPACES_DIR = Path(os.getenv("AGENT_WORKSPACES", os.path.expanduser("~/dev/agent-workspaces")))


class CodexTools(Toolkit):
    """tools for running codex CLI in headless mode to implement coding tasks."""

    def __init__(self):
        super().__init__(name="codex_tools")
        self.register(self.run_codex)
        self.register(self.review_code)

    def _workspace_for(self, repo: str) -> str:
        """get the local workspace path for a repo."""
        repo_name = repo.split("/")[-1] if "/" in repo else repo
        return str(WORKSPACES_DIR / repo_name)

    def _build_env(self) -> dict:
        """build env for subprocess. configures git to use GITHUB_TOKEN for
        github HTTPS clones via in-memory env vars (no token written to disk).
        """
        env = {**os.environ, "GITHUB_TOKEN": os.getenv("GITHUB_TOKEN", "")}
        token = os.getenv("GITHUB_TOKEN", "")
        if token:
            # configure git via environment so the token never touches disk.
            # see: https://git-scm.com/docs/git-config#ENVIRONMENT
            env["GIT_CONFIG_COUNT"] = "1"
            env["GIT_CONFIG_KEY_0"] = f"url.https://x-access-token:{token}@github.com/.insteadOf"
            env["GIT_CONFIG_VALUE_0"] = "https://github.com/"
        return env

    def run_codex(self, task: str, repo: str = "") -> str:
        """run codex CLI in full-auto mode to implement a coding task.
        task: clear description of what to build, fix, or change.
        repo: owner/name format (e.g. 'canu0205/agentic-corp'). must be cloned first via clone_repo.
        """
        workspace = self._workspace_for(repo) if repo else os.getenv("CODEX_WORKSPACE", ".")
        if not Path(workspace).exists():
            return json.dumps({"status": "error", "message": f"workspace not found: {workspace}. clone the repo first."})

        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            output_path = f.name

        try:
            result = subprocess.run(
                [
                    "codex", "exec",
                    "--full-auto",
                    "-C", workspace,
                    "-o", output_path,
                    task,
                ],
                capture_output=True,
                text=True,
                timeout=600,
                env=self._build_env(),
            )

            try:
                with open(output_path) as f:
                    agent_output = f.read()
            except FileNotFoundError:
                agent_output = ""

            if result.returncode != 0:
                return json.dumps({
                    "status": "error",
                    "returncode": result.returncode,
                    "stderr": result.stderr[-2000:] if result.stderr else "",
                    "output": agent_output[-2000:] if agent_output else "",
                })

            return json.dumps({
                "status": "ok",
                "output": agent_output[-4000:] if agent_output else result.stdout[-4000:],
            })
        except subprocess.TimeoutExpired:
            return json.dumps({"status": "error", "message": "codex timed out after 10 minutes"})
        finally:
            try:
                os.unlink(output_path)
            except OSError:
                pass

    def review_code(self, repo: str = "", focus: str = "") -> str:
        """run codex code review on a repo.
        repo: owner/name format. must be cloned first.
        focus: optional area like 'security' or 'performance'.
        """
        workspace = self._workspace_for(repo) if repo else os.getenv("CODEX_WORKSPACE", ".")
        if not Path(workspace).exists():
            return json.dumps({"status": "error", "message": f"workspace not found: {workspace}. clone the repo first."})

        prompt = f"review the code, focusing on: {focus}" if focus else ""

        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            output_path = f.name

        try:
            cmd = [
                "codex", "exec", "review",
                "-C", workspace,
                "-o", output_path,
            ]
            if prompt:
                cmd.append(prompt)

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                env=self._build_env(),
            )

            try:
                with open(output_path) as f:
                    review_output = f.read()
            except FileNotFoundError:
                review_output = ""

            return json.dumps({
                "status": "ok" if result.returncode == 0 else "error",
                "output": review_output[-4000:] if review_output else result.stdout[-4000:],
            })
        except subprocess.TimeoutExpired:
            return json.dumps({"status": "error", "message": "review timed out after 5 minutes"})
        finally:
            try:
                os.unlink(output_path)
            except OSError:
                pass
