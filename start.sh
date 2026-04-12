#!/usr/bin/env bash
# start all team workers + gateway.
# first Ctrl+C: graceful shutdown (waits for in-flight tasks).
# second Ctrl+C: force kill.
set -e

PIDS=()
GRACE_TIMEOUT=300  # 5 minutes max wait
FORCE=0

shutdown() {
    if [ "$FORCE" -eq 1 ]; then
        echo ""
        echo "force killing all processes..."
        kill -9 "${PIDS[@]}" 2>/dev/null
        exit 1
    fi
    FORCE=1
    echo ""
    echo "graceful shutdown -- waiting up to ${GRACE_TIMEOUT}s for in-flight tasks..."
    echo "(Ctrl+C again to force kill)"

    # send SIGTERM so uvicorn starts graceful shutdown
    kill -TERM "${PIDS[@]}" 2>/dev/null

    # wait for processes to exit, with timeout
    local deadline=$((SECONDS + GRACE_TIMEOUT))
    local all_done=0
    while [ "$all_done" -eq 0 ] && [ "$SECONDS" -lt "$deadline" ]; do
        all_done=1
        for pid in "${PIDS[@]}"; do
            if kill -0 "$pid" 2>/dev/null; then
                all_done=0
            fi
        done
        [ "$all_done" -eq 0 ] && sleep 1
    done

    if [ "$all_done" -eq 0 ]; then
        echo "timeout reached, force killing remaining processes..."
        kill -9 "${PIDS[@]}" 2>/dev/null
    else
        echo "all processes stopped."
    fi
    exit 0
}

trap shutdown SIGINT SIGTERM

echo "starting team workers..."
uv run python worker.py --team content --port 7778 &
PIDS+=($!)
uv run python worker.py --team engineering --port 7779 &
PIDS+=($!)
uv run python worker.py --team hr --port 7780 &
PIDS+=($!)

# give workers a moment to bind their ports
sleep 2

echo "starting gateway on :7777..."
uv run python main.py &
PIDS+=($!)

echo "all processes running. Ctrl+C for graceful shutdown."

# auto-update Slack and GitHub webhook URLs if ngrok is running
if curl -s http://localhost:4040/api/tunnels >/dev/null 2>&1; then
    echo "ngrok detected, updating webhook URLs..."
    uv run python scripts/update_urls.py &
fi

wait
