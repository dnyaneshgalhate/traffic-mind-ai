#!/usr/bin/env bash
# Traffic Mind AI setup (Linux/macOS). Idempotent. Usage: scripts/setup.sh [--skip-weights] [--skip-frontend]
set -euo pipefail
cd "$(dirname "$0")/.."
SKIP_W=0; SKIP_F=0
for a in "$@"; do case "$a" in --skip-weights) SKIP_W=1;; --skip-frontend) SKIP_F=1;; esac; done

PY=${PYTHON:-}
for c in python3.12 python3.11 python3.10 python3 python; do
  if [ -z "$PY" ] && command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)' 2>/dev/null; then PY=$c; fi
done
[ -n "$PY" ] || { echo "ERROR: Python 3.10+ not found. Install it from https://www.python.org/downloads/"; exit 1; }
echo "[setup] python: $($PY --version)"

if [ ! -d .venv ]; then "$PY" -m venv .venv; fi
# shellcheck disable=SC1091
. .venv/bin/activate
python -m pip install --upgrade pip >/dev/null
echo "[setup] installing Python dependencies (torch and ultralytics are large; this can take a while)"
python -m pip install -r requirements.txt

if [ "$SKIP_F" = 0 ]; then
  if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
    echo "[setup] node: $(node --version)"
    (cd frontend && npm install --no-audit --no-fund && npm run build)
  else
    echo "WARNING: Node.js 18+ / npm not found; the dashboard cannot be built. Install from https://nodejs.org/ and re-run."
  fi
fi

[ -f .env ] || { cp .env.example .env; echo "[setup] created .env from .env.example"; }
mkdir -p data models/vehicle models/siren reports

if [ "$SKIP_W" = 0 ]; then
  python -m training.vehicle_download_weights || echo "WARNING: weights download failed; camera detection stays unavailable until yolov8n.pt is in models/vehicle/"
fi

echo
echo "[setup] optional tools:"
command -v arduino-cli >/dev/null 2>&1 && echo "  arduino-cli: found" || echo "  arduino-cli: NOT found (needed only for scripts/upload_firmware.sh; https://arduino.github.io/arduino-cli/)"
echo "[setup] siren model: not included. See README 'Siren model' (dataset setup + training)."
echo "[setup] done. Start with: scripts/run.sh"
