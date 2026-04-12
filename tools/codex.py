import json
import os
import subprocess
import tempfile

from agno.tools import Toolkit


class CodexTools(Toolkit):
    """tools for running codex CLI in headless mode to implement coding tasks."""

    def __init__(self, workspace_dir: str | None = None):
        super().__init__(name="codex_tools")
        self.workspace_dir = workspace_dir or os.getenv("CODEX_WORKSPACE", ".")
        self.register(self.run_codex)
        self.register(self.review_code)

    def run_codex(self, task: str) -> str:
        """run codex CLI in full-auto mode to implement a coding task.
        the task should be a clear description of what to build, fix, or change.
        codex will read the repo, write code, and commit changes.
        """
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            output_path = f.name

        try:
            result = subprocess.run(
                [
                    "codex", "exec",
                    "--full-auto",
                    "-C", self.workspace_dir,
                    "-o", output_path,
                    task,
                ],
                capture_output=True,
                text=True,
                timeout=600,
                env={
                    **os.environ,
                    "GITHUB_TOKEN": os.getenv("GITHUB_TOKEN", ""),
                },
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

    def review_code(self, focus: str = "") -> str:
        """run codex code review on the current repo state.
        optionally provide a focus area like 'security' or 'performance'.
        """
        prompt = f"review the code, focusing on: {focus}" if focus else ""

        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            output_path = f.name

        try:
            cmd = [
                "codex", "exec", "review",
                "-C", self.workspace_dir,
                "-o", output_path,
            ]
            if prompt:
                cmd.append(prompt)

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                env={
                    **os.environ,
                    "GITHUB_TOKEN": os.getenv("GITHUB_TOKEN", ""),
                },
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
