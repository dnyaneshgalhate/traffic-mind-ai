"""Fine-tune YOLOv8 on your own labelled vehicle data (needs a dataset from vehicle_prepare_dataset.py)."""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, help="data.yaml")
    ap.add_argument("--weights", default=str(ROOT / "models/vehicle/yolov8n.pt"))
    ap.add_argument("--epochs", type=int, default=50)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--device", default=None, help="cpu | 0 (GPU)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    from ultralytics import YOLO
    model = YOLO(a.weights)
    model.train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, device=a.device, seed=a.seed,
                deterministic=True, project=str(ROOT / "models/vehicle/runs"), name="finetune", exist_ok=True)
    best = ROOT / "models/vehicle/runs/finetune/weights/best.pt"
    print(f"best weights: {best}\nSet vision.weights to this path in Settings to use them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
