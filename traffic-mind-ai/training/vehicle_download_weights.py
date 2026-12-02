"""Download pretrained YOLOv8 COCO weights (Ultralytics, AGPL-3.0, free) into models/vehicle/.

These are generic pretrained weights, NOT trained on your intersection. Fine-tune with
training/vehicle_train.py if you have labelled footage.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", default="yolov8n.pt", help="yolov8n.pt (fast, default) | yolov8s.pt | ...")
    ap.add_argument("--out", default=str(ROOT / "models" / "vehicle"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / a.model
    if dest.exists():
        print(f"already present: {dest}")
        return 0
    try:
        from ultralytics.utils.downloads import attempt_download_asset
    except Exception as exc:
        print(f"ultralytics is not installed ({exc}). pip install ultralytics", file=sys.stderr)
        return 2
    try:
        got = Path(attempt_download_asset(str(dest)))
    except Exception as exc:
        print(f"download failed: {exc}\nDownload {a.model} manually from "
              f"https://github.com/ultralytics/assets/releases and place it at {dest}", file=sys.stderr)
        return 1
    if got != dest and got.exists():
        shutil.move(str(got), str(dest))
    if not dest.exists():
        print(f"download did not produce {dest}", file=sys.stderr)
        return 1
    print(f"saved {dest} ({dest.stat().st_size/1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
