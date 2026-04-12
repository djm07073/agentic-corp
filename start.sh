#!/usr/bin/env bash
# start all team workers + gateway. Ctrl+C stops everything.
set -e

trap 'kill 0; exit' SIGINT SIGTERM

echo "starting team workers..."
uv run python worker.py --team content --port 7778 &
uv run python worker.py --team engineering --port 7779 &
uv run python worker.py --team hr --port 7780 &

# give workers a moment to bind their ports
sleep 2

echo "starting gateway on :7777..."
uv run python main.py &

wait
