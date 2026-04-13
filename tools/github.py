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
        # repo
        self.register(self.clone_repo)
        self.register(self.list_repos)
        self.register(self.read_file)
        self.register(self.list_files)
        self.register(self.create_branch)
        self.register(self.list_branches)
        # issues
        self.register(self.create_issue)
        self.register(self.list_issues)
        self.register(self.close_issue)
        self.register(self.comment_on_issue)
        self.register(self.assign_issue)
        self.register(self.create_label)
        self.register(self.add_labels)
        # pull requests
        self.register(self.create_pr)
        self.register(self.list_prs)
        self.register(self.get_pr_diff)
        self.register(self.review_pr)
        self.register(self.merge_pr)
        self.register(self.close_pr)
        # settings
        self.register(self.get_branch_protection)
        self.register(self.set_branch_protection)
        # escape hatch
        self.register(self.run_gh_api)

    def _workspace_for(self, repo: str) -> str:
        """get the local workspace path for a repo."""
        repo_name = repo.split("/")[-1] if "/" in repo else repo
        return str(WORKSPACES_DIR / repo_name)

    def _build_env(self) -> dict:
        """build subprocess env that authenticates both gh and git over HTTPS.
        mirrors tools/codex.py::_build_env so clone/pull calls outside codex
        also succeed (no credential helper, no on-disk token).
        """
        token = os.getenv("GITHUB_TOKEN", "")
        # preserve both GITHUB_TOKEN (codex parity) and GH_TOKEN (gh CLI).
        env = {**os.environ, "GITHUB_TOKEN": token, "GH_TOKEN": token}
        if token:
            # configure git via environment so the token never touches disk.
            # see: https://git-scm.com/docs/git-config#ENVIRONMENT
            env["GIT_CONFIG_COUNT"] = "1"
            env["GIT_CONFIG_KEY_0"] = f"url.https://x-access-token:{token}@github.com/.insteadOf"
            env["GIT_CONFIG_VALUE_0"] = "https://github.com/"
        return env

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
                env=self._build_env(),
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
                env=self._build_env(),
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

    def read_file(self, repo: str, path: str, ref: str = "") -> str:
        """read a file from a GitHub repo without cloning.
        path is relative to repo root, e.g. 'src/main.py'.
        ref is optional branch/tag/sha, defaults to the default branch.
        """
        endpoint = f"repos/{repo}/contents/{path}"
        if ref:
            endpoint += f"?ref={ref}"
        result = self._run_gh(["api", endpoint, "--jq", ".content"])
        if result.get("status") == "error":
            return json.dumps(result)
        import base64
        try:
            decoded = base64.b64decode(result["output"]).decode("utf-8")
            return json.dumps({"status": "ok", "content": decoded[:8000]})
        except Exception:
            return json.dumps(result)

    def list_files(self, repo: str, path: str = "", ref: str = "") -> str:
        """list files in a directory of a GitHub repo without cloning.
        path is relative to repo root, empty string for root.
        """
        endpoint = f"repos/{repo}/contents/{path}"
        if ref:
            endpoint += f"?ref={ref}"
        return json.dumps(self._run_gh(
            ["api", endpoint, "--jq", "[.[] | {name, type, path}]"],
        ))

    def create_branch(self, repo: str, branch: str, from_branch: str = "main") -> str:
        """create a new branch from an existing branch."""
        # get the sha of the source branch
        sha_result = self._run_gh(
            ["api", f"repos/{repo}/git/ref/heads/{from_branch}", "--jq", ".object.sha"],
        )
        if sha_result.get("status") == "error":
            return json.dumps(sha_result)
        sha = sha_result["output"]
        body = json.dumps({"ref": f"refs/heads/{branch}", "sha": sha})
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/git/refs", "--method", "POST", "--input", "-"],
            capture_output=True, text=True, input=body, timeout=60,
            env=self._build_env(),
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "branch": branch, "from": from_branch})

    def list_branches(self, repo: str, limit: int = 10) -> str:
        """list branches in a repo."""
        return json.dumps(self._run_gh(
            ["api", f"repos/{repo}/branches?per_page={limit}", "--jq", "[.[] | {name, protected}]"],
        ))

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

    def get_pr_diff(self, repo: str, pr_number: int) -> str:
        """get the diff of a pull request for code review."""
        args = ["pr", "diff", str(pr_number), "--repo", repo]
        result = self._run_gh(args, repo)
        if result.get("status") == "ok" and result.get("output"):
            result["output"] = result["output"][:8000]
        return json.dumps(result)

    def merge_pr(self, repo: str, pr_number: int, method: str = "squash") -> str:
        """merge a pull request. method: merge, squash, or rebase."""
        args = ["pr", "merge", str(pr_number), "--repo", repo, f"--{method}", "--delete-branch"]
        return json.dumps(self._run_gh(args, repo))

    def close_pr(self, repo: str, pr_number: int) -> str:
        """close a pull request without merging."""
        args = ["pr", "close", str(pr_number), "--repo", repo]
        return json.dumps(self._run_gh(args, repo))

    def close_issue(self, repo: str, issue_number: int, reason: str = "completed") -> str:
        """close a GitHub issue. reason: completed or not_planned."""
        args = ["issue", "close", str(issue_number), "--repo", repo, "--reason", reason]
        return json.dumps(self._run_gh(args, repo))

    def comment_on_issue(self, repo: str, issue_number: int, body: str) -> str:
        """post a comment on a GitHub issue or pull request."""
        args = ["issue", "comment", str(issue_number), "--repo", repo, "--body", body]
        return json.dumps(self._run_gh(args, repo))

    def assign_issue(self, repo: str, issue_number: int, assignees: str) -> str:
        """assign users to a GitHub issue. assignees is comma-separated usernames."""
        body = json.dumps({"assignees": [a.strip() for a in assignees.split(",")]})
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/issues/{issue_number}/assignees",
             "--method", "POST", "--input", "-"],
            capture_output=True, text=True, input=body, timeout=60,
            env=self._build_env(),
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "issue": issue_number, "assignees": assignees})

    def create_label(self, repo: str, name: str, color: str = "ededed", description: str = "") -> str:
        """create a label on a repo. color is hex without #, e.g. 'ff0000'."""
        body = json.dumps({"name": name, "color": color, "description": description})
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/labels", "--method", "POST", "--input", "-"],
            capture_output=True, text=True, input=body, timeout=60,
            env=self._build_env(),
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "label": name})

    def add_labels(self, repo: str, issue_number: int, labels: str) -> str:
        """add labels to an issue or PR. labels is comma-separated names."""
        body = json.dumps({"labels": [l.strip() for l in labels.split(",")]})
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/issues/{issue_number}/labels",
             "--method", "POST", "--input", "-"],
            capture_output=True, text=True, input=body, timeout=60,
            env=self._build_env(),
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "issue": issue_number, "labels": labels})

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
            env=self._build_env(),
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
            env=self._build_env(),
        )
        if result.returncode != 0:
            return json.dumps({"status": "error", "stderr": result.stderr.strip()})
        return json.dumps({"status": "ok", "output": result.stdout.strip()[:4000]})
