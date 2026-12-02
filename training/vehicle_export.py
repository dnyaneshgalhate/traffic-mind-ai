"""Export YOLO weights to ONNX (optional; the app runs the .pt weights directly)."""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--weights", default=str(ROOT / "models/vehicle/yolov8n.pt"))
    ap.add_argument("--imgsz", type=int, default=640)
    a = ap.parse_args()
    from ultralytics import YOLO
    print("exported:", YOLO(a.weights).export(format="onnx", imgsz=a.imgsz))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
