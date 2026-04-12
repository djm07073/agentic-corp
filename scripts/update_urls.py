"""auto-update Slack and GitHub webhook URLs after ngrok restarts.

reads the current ngrok public URL from the ngrok API (localhost:4040),
then updates:
  1. Slack app event subscription URL via the manifest API (with token rotation)
  2. GitHub repo webhook URL via the gh CLI

requires these env vars:
  SLACK_APP_ID                - Slack app ID
  SLACK_CONFIG_TOKEN          - Slack app configuration access token
  SLACK_CONFIG_REFRESH_TOKEN  - Slack app configuration refresh token
  GITHUB_WEBHOOK_REPO         - repo with the webhook (e.g. canu0205/agentic-corp)
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def get_ngrok_url(retries: int = 10) -> str:
    """get the public ngrok URL from the local ngrok API."""
    for i in range(retries):
        try:
            resp = httpx.get("http://localhost:4040/api/tunnels", timeout=3)
            tunnels = resp.json().get("tunnels", [])
            for t in tunnels:
                if t.get("proto") == "https":
                    return t["public_url"]
            if tunnels:
                return tunnels[0]["public_url"]
        except Exception:
            pass
        if i < retries - 1:
            time.sleep(2)
    print("error: could not get ngrok URL from localhost:4040")
    sys.exit(1)


def _rotate_slack_token() -> str | None:
    """refresh the Slack config token and update .env with new tokens."""
    refresh_token = os.getenv("SLACK_CONFIG_REFRESH_TOKEN", "")
    if not refresh_token:
        return None

    resp = httpx.post(
        "https://slack.com/api/tooling.tokens.rotate",
        data={"refresh_token": refresh_token, "grant_type": "refresh_token"},
        timeout=10,
    )
    data = resp.json()
    if not data.get("ok"):
        print(f"error: token rotation failed: {data.get('error')}")
        return None

    new_access = data["token"]
    new_refresh = data["refresh_token"]

    # update .env file with new tokens
    if ENV_PATH.exists():
        content = ENV_PATH.read_text()
        old_access = os.getenv("SLACK_CONFIG_TOKEN", "")
        if old_access and old_access in content:
            content = content.replace(old_access, new_access)
        if refresh_token in content:
            content = content.replace(refresh_token, new_refresh)
        ENV_PATH.write_text(content)

    # update current process env
    os.environ["SLACK_CONFIG_TOKEN"] = new_access
    os.environ["SLACK_CONFIG_REFRESH_TOKEN"] = new_refresh

    print("slack: rotated config tokens")
    return new_access


def update_slack_url(ngrok_url: str) -> bool:
    """update the Slack app event subscription URL via the manifest API."""
    app_id = os.getenv("SLACK_APP_ID", "")
    config_token = os.getenv("SLACK_CONFIG_TOKEN", "")

    if not app_id or not config_token:
        print("skip: SLACK_APP_ID or SLACK_CONFIG_TOKEN not set")
        return False

    # try with current token first, rotate if expired
    for attempt in range(2):
        resp = httpx.post(
            "https://slack.com/api/apps.manifest.export",
            headers={"Authorization": f"Bearer {config_token}"},
            json={"app_id": app_id},
            timeout=10,
        )
        data = resp.json()

        if data.get("ok"):
            break

        if data.get("error") == "token_expired" and attempt == 0:
            print("slack: access token expired, rotating...")
            config_token = _rotate_slack_token()
            if not config_token:
                return False
            continue

        print(f"error: slack manifest export failed: {data.get('error')}")
        return False

    manifest = data["manifest"]

    # update event subscription URL
    if "event_subscriptions" not in manifest.get("settings", {}):
        manifest.setdefault("settings", {})["event_subscriptions"] = {}
    manifest["settings"]["event_subscriptions"]["request_url"] = f"{ngrok_url}/slack/events"

    # update interactivity URL if present
    if "interactivity" in manifest.get("settings", {}):
        manifest["settings"]["interactivity"]["request_url"] = f"{ngrok_url}/slack/interactivity"

    # push updated manifest
    resp = httpx.post(
        "https://slack.com/api/apps.manifest.update",
        headers={"Authorization": f"Bearer {config_token}"},
        json={"app_id": app_id, "manifest": manifest},
        timeout=10,
    )
    data = resp.json()
    if not data.get("ok"):
        print(f"error: slack manifest update failed: {data.get('error')}")
        return False

    print(f"slack: updated event URL to {ngrok_url}/slack/events")
    return True


def update_github_url(ngrok_url: str) -> bool:
    """update the GitHub webhook URL for the configured repo."""
    repo = os.getenv("GITHUB_WEBHOOK_REPO", "")
    if not repo:
        print("skip: GITHUB_WEBHOOK_REPO not set")
        return False

    # webhook management requires admin -- use the owner's gh auth, not the agent token
    env = {**os.environ}
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/hooks", "--jq", ".[].id"],
        capture_output=True, text=True, timeout=30,
        env=env,
    )
    if result.returncode != 0:
        print(f"error: could not list webhooks: {result.stderr.strip()}")
        return False

    hook_ids = [h.strip() for h in result.stdout.strip().split("\n") if h.strip()]
    if not hook_ids:
        print("skip: no webhooks found on repo")
        return False

    updated = False
    for hook_id in hook_ids:
        body = json.dumps({
            "config": {
                "url": f"{ngrok_url}/github/webhooks",
                "content_type": "json",
                "secret": os.getenv("GITHUB_WEBHOOK_SECRET", ""),
            }
        })
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/hooks/{hook_id}", "--method", "PATCH", "--input", "-"],
            capture_output=True, text=True, input=body, timeout=30,
            env=env,
        )
        if result.returncode == 0:
            print(f"github: updated webhook {hook_id} to {ngrok_url}/github/webhooks")
            updated = True
        else:
            print(f"error: failed to update webhook {hook_id}: {result.stderr.strip()}")

    return updated


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()

    print("waiting for ngrok...")
    url = get_ngrok_url()
    print(f"ngrok URL: {url}")

    update_slack_url(url)
    update_github_url(url)
    print("done")
