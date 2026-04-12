#!/usr/bin/env bash
# start everything for local development with Docker Compose.
# includes ngrok tunnel and auto-updates Slack/GitHub webhook URLs.
set -e

echo "starting docker compose with ngrok..."
docker compose --profile local up -d

echo "waiting for services to be ready..."
until curl -s http://localhost:7777/health >/dev/null 2>&1; do sleep 1; done
until curl -s http://localhost:4040/api/tunnels >/dev/null 2>&1; do sleep 1; done

echo "updating webhook URLs..."
uv run python scripts/update_urls.py

echo ""
echo "all services running:"
docker compose --profile local ps
echo ""
echo "commands:"
echo "  docker compose --profile local logs -f    # watch logs"
echo "  docker compose --profile local down        # stop everything"
