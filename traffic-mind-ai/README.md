# Traffic Mind AI

Adaptive traffic-signal prototype: YOLOv8 vehicle detection from a webcam, siren detection from a microphone,
a deterministic adaptive controller compared against a fixed timer, safe emergency priority, Arduino Uno firmware,
and a 14-page React/3D dashboard. **Academic prototype. Not for controlling public roads.**

What is real and what is not
- Nothing is faked. If a model, camera, microphone or Arduino is missing, the dashboard says so and the related feature stays idle.
- Vehicle detection uses **pretrained COCO YOLOv8 weights** (not trained on your intersection) unless you fine-tune.
- **No siren model ships with the project, and no siren metrics are claimed.** You download the dataset and train (below). Until then audio shows "No model loaded" and cannot raise an emergency.
- Simulated traffic, scenarios and the guided demo are labelled *simulated* everywhere (UI and event log `origin`).
- A single microphone cannot give siren direction. The operator picks the approach (default policy), or an explicit demo policy is used and recorded as such.

## Quick start

Requirements: Python 3.10+, Node.js 18+. Optional: webcam, microphone, Arduino Uno + `arduino-cli`.

```
# Linux / macOS                       # Windows PowerShell
scripts/setup.sh                      .\scripts\setup.ps1
scripts/run.sh                        .\scripts\run.ps1
```
Setup creates `.venv`, installs `requirements.txt` (torch + ultralytics are large), builds the dashboard, copies `.env.example` to `.env`,
and downloads `yolov8n.pt` to `models/vehicle/`. Run opens http://127.0.0.1:8000. `--dev` / `-Dev` also starts the Vite dev server on :5173.
Without a camera, microphone or Arduino it runs fully on the simulator and virtual signals.

Manual: `pip install -r requirements.txt && (cd frontend && npm install && npm run build) && python -m backend`.

## The dashboard (14 pages)
Operations Center, Live Intersection (orbitable 3D), Signal Control (adaptive / fixed / manual, E-stop), Emergency Center,
Real Camera, Audio Intelligence, Analytics, Simulation Lab, Fixed vs Adaptive, Event Log, System Health, Hardware Setup,
Settings, Project Information. Ctrl+K opens a command palette. 3D graphics quality (High/Low) in Settings for slower GPUs. Optional sound alerts.
Traffic in the 3D scene keeps left (India).

## How control works
- **Demand** per approach = `w_count·vehicles + w_queue·queued + w_wait·(longest wait / 10 s)`; weights editable in Settings.
- **Adaptive**: min/max green, queue-sized target green, hysteresis (switch only if the other axis scores more than 1.25×), starvation limit, gap-out. With no valid sensor data it falls back to the fixed timer.
- **Fixed**: equal green per axis (default 15 s) with the same amber/all-red.
- **Always**: green → amber → all-red → green. No conflicting greens; the engine interlock rejects anything else.
- **Emergency**: siren confirmed (N consecutive windows above threshold, smoothed) → direction known? If not, wait for the operator (or the explicit demo policy) → amber on conflicting greens → all-red → priority green for the hold time → amber/all-red → adaptive resumes. Priority green is never applied before the safe transition completes. Cooldown prevents re-trigger.
- E-stop: all red, latched until reset; the firmware mirrors it.

## Simulation and evaluation
`Simulation Lab` runs scenarios (balanced, north_heavy, east_heavy, peak_hour, emergency) in real time. `Fixed vs Adaptive` runs both controllers offline on identical, fully deterministic traffic (no randomness) and stores the results with the timing config used.
Measured on this code, 600 s runs (average wait, fixed → adaptive): balanced 10.9 → 8.1 s, north_heavy 58.2 → 13.9 s, peak_hour 57.2 → 30.0 s; emergency scenario: average emergency-vehicle delay 9.2 s → ~0 s.
These are results on the project's *simulator*, not field data. Re-run them in the app; they are stored in SQLite (`data/traffic_mind.db`).

## Vehicle detection
`scripts/setup` downloads `models/vehicle/yolov8n.pt` (Ultralytics, AGPL-3.0). Camera page: pick a webcam or upload a video file, edit the four approach zones as normalised polygons (JSON, on the Camera page), and the pipeline tracks vehicles (IoU tracker) and reports per-zone counts, queue (stationary vehicles) and waiting time. The annotated MJPEG stream is shown live.
Verified here: weights download, model loads and runs on a frame. Not verified here: accuracy on real traffic footage (no footage available offline). Check your own camera angle and zones.

Optional fine-tuning (you must supply labelled YOLO-format data):
```
python -m training.vehicle_download_weights
python -m training.vehicle_prepare_dataset --root path/to/dataset      # validates, writes data.yaml
python -m training.vehicle_train --data path/to/dataset/data.yaml --epochs 50
python -m training.vehicle_validate --data path/to/dataset/data.yaml --weights models/vehicle/runs/finetune/weights/best.pt
python -m training.vehicle_export                                      # optional ONNX
```
Validation writes precision, recall, mAP50, mAP50-95, confusion matrix and curves under `models/vehicle/runs/validate/`. Then set `vision.weights` in Settings.

## Siren model
Dataset (CC0, ~2.3 GB): [Large-Scale Audio Dataset for Emergency Vehicle Sirens and Road Noises](https://figshare.com/articles/media/Large-Scale_Audio_Dataset_for_Emergency_Vehicle_Sirens_and_Road_Noises/19291472) (two ZIPs of WAVs plus two feature CSVs).
```
python -m training.siren_setup_dataset                  # lists files via the figshare API, downloads, verifies MD5, extracts to data/siren
#   if your network blocks it: download the 4 files in a browser, then
python -m training.siren_setup_dataset --manual-dir path/to/downloads
python -m training.siren_validate_dataset               # inspects what was actually found; refuses to guess formats
python -m training.siren_train_baseline                 # experiment 1: scikit-learn RandomForest on MFCC/spectral features
python -m training.siren_train_cnn                      # experiment 2: log-Mel CNN (PyTorch)
python -m training.siren_evaluate --model cnn           # held-out test metrics, confusion matrix, ROC
python -m training.siren_export                         # TorchScript (ONNX only if `onnx` is installed)
```
Details that protect the results: splits are grouped (windows from one recording never straddle train/val/test), duplicates are removed, a leakage assertion runs, and training and live inference share the same preprocessing (16 kHz, 1024 FFT, hop 256, 64 mels, 50–8000 Hz, 2 s windows). Models land in `models/siren/` (`cnn.pt`, `baseline.joblib`) with metrics JSON in `reports/`. Press Reload on the Audio page. A baseline trained only on the dataset's CSV features (`--features csv`) cannot be run live (its features cannot be recomputed from a microphone) and is refused at runtime. Test the live path with WAV upload on the Audio page first.
CPU training works but is slow; use a GPU if available. Report the metrics your own run prints; none are shipped.

## Arduino hardware
- Wiring and pins: [docs/WIRING.md](docs/WIRING.md). Protocol: [docs/PROTOCOL.md](docs/PROTOCOL.md).
- Flash: `scripts/upload_firmware.sh [--port /dev/ttyACM0]` or `.\scripts\upload_firmware.ps1 [-Port COM3]` (`--compile-only` to just compile). Or open `firmware/TrafficMindFirmware/` in the Arduino IDE.
- In the dashboard: Hardware Setup → choose port → Connect. Set output mode Virtual / Arduino / Both in Settings (Both lets you watch the 3D scene against the real LEDs).
- The dashboard shows the state the device *reported*, never what was commanded. Heartbeat loss, NAKs, and RTT are visible on Hardware Setup and System Health.
- Firmware safety: checksum on every frame, watchdog (3 s) → amber → all red, interlock, minimum amber and all-red times, 3 bad frames → fail-safe. The same C++ core is compiled natively and tested against the real host serial code.
Verified here: native g++ compile with `-Wall -Wextra` and full protocol tests. **Not verified here: compiling for AVR and running on a physical Uno** (no AVR toolchain in the build environment). Run `scripts/upload_firmware.sh --compile-only` first; report any compile error.

## Optional Supabase persistence
Local SQLite is always on. To also mirror events: create a free Supabase project, run `database/migrations/0001_init.sql` then `0002_rls.sql`, and set `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` in `.env`. The service key is read by the backend only, is never persisted by the Settings page, and is never sent to the browser. RLS denies anon/authenticated access. Cloud failures never affect control. Status is on System Health.

## Configuration
`.env` (see `.env.example`): host, port, data/model directories, Supabase. Everything else is edited in the Settings page, validated server-side (field errors shown inline) and saved to `data/runtime_config.json`.

## Tests and checks
```
pip install -r requirements-dev.txt
python -m pytest -q            # 95 tests: controller, emergency, firmware+serial, AI modules, API/storage/simulation
ruff check . --exclude frontend,data
cd frontend && npx tsc --noEmit && npm run build
```

## Layout
`backend/` FastAPI + control engine · `ai/` vehicle and siren pipelines · `simulation/` deterministic simulator · `firmware/` Arduino + native test harness · `training/` dataset and training scripts · `frontend/` React + three.js · `database/` Supabase SQL · `scripts/` setup/run/upload · `docs/` wiring and protocol.

## Troubleshooting
- *Dashboard 404 / blank*: run `npm run build` in `frontend/` (or use `--dev`).
- *"PortAudio library not found"* (Linux): `sudo apt install libportaudio2`. Use WAV upload meanwhile.
- *No webcam*: try another index on the Camera page; on Linux check `/dev/video*` permissions.
- *Serial port busy / permission denied*: close the Arduino IDE serial monitor; Linux: `sudo usermod -aG dialout $USER`, then log in again.
- *3D scene slow*: Settings → 3D graphics quality → Low.
- *Weights download fails*: download `yolov8n.pt` from the Ultralytics assets releases to `models/vehicle/`.

## Safety limits
Software interlocks are not a certified conflict monitor. Do not connect this to real signal heads or mains. Demo data and simulation are not evidence of field performance. The siren model is only as good as your own training run and evaluation; real deployments need verified models, redundant sensing and approvals.
