"""Validate a YOLO-format vehicle dataset and write data.yaml. Nothing is downloaded or invented.

Expected layout (you supply it, e.g. labelled frames from your own camera or any licensed dataset):
    <root>/images/{train,val}/*.jpg   <root>/labels/{train,val}/*.txt   (class cx cy w h, normalised)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_NAMES = ["car", "motorcycle", "bus", "truck"]
IMG = {".jpg", ".jpeg", ".png", ".bmp"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--names", nargs="+", default=DEFAULT_NAMES)
    a = ap.parse_args()
    root = Path(a.root).resolve()
    problems, counts = [], {}
    for split in ("train", "val"):
        imgs = [p for p in (root / "images" / split).glob("*") if p.suffix.lower() in IMG] if (root / "images" / split).is_dir() else []
        if not imgs:
            problems.append(f"no images in {root/'images'/split}")
            continue
        counts[split] = len(imgs)
        missing = bad = 0
        for im in imgs:
            lab = root / "labels" / split / (im.stem + ".txt")
            if not lab.exists():
                missing += 1
                continue
            for line in lab.read_text().splitlines():
                parts = line.split()
                try:
                    ok = len(parts) == 5 and 0 <= int(parts[0]) < len(a.names) and all(0 <= float(v) <= 1 for v in parts[1:])
                except ValueError:
                    ok = False
                if not ok:
                    bad += 1
        if missing:
            problems.append(f"{split}: {missing} images without a label file (empty file = background is fine)")
        if bad:
            problems.append(f"{split}: {bad} malformed label lines")
    if problems:
        print("Dataset problems:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    y = root / "data.yaml"
    y.write_text(f"path: {root}\ntrain: images/train\nval: images/val\nnames:\n" +
                 "".join(f"  {i}: {n}\n" for i, n in enumerate(a.names)))
    print(f"ok: {counts} -> {y}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
