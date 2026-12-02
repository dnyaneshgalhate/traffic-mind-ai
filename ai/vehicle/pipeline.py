"""Real-time camera/video pipeline: capture -> detect -> track -> zone demand -> annotated MJPEG."""
from __future__ import annotations

import os
import platform
import threading
import time
from typing import Callable, Dict, List, Optional, Union

import numpy as np

from backend.app.config import VisionConfig
from backend.app.demand import Demand
from backend.app.signals import APPROACHES

from .detector import Detection, VehicleDetector, resize_max_width
from .tracker import IoUTracker
from .zones import zone_demand

COLORS = {"N": (255, 200, 0), "S": (0, 200, 255), "E": (120, 255, 120), "W": (255, 120, 200)}


def list_cameras(max_index: int = 5) -> List[dict]:
    try:
        import cv2
    except Exception:
        return []
    found = []
    backend = cv2.CAP_DSHOW if platform.system() == "Windows" else (cv2.CAP_V4L2 if platform.system() == "Linux" else cv2.CAP_ANY)
    for i in range(max_index + 1):
        cap = cv2.VideoCapture(i, backend)
        try:
            if cap.isOpened():
                w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                found.append({"index": i, "label": f"Camera {i}", "width": w, "height": h})
        finally:
            cap.release()
    return found


class VisionPipeline:
    def __init__(self, cfg: VisionConfig, detector: Optional[VehicleDetector] = None,
                 on_demands: Optional[Callable[[Dict[str, Demand]], None]] = None) -> None:
        self.cfg = cfg
        self.detector = detector or VehicleDetector(cfg.weights, cfg.imgsz, cfg.conf, cfg.iou)
        self.on_demands = on_demands
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.latest_jpeg: Optional[bytes] = None
        self.running = False
        self.error: Optional[str] = None
        self.source_desc: Optional[str] = None
        self.demands: Dict[str, Demand] = {a: Demand(source="camera") for a in APPROACHES}
        self.last_data_t = 0.0
        self.fps = 0.0
        self.frames = 0
        self.detections: List[dict] = []
        self.frame_size = (0, 0)
        self.class_counts: Dict[str, int] = {}

    # ---------------------------------------------------------------- control
    def start(self, source: Union[int, str] = 0, width: Optional[int] = None, height: Optional[int] = None,
              loop_file: bool = True) -> None:
        self.stop()
        self._stop.clear()
        self.error = None
        self.source_desc = f"camera {source}" if isinstance(source, int) else f"file {os.path.basename(str(source))}"
        self._thread = threading.Thread(target=self._run, args=(source, width, height, loop_file),
                                        name="tm-vision", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        self._thread = None
        self.running = False

    def data_fresh(self, max_age: float = 3.0) -> bool:
        return self.running and self.detector.status()["loaded"] and (time.monotonic() - self.last_data_t) < max_age

    def stats(self) -> dict:
        det = self.detector.status()
        return {"running": self.running, "source": self.source_desc, "error": self.error or det.get("error"),
                "fps": round(self.fps, 1), "frames": self.frames, "latency_ms": det.get("last_latency_ms"),
                "frame_size": list(self.frame_size), "detector": det, "class_counts": self.class_counts,
                "detections": self.detections[:60],
                "demands": {a: d.to_dict() for a, d in self.demands.items()},
                "data_fresh": self.data_fresh()}

    # ---------------------------------------------------------------- loop
    def _run(self, source, width, height, loop_file) -> None:
        try:
            import cv2
        except Exception as exc:
            self.error = f"OpenCV is not installed: {exc}"
            return
        backend = cv2.CAP_ANY
        if isinstance(source, int):
            backend = cv2.CAP_DSHOW if platform.system() == "Windows" else (cv2.CAP_V4L2 if platform.system() == "Linux" else cv2.CAP_ANY)
        elif not os.path.exists(str(source)):
            self.error = f"Video file not found: {source}"
            return
        cap = cv2.VideoCapture(source, backend)
        if not cap.isOpened():
            self.error = (f"Cannot open camera {source}. Check that it is connected, not in use by another "
                          f"application, and that the OS has granted camera permission."
                          if isinstance(source, int) else f"Cannot open video file {source}.")
            return
        if isinstance(source, int) and width and height:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        file_fps = cap.get(cv2.CAP_PROP_FPS) if not isinstance(source, int) else 0
        tracker = IoUTracker(stationary_px=self.cfg.stationary_px)
        self.running, self.frames = True, 0
        t_start = time.monotonic()
        last_proc = 0.0
        fps_window: List[float] = []
        self.detector.load()
        min_dt = 1.0 / max(1.0, self.cfg.target_fps)
        try:
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    if not isinstance(source, int) and loop_file:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        tracker = IoUTracker(stationary_px=self.cfg.stationary_px)
                        continue
                    self.error = "Video source ended" if not isinstance(source, int) else "Camera stopped delivering frames"
                    break
                now = time.monotonic()
                if now - last_proc < min_dt:
                    if file_fps:
                        time.sleep(max(0.0, 1.0 / file_fps - 0.001))
                    continue
                last_proc = now
                frame = resize_max_width(frame, 960)
                h, w = frame.shape[:2]
                self.frame_size = (w, h)
                t = now - t_start
                dets: List[Detection] = []
                detector_ok = self.detector.load()
                if detector_ok:
                    try:
                        dets = self.detector.detect(frame)
                    except Exception as exc:
                        self.error = f"inference failed: {exc}"
                        detector_ok = False
                scale = w / 640.0
                tracker.stationary_px = self.cfg.stationary_px * scale
                tracks = tracker.update(dets, t) if detector_ok else []
                if detector_ok:
                    dem = zone_demand(tracks, t, w, h, self.cfg.zones, self.cfg.queue_min_stationary_s)
                    with self._lock:
                        self.demands = dem
                        self.last_data_t = time.monotonic()
                    if self.on_demands:
                        self.on_demands(dem)
                    cc: Dict[str, int] = {}
                    for tr in tracks:
                        cc[tr.det.cls] = cc.get(tr.det.cls, 0) + 1
                    self.class_counts = cc
                    self.detections = [{"id": tr.id, "cls": tr.det.cls, "conf": round(tr.det.conf, 2),
                                        "box": [round(v) for v in tr.det.box],
                                        "stationary_s": round(tr.stationary_for(t), 1)} for tr in tracks]
                self._annotate(cv2, frame, tracks, t, detector_ok)
                ok2, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                if ok2:
                    self.latest_jpeg = buf.tobytes()
                self.frames += 1
                fps_window.append(time.monotonic())
                fps_window = [x for x in fps_window if fps_window[-1] - x <= 2.0]
                if len(fps_window) > 1:
                    self.fps = (len(fps_window) - 1) / (fps_window[-1] - fps_window[0])
        finally:
            cap.release()
            self.running = False

    def _annotate(self, cv2, frame: np.ndarray, tracks, t: float, detector_ok: bool) -> None:
        h, w = frame.shape[:2]
        for a, poly in self.cfg.zones.items():
            pts = np.array([[int(x * w), int(y * h)] for x, y in poly], np.int32)
            overlay = frame.copy()
            cv2.fillPoly(overlay, [pts], COLORS.get(a, (200, 200, 200)))
            cv2.addWeighted(overlay, 0.12, frame, 0.88, 0, frame)
            cv2.polylines(frame, [pts], True, COLORS.get(a, (200, 200, 200)), 1)
            c = pts.mean(axis=0).astype(int)
            cv2.putText(frame, a, (int(c[0]) - 6, int(c[1]) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        COLORS.get(a, (200, 200, 200)), 2)
        for tr in tracks:
            x1, y1, x2, y2 = [int(v) for v in tr.det.box]
            queued = tr.stationary_for(t) >= self.cfg.queue_min_stationary_s
            col = (60, 60, 255) if queued else (255, 220, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), col, 2)
            cv2.putText(frame, f"#{tr.id} {tr.det.cls} {tr.det.conf:.2f}", (x1, max(12, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
        if not detector_ok:
            cv2.rectangle(frame, (0, 0), (w, 28), (0, 0, 160), -1)
            cv2.putText(frame, "DETECTOR UNAVAILABLE - raw video only, no detections", (8, 19),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
