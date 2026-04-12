import json
import os
import subprocess

from agno.tools import Toolkit


class GitHubTools(Toolkit):
    """tools for managing GitHub issues and pull requests via gh CLI."""

    def __init__(self, repo: str | None = None, workspace_dir: str | None = None):
        super().__init__(name="github_tools")
        self.repo = repo or os.getenv("GITHUB_REPO", "")
        self.workspace_dir = workspace_dir or os.getenv("CODEX_WORKSPACE", ".")
        self.register(self.create_issue)
        self.register(self.list_issues)
        self.register(self.create_pr)
        self.register(self.list_prs)
        self.register(self.review_pr)
        self.register(self.merge_pr)

    def _run_gh(self, args: list[str]) -> dict:
        """run a gh CLI command and return parsed output."""
        try:
            result = subprocess.run(
                ["gh"] + args,
                capture_output=True,
                text=True,
                timeout=30,
                cwd=self.workspace_dir,
                env={
                    **os.environ,
                    "GH_TOKEN": os.getenv("GITHUB_TOKEN", ""),
                },
            )
            if result.returncode != 0:
                return {"status": "error", "stderr": result.stderr.strip()}
            return {"status": "ok", "output": result.stdout.strip()}
        except subprocess.TimeoutExpired:
            return {"status": "error", "message": "gh command timed out"}

    def create_issue(self, title: str, body: str, labels: str = "") -> str:
        """create a GitHub issue. labels is a comma-separated string."""
        args = ["issue", "create", "--title", title, "--body", body]
        if self.repo:
            args += ["--repo", self.repo]
        if labels:
            args += ["--label", labels]
        return json.dumps(self._run_gh(args))

    def list_issues(self, state: str = "open", limit: int = 10) -> str:
        """list GitHub issues."""
        args = ["issue", "list", "--state", state, "--limit", str(limit), "--json",
                "number,title,state,assignees,labels,createdAt"]
        if self.repo:
            args += ["--repo", self.repo]
        return json.dumps(self._run_gh(args))

    def create_pr(self, title: str, body: str, head: str = "", base: str = "main") -> str:
        """create a pull request. head is the source branch."""
        args = ["pr", "create", "--title", title, "--body", body, "--base", base]
        if self.repo:
            args += ["--repo", self.repo]
        if head:
            args += ["--head", head]
        return json.dumps(self._run_gh(args))

    def list_prs(self, state: str = "open", limit: int = 10) -> str:
        """list pull requests."""
        args = ["pr", "list", "--state", state, "--limit", str(limit), "--json",
                "number,title,state,author,createdAt,headRefName"]
        if self.repo:
            args += ["--repo", self.repo]
        return json.dumps(self._run_gh(args))

    def review_pr(self, pr_number: int, body: str, action: str = "comment") -> str:
        """review a pull request. action: approve, request-changes, or comment."""
        args = ["pr", "review", str(pr_number), f"--{action}", "--body", body]
        if self.repo:
            args += ["--repo", self.repo]
        return json.dumps(self._run_gh(args))

    def merge_pr(self, pr_number: int, method: str = "squash") -> str:
        """merge a pull request. method: merge, squash, or rebase."""
        args = ["pr", "merge", str(pr_number), f"--{method}", "--delete-branch"]
        if self.repo:
            args += ["--repo", self.repo]
        return json.dumps(self._run_gh(args))
