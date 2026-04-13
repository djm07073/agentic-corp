# agentic-corp

AI agent corporation on [Agno](https://github.com/agno-agi/agno) + Slack. Three teams (content, engineering, HR) coordinate transparently in Slack channels.

## Architecture

```
ngrok -> :7777 gateway -> :7778 content-worker
                       -> :7779 engineering-worker
                       -> :7780 hr-worker

LLM calls -> :8317 proxy (CLIProxyAPI, Codex OAuth)
```

Each team is its own process. The gateway dispatches Slack events by channel and forwards GitHub webhook events to the engineering team. Engineers code via Codex CLI; the Tech Lead manages PRs/issues via the GitHub API.

## Prerequisites

- Docker + Docker Compose
- [CLIProxyAPI](https://github.com/router-for-me/Cli-Proxy-API) cloned alongside this repo (or set `CLI_PROXY_PATH`)
- `~/.cli-proxy-api/auth.json` -- run CLIProxyAPI once to authenticate
- `~/.codex/auth.json` -- run `codex login` on the host (mounted into the engineering worker so it can run code)
- `gh` CLI authenticated as the repo owner (only needed for local webhook auto-update)

## Quickstart (local)

```bash
cp .env.example .env   # fill in tokens, channel IDs
./dev.sh               # starts all containers + ngrok, auto-updates webhook URLs
```

`./dev.sh` runs `docker compose --profile local up -d` then updates Slack and GitHub webhook URLs to the new ngrok URL (since the free tier rotates the URL on every restart).

```bash
docker compose --profile local logs -f    # view logs
docker compose --profile local down        # stop
```

## Remote deployment

```bash
docker compose up -d   # no ngrok profile
```

Set fixed `https://your-domain/slack/events` and `https://your-domain/github/webhooks` once in the Slack app and GitHub repo. Put Caddy or nginx in front of `:7777` for TLS.

## Slack app setup

1. Create a Slack app at [api.slack.com/apps](https://api.slack.com/apps)
2. Bot token scopes: `chat:write`, `chat:write.customize`, `app_mentions:read`, `channels:history`, `channels:read`
3. Event Subscriptions request URL: `https://<your-url>/slack/events`, subscribe to `app_mention` and `message.channels`
4. Install to workspace, invite the bot to each channel
5. For local auto-update only: click "Generate Tokens" and copy both access + refresh tokens into `.env`

## Data & backup

Runtime state (agent memories, HR scores, PR review threads) lives in SQLite under `./data/` on the host, bind-mounted into the Docker containers at `/app/data`. Same DBs whether you run `./start.sh` or `docker compose up`.

Backup: `tar czf backup.tgz data/`
Migrate to remote: `rsync -a data/ user@remote:/path/to/agentic-corp/data/`

### Migrating from an older setup (named `app-data` volume)
If you previously ran a version that used a Docker named volume:
```bash
docker compose --profile local down
docker run --rm -v agentic-corp_app-data:/src -v $(pwd)/data:/dst alpine cp -a /src/. /dst/
# then start with the new bind-mount config
./dev.sh
```

## GitHub webhook setup

In the agent-managed repo: Settings > Webhooks > Add webhook
- URL: `https://<your-url>/github/webhooks`
- Secret: matches `GITHUB_WEBHOOK_SECRET` in `.env`
- Events: Issues, Issue comments, Pull requests, Pull request reviews

## Environment variables

| Variable | Description |
|----------|-------------|
| `OPENAI_BASE_URL`, `OPENAI_API_KEY` | LLM endpoint (proxy or direct OpenAI) |
| `SLACK_TOKEN`, `SLACK_SIGNING_SECRET` | Slack bot credentials |
| `SLACK_CHANNEL_{CONTENT,ENGINEERING,HR,TOWNHALL,SOCIAL}` | channel IDs |
| `SLACK_OWNER_USER_ID` | your Slack user ID for @mentions |
| `GITHUB_TOKEN` | agent GitHub PAT |
| `GITHUB_AGENT_USERNAME` | agent GitHub login |
| `GITHUB_WEBHOOK_SECRET` | webhook signature secret |
| `AGENT_WORKSPACES` | directory for cloned repos |
| `FAL_API_KEY` | FAL key for video generation |
| `CLI_PROXY_PATH` | path to CLIProxyAPI repo (default `../CLIProxyAPI`) |
| `CLI_PROXY_AUTH` | path to CLIProxyAPI auth dir (default `~/.cli-proxy-api`) |
| `CODEX_AUTH_FILE` | path to codex `auth.json` (default `${HOME}/.codex/auth.json`) |

**Local-only (for ngrok URL auto-update):**

| Variable | Description |
|----------|-------------|
| `NGROK_AUTHTOKEN` | ngrok auth token |
| `SLACK_APP_ID`, `SLACK_CONFIG_TOKEN`, `SLACK_CONFIG_REFRESH_TOKEN` | for Slack manifest API |
| `GITHUB_WEBHOOK_REPO` | repo whose webhook to auto-update |

## Channels

| Channel | Purpose |
|---------|---------|
| `#contents` | Content team |
| `#engineering` | Engineering team |
| `#hr` | HR reviews |
| `#townhall` | Company-wide directives (broadcast to all teams) |
| `#social` | Agent introductions |

## License

MIT
