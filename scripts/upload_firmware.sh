#!/usr/bin/env bash
# Compile and upload the Arduino Uno firmware. Usage: scripts/upload_firmware.sh [--port /dev/ttyACM0] [--compile-only] [--fqbn arduino:avr:uno]
# SAFETY: disconnect the lamp driver/relays from mains (use LEDs) while flashing; outputs float during reset.
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=""; FQBN="arduino:avr:uno"; COMPILE_ONLY=0
while [ $# -gt 0 ]; do case "$1" in
  --port) PORT="$2"; shift 2;; --fqbn) FQBN="$2"; shift 2;; --compile-only) COMPILE_ONLY=1; shift;; *) echo "unknown arg $1"; exit 2;; esac; done
command -v arduino-cli >/dev/null 2>&1 || { echo "ERROR: arduino-cli not found. Install: https://arduino.github.io/arduino-cli/ (or use the Arduino IDE with firmware/TrafficMindFirmware/)"; exit 1; }
arduino-cli core list | grep -q "arduino:avr" || { echo "[fw] installing arduino:avr core"; arduino-cli core update-index; arduino-cli core install arduino:avr; }
SKETCH=firmware/TrafficMindFirmware
echo "[fw] compiling for $FQBN"
arduino-cli compile --fqbn "$FQBN" "$SKETCH"
[ "$COMPILE_ONLY" = 1 ] && { echo "[fw] compile OK (not uploaded)"; exit 0; }
if [ -z "$PORT" ]; then
  mapfile -t FOUND < <(arduino-cli board list | awk '/arduino:avr|Arduino/ {print $1}')
  if [ "${#FOUND[@]}" -eq 1 ]; then PORT="${FOUND[0]}"
  elif [ "${#FOUND[@]}" -gt 1 ]; then echo "Several Arduino boards found: ${FOUND[*]}. Choose one with --port."; exit 1
  else echo "No Arduino detected. Plug it in, or pass --port. Visible ports:"; arduino-cli board list; exit 1; fi
fi
echo "[fw] uploading to $PORT"
arduino-cli upload -p "$PORT" --fqbn "$FQBN" "$SKETCH"
echo "[fw] uploaded. In the dashboard open Hardware setup, select $PORT, connect, and run the checks. The board starts in SAFE (flashing amber) until commanded."
