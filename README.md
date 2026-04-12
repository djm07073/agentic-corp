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

- **Parallel workers** -- each team runs as its own process (`worker.py`) on a dedicated port, so one team's heavy workload never blocks another
- **Gateway** (`main.py`) -- lightweight FastAPI dispatcher on port 7777 that routes Slack events to the correct worker by channel ID. Broadcast channels (`#townhall`) fan out to all workers concurrently
- **One Slack app** with `chat:write.customize` scope -- each agent posts under its own display name and emoji
- **Dynamic instructions** -- agents load company policies (`data/policies.txt`) + HR feedback (`data/instructions/{agent}.txt`) on top of their base instructions. HR can rewrite an agent's instructions to effectively fire and rehire
- **Performance scoring** -- HR tracks agent scores in SQLite across categories (communication, quality, efficiency, collaboration)

```
ngrok -> :7777 gateway -> :7778 content worker
                        -> :7779 engineering worker
                        -> :7780 hr worker
```

## Setup

```bash
# install dependencies
uv sync

# copy and fill in env vars
cp .env.example .env

# run all workers + gateway
./start.sh
```

### Slack app setup

1. Create a Slack app at [api.slack.com/apps](https://api.slack.com/apps)
2. Add bot token scopes: `chat:write`, `chat:write.customize`, `app_mentions:read`, `channels:history`, `channels:read`
3. Enable Event Subscriptions with request URL: `https://<your-ngrok-url>/slack/events`
4. Subscribe to bot events: `app_mention`, `message.channels`
5. Install the app to your workspace
6. Invite the bot to each channel: `/invite @YourBotName`
7. Copy the bot token, signing secret, and channel IDs into `.env`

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
