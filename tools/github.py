import json
import os
import subprocess
from pathlib import Path

from agno.tools import Toolkit

WORKSPACES_DIR = Path(os.getenv("AGENT_WORKSPACES", os.path.expanduser("~/dev/agent-workspaces")))


class GitHubTools(Toolkit):
    """tools for managing GitHub repos, issues, and pull requests via gh CLI."""

    def __init__(self):
        super().__init__(name="github_tools")
        self.register(self.clone_repo)
        self.register(self.list_repos)
        self.register(self.create_issue)
        self.register(self.list_issues)
        self.register(self.comment_on_issue)
        self.register(self.create_pr)
        self.register(self.list_prs)
        self.register(self.review_pr)
        self.register(self.merge_pr)
        self.register(self.get_branch_protection)
        self.register(self.set_branch_protection)
        self.register(self.run_gh_api)

    def _workspace_for(self, repo: str) -> str:
        """get the local workspace path for a repo."""
        repo_name = repo.split("/")[-1] if "/" in repo else repo
        return str(WORKSPACES_DIR / repo_name)

    def _run_gh(self, args: list[str], repo: str = "") -> dict:
        """run a gh CLI command and return parsed output."""
        cwd = self._workspace_for(repo) if repo else None
        try:
            result = subprocess.run(
                ["gh"] + args,
                capture_output=True,
                text=True,
                timeout=60,
                cwd=cwd if cwd and Path(cwd).exists() else None,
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

    def clone_repo(self, repo: str) -> str:
        """clone a GitHub repo to the agent workspace directory.
        repo should be in owner/name format, e.g. 'canu0205/agentic-corp'.
        if already cloned, pulls latest changes instead.
        """
        workspace = self._workspace_for(repo)
        WORKSPACES_DIR.mkdir(parents=True, exist_ok=True)

        if Path(workspace).exists():
            result = subprocess.run(
                ["git", "pull"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=workspace,
                env={**os.environ, "GH_TOKEN": os.getenv("GITHUB_TOKEN", "")},
            )
            return json.dumps({
                "status": "ok" if result.returncode == 0 else "error",
                "action": "pulled",
                "workspace": workspace,
                "output": result.stdout.strip() or result.stderr.strip(),
            })

        result = self._run_gh(["repo", "clone", repo, workspace])
        result["workspace"] = workspace
        result["action"] = "cloned"
        return json.dumps(result)

    def list_repos(self, owner: str = "", limit: int = 10) -> str:
        """list repos accessible to the agent's GitHub account."""
        args = ["repo", "list", "--limit", str(limit), "--json", "name,owner,visibility,updatedAt"]
        if owner:
            args.insert(2, owner)
        return json.dumps(self._run_gh(args))

    def create_issue(self, repo: str, title: str, body: str, labels: str = "") -> str:
        """create a GitHub issue. repo in owner/name format."""
        args = ["issue", "create", "--repo", repo, "--title", title, "--body", body]
        if labels:
            args += ["--label", labels]
        return json.dumps(self._run_gh(args, repo))

    def list_issues(self, repo: str, state: str = "open", limit: int = 10) -> str:
        """list GitHub issues for a repo."""
        args = ["issue", "list", "--repo", repo, "--state", state, "--limit", str(limit),
                "--json", "number,title,state,assignees,labels,createdAt"]
        return json.dumps(self._run_gh(args, repo))

    def create_pr(self, repo: str, title: str, body: str, head: str = "", base: str = "main") -> str:
        """create a pull request. repo in owner/name format."""
        args = ["pr", "create", "--repo", repo, "--title", title, "--body", body, "--base", base]
        if head:
            args += ["--head", head]
        return json.dumps(self._run_gh(args, repo))

    def list_prs(self, repo: str, state: str = "open", limit: int = 10) -> str:
        """list pull requests for a repo."""
        args = ["pr", "list", "--repo", repo, "--state", state, "--limit", str(limit),
                "--json", "number,title,state,author,createdAt,headRefName"]
        return json.dumps(self._run_gh(args, repo))

    def review_pr(self, repo: str, pr_number: int, body: str, action: str = "comment") -> str:
        """review a pull request. action: approve, request-changes, or comment."""
        args = ["pr", "review", str(pr_number), "--repo", repo, f"--{action}", "--body", body]
        return json.dumps(self._run_gh(args, repo))

    def merge_pr(self, repo: str, pr_number: int, method: str = "squash") -> str:
        """merge a pull request. method: merge, squash, or rebase."""
        args = ["pr", "merge", str(pr_number), "--repo", repo, f"--{method}", "--delete-branch"]
        return json.dumps(self._run_gh(args, repo))

    def comment_on_issue(self, repo: str, issue_number: int, body: str) -> str:
        """post a comment on a GitHub issue or pull request."""
        args = ["issue", "comment", str(issue_number), "--repo", repo, "--body", body]
        return json.dumps(self._run_gh(args, repo))

    def get_branch_protection(self, repo: str, branch: str = "main") -> str:
        """get branch protection rules for a branch."""
        return json.dumps(self._run_gh(
            ["api", f"repos/{repo}/branches/{branch}/protection", "--jq", "."],
            repo,
        ))

    def set_branch_protection(
        self,
        repo: str,
        branch: str = "main",
        require_pr: bool = True,
        required_approvals: int = 1,
        dismiss_stale_reviews: bool = True,
        require_status_checks: bool = True,
        require_up_to_date: bool = True,
        require_conversation_resolution: bool = True,
        enforce_admins: bool = True,
        block_force_push: bool = True,
        block_deletions: bool = True,
    ) -> str:
        """set branch protection rules for a branch. configures PR requirements,
        status checks, admin enforcement, and push restrictions.
        """
        body = {
            "required_pull_request_reviews": {
                "required_approving_review_count": required_approvals,
                "dismiss_stale_reviews": dismiss_stale_reviews,
            } if require_pr else None,
            "required_status_checks": {
                "strict": require_up_to_date,
                "contexts": [],
            } if require_status_checks else None,
            "enforce_admins": enforce_admins,
            "required_conversation_resolution": require_conversation_resolution,
            "restrictions": None,
            "allow_force_pushes": not block_force_push,
            "allow_deletions": not block_deletions,
        }
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/branches/{branch}/protection",
             "--method", "PUT", "--input", "-"],
            capture_output=True,
            text=True,
            input=json.dumps(body),
            timeout=60,
            env={**os.environ, "GH_TOKEN": os.getenv("GITHUB_TOKEN", "")},
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "output": result.stdout.strip()[:4000]})

    def run_gh_api(self, endpoint: str, method: str = "GET", body: str = "") -> str:
        """run an arbitrary GitHub API call via gh api. use for any GitHub
        operation not covered by other tools. endpoint is relative to
        api.github.com, e.g. 'repos/owner/repo/labels'.
        """
        args = ["api", endpoint, "--method", method]
        if body and method in ("POST", "PUT", "PATCH"):
            args += ["--input", "-"]
        result = subprocess.run(
            ["gh"] + args,
            capture_output=True,
            text=True,
            input=body if body else None,
            timeout=60,
            env={**os.environ, "GH_TOKEN": os.getenv("GITHUB_TOKEN", "")},
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "output": result.stdout.strip()[:4000]})
