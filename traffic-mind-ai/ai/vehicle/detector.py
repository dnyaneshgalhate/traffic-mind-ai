"""YOLOv8 vehicle detector wrapper (pretrained COCO weights by default). Honest status reporting."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

import numpy as np

COCO_VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


@dataclass
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls: str

    @property
    def centroid(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)

    @property
    def box(self) -> tuple[float, float, float, float]:
        return (self.x1, self.y1, self.x2, self.y2)


def filter_detections(xyxy: Sequence[Sequence[float]], conf: Sequence[float], cls: Sequence[int],
                      min_conf: float = 0.3, class_map: Optional[dict] = None) -> List[Detection]:
    """Keep only vehicle classes above the confidence threshold. Pure function (unit-tested)."""
    class_map = class_map or COCO_VEHICLES
    out: List[Detection] = []
    for b, c, k in zip(xyxy, conf, cls):
        if int(k) in class_map and float(c) >= min_conf:
            out.append(Detection(float(b[0]), float(b[1]), float(b[2]), float(b[3]), float(c), class_map[int(k)]))
    return out


def resize_max_width(frame: np.ndarray, max_w: int) -> np.ndarray:
    """Downscale (keeping aspect) so width <= max_w. Needs OpenCV only when resizing is required."""
    h, w = frame.shape[:2]
    if w <= max_w:
        return frame
    import cv2
    scale = max_w / float(w)
    return cv2.resize(frame, (max_w, int(round(h * scale))), interpolation=cv2.INTER_AREA)


class VehicleDetector:
    def __init__(self, weights: str, imgsz: int = 640, conf: float = 0.3, iou: float = 0.5) -> None:
        self.weights = weights
        self.imgsz, self.conf, self.iou = imgsz, conf, iou
        self._model = None
        self.error: Optional[str] = None
        self.last_latency_ms: Optional[float] = None

    def status(self) -> dict:
        p = Path(self.weights)
        return {"loaded": self._model is not None, "weights": str(self.weights), "weights_exist": p.exists(),
                "kind": "pretrained-coco" if p.name.startswith("yolov8") and "custom" not in str(p) else "custom/fine-tuned",
                "error": self.error, "last_latency_ms": self.last_latency_ms}

    def load(self) -> bool:
        if self._model is not None:
            return True
        if not Path(self.weights).exists():
            self.error = (f"Weights not found at {self.weights}. Run scripts/setup (or "
                          f"python training/vehicle_download_weights.py) to download them.")
            return False
        try:
            from ultralytics import YOLO  # type: ignore
            self._model = YOLO(self.weights)
            self.error = None
            return True
        except Exception as exc:
            self.error = f"could not load YOLO model: {exc}"
            return False

    def detect(self, frame: np.ndarray) -> List[Detection]:
        if not self.load():
            raise RuntimeError(self.error or "detector unavailable")
        t0 = time.perf_counter()
        res = self._model.predict(frame, imgsz=self.imgsz, conf=self.conf, iou=self.iou,
                                  classes=list(COCO_VEHICLES), verbose=False)[0]
        self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
        b = res.boxes
        if b is None or len(b) == 0:
            return []
        return filter_detections(b.xyxy.cpu().numpy(), b.conf.cpu().numpy(), b.cls.cpu().numpy().astype(int), self.conf)
