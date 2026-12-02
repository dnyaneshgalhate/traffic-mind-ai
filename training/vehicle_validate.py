"""Validate YOLO weights on a labelled set: precision, recall, mAP50, mAP50-95, confusion matrix and curves."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True)
    ap.add_argument("--weights", default=str(ROOT / "models/vehicle/yolov8n.pt"))
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default=None)
    a = ap.parse_args()
    from ultralytics import YOLO
    m = YOLO(a.weights).val(data=a.data, imgsz=a.imgsz, device=a.device, plots=True,
                            project=str(ROOT / "models/vehicle/runs"), name="validate", exist_ok=True)
    res = {"precision": float(m.box.mp), "recall": float(m.box.mr), "map50": float(m.box.map50),
           "map50_95": float(m.box.map), "per_class_map50_95": [float(x) for x in m.box.maps],
           "plots_dir": str(m.save_dir)}
    out = ROOT / "models/vehicle/runs/validate/metrics.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
