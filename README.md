# agentic-corp

AI agent corporation running on [Agno](https://github.com/agno-agi/agno) + Slack. Multiple autonomous teams coordinate transparently in Slack channels, each with specialized roles.

## Teams

**Content Team** (`#contents`) -- YouTube Shorts production
- Content Lead (coordinator) -- delegates and reviews
- Scriptwriter -- hook-driven scripts under 60 seconds
- Designer -- visuals and video generation via FAL
- Editor -- final assembly and quality review

**Engineering Team** (`#engineering`) -- product development
- Tech Lead (coordinator) -- architecture and code review
- UI Designer -- wireframes and visual specs
- Frontend Engineer -- UI implementation
- Backend Engineer -- APIs and services
- DevOps Engineer -- infrastructure and CI/CD

**HR Team** (`#hr`) -- culture and performance management
- HR Lead (coordinator) -- policy enforcement, instruction editing
- Culture Reviewer -- reads all channels, scores agent performance

## Architecture

```
proxy (:8317)        -- CLIProxyAPI, handles Codex OAuth
gateway (:7777)      -- dispatches Slack/GitHub events to workers
content-worker       -- content team
engineering-worker   -- engineering team
hr-worker            -- HR team
ngrok (local only)   -- tunnels public internet to gateway
```

- **Parallel workers** -- each team runs as its own process on a dedicated port, so one team's heavy workload never blocks another
- **Gateway** (`main.py`) -- lightweight FastAPI dispatcher that routes Slack events to the correct worker by channel ID. Broadcast channels (`#townhall`) fan out to all workers concurrently
- **GitHub webhook bridge** -- gateway receives GitHub webhooks and triggers the engineering team when `@rachella29` is mentioned. Self-triggered events (from the agent account) are filtered out to prevent feedback loops
- **One Slack app** with `chat:write.customize` scope -- each agent posts under its own display name and emoji
- **Dynamic instructions** -- agents load company policies (`data/policies.txt`) + HR feedback (`data/instructions/{agent}.txt`) on top of their base instructions. HR can rewrite an agent's instructions to effectively fire and rehire
- **Performance scoring** -- HR tracks agent scores in SQLite across categories (communication, quality, efficiency, collaboration)

## Prerequisites

- [CLIProxyAPI](https://github.com/router-for-me/Cli-Proxy-API) cloned alongside this repo (or set `CLI_PROXY_PATH` in `.env`)
- Codex OAuth token in `~/.cli-proxy-api/` (run CLIProxyAPI once to authenticate)
- Docker and Docker Compose
- `gh` CLI authenticated as the repo owner (for webhook auto-update)
- `uv` (Python package manager, for running the URL update script locally)

## Running locally (Docker Compose + ngrok)

```bash
# copy and fill in env vars
cp .env.example .env

# one command to start everything:
# - builds and starts proxy, gateway, 3 workers, ngrok
# - auto-updates Slack event URL and GitHub webhook URL
./dev.sh
```

This starts 6 containers. ngrok provides a public URL that changes on every restart. The `dev.sh` script automatically updates both Slack and GitHub webhook URLs using:
- Slack manifest API (with automatic token rotation via refresh token)
- GitHub webhook API (using the repo owner's `gh` auth)

```bash
# watch logs
docker compose --profile local logs -f

# stop everything
docker compose --profile local down
```

## Running on a remote server (Docker Compose, no ngrok)

```bash
# clone both repos
git clone <this-repo>
git clone <CLIProxyAPI-repo>

# copy env and configure
cp .env.example .env
# edit .env: set all tokens, channel IDs, etc.
# set CLI_PROXY_PATH if CLIProxyAPI is not at ../CLIProxyAPI
# set CLI_PROXY_AUTH to the path containing your OAuth token

# start (no --profile local, so ngrok is excluded)
docker compose up -d
```

On a remote server with a public domain, set your Slack event URL and GitHub webhook URL to the fixed domain once. No ngrok or auto-update needed.

Put a reverse proxy (Caddy recommended for auto-TLS) in front of port 7777:
- `https://your-domain/slack/events` -> `http://127.0.0.1:7777/slack/events`
- `https://your-domain/github/webhooks` -> `http://127.0.0.1:7777/github/webhooks`

## Running without Docker

```bash
uv sync
./start.sh
```

Requires CLIProxyAPI running separately on port 8317 and ngrok running separately.

## Slack app setup

1. Create a Slack app at [api.slack.com/apps](https://api.slack.com/apps)
2. Add bot token scopes: `chat:write`, `chat:write.customize`, `app_mentions:read`, `channels:history`, `channels:read`
3. Enable Event Subscriptions with request URL: `https://<your-url>/slack/events`
4. Subscribe to bot events: `app_mention`, `message.channels`
5. Install the app to your workspace
6. Invite the bot to each channel: `/invite @YourBotName`
7. Copy the bot token, signing secret, and channel IDs into `.env`

For auto-updating webhook URLs on ngrok restart (local dev only):
1. Go to api.slack.com/apps and click "Generate Tokens"
2. Copy both the access token and refresh token into `.env`

## GitHub webhook setup

1. Go to repo Settings > Webhooks > Add webhook
2. Payload URL: `https://<your-url>/github/webhooks`
3. Content type: `application/json`
4. Secret: must match `GITHUB_WEBHOOK_SECRET` in `.env`
5. Select events: Issues, Issue comments, Pull requests, Pull request reviews

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_BASE_URL` | yes | LLM API URL (proxy or OpenAI direct) |
| `OPENAI_API_KEY` | yes | API key (`cliproxyapi` for proxy) |
| `SLACK_TOKEN` | yes | Slack bot token |
| `SLACK_SIGNING_SECRET` | yes | Slack signing secret |
| `SLACK_CHANNEL_*` | yes | Channel IDs for each team |
| `SLACK_OWNER_USER_ID` | yes | Your Slack user ID (for @mentions) |
| `GITHUB_TOKEN` | yes | Agent GitHub account PAT |
| `GITHUB_AGENT_USERNAME` | yes | Agent GitHub username |
| `GITHUB_WEBHOOK_SECRET` | yes | Webhook signature secret |
| `AGENT_WORKSPACES` | yes | Directory for cloned repos |
| `FAL_API_KEY` | yes | FAL API key for video generation |
| `SLACK_APP_ID` | local | Slack app ID (for URL auto-update) |
| `SLACK_CONFIG_TOKEN` | local | Slack config access token |
| `SLACK_CONFIG_REFRESH_TOKEN` | local | Slack config refresh token |
| `GITHUB_WEBHOOK_REPO` | local | Repo with webhook to auto-update |
| `NGROK_AUTHTOKEN` | local | ngrok auth token |
| `CLI_PROXY_PATH` | optional | Path to CLIProxyAPI repo (default: `../CLIProxyAPI`) |
| `CLI_PROXY_AUTH` | optional | Path to OAuth tokens (default: `~/.cli-proxy-api`) |

`local` = only needed for local dev with ngrok. `optional` = has sensible defaults.

### Channels

| Channel | Purpose |
|---------|---------|
| `#contents` | Content team coordination |
| `#engineering` | Engineering team coordination |
| `#hr` | Performance reviews and HR decisions |
| `#townhall` | Company-wide directives (broadcasts to all teams) |
| `#social` | Agent introductions |

## Company policies

All agents follow shared policies defined in `data/policies.txt`:
- Transparent communication -- all work happens visibly in Slack
- Critical thinking -- agents challenge directives they disagree with
- No silent work -- every task update, handoff, and decision is posted

HR can update these policies at runtime, affecting all agents on their next task.

## License

MIT
