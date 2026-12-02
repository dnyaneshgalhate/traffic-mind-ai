#!/usr/bin/env bash
# Start Traffic Mind AI. Usage: scripts/run.sh [--dev] [--no-open]
#   default: serves the built dashboard from the backend at http://HOST:PORT
#   --dev  : also runs the Vite dev server (hot reload) at http://127.0.0.1:5173
set -uo pipefail
cd "$(dirname "$0")/.."
DEV=0; OPEN=1
for a in "$@"; do case "$a" in --dev) DEV=1;; --no-open) OPEN=0;; esac; done
[ -d .venv ] && . .venv/bin/activate
command -v python >/dev/null 2>&1 || { echo "ERROR: Python not found. Run scripts/setup.sh first."; exit 1; }
python -c "import fastapi, uvicorn" 2>/dev/null || { echo "ERROR: dependencies missing. Run scripts/setup.sh first."; exit 1; }
[ -f .env ] && set -a && . ./.env && set +a
HOST=${TM_HOST:-127.0.0.1}; PORT=${TM_PORT:-8000}

if [ "$DEV" = 0 ] && [ ! -f frontend/dist/index.html ]; then
  echo "ERROR: dashboard not built (frontend/dist missing). Run scripts/setup.sh, or use --dev."; exit 1
fi
PIDS=()
cleanup() { trap - INT TERM EXIT; echo; echo "[run] shutting down"; for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; wait 2>/dev/null; }
trap cleanup INT TERM EXIT

python -m backend & PIDS+=($!)
BACK=$!
if [ "$DEV" = 1 ]; then (cd frontend && npm run dev -- --host 127.0.0.1) & PIDS+=($!); fi

for _ in $(seq 1 60); do
  curl -fsS "http://$HOST:$PORT/api/health" >/dev/null 2>&1 && break
  kill -0 "$BACK" 2>/dev/null || { echo "ERROR: backend exited during start-up"; exit 1; }
  sleep 0.5
done
URL="http://$HOST:$PORT"; [ "$DEV" = 1 ] && URL="http://127.0.0.1:5173"
echo "[run] Traffic Mind AI is up: $URL   (Ctrl+C to stop)"
if [ "$OPEN" = 1 ]; then
  (command -v xdg-open >/dev/null && xdg-open "$URL" >/dev/null 2>&1) || (command -v open >/dev/null && open "$URL" >/dev/null 2>&1) || true
fi
# exit if any child dies
while true; do
  for p in "${PIDS[@]}"; do kill -0 "$p" 2>/dev/null || { echo "[run] a process exited; stopping"; exit 1; }; done
  sleep 2
done
