"""Lightweight IoU/centroid multi-object tracker with stationary-time bookkeeping (deterministic)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .detector import Detection


def iou(a: tuple, b: tuple) -> float:
    ix1, iy1, ix2, iy2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


@dataclass
class Track:
    id: int
    det: Detection
    first_t: float
    last_t: float
    hits: int = 1
    history: List[Tuple[float, float, float]] = field(default_factory=list)  # (t, cx, cy)
    stationary_since: Optional[float] = None

    def update_motion(self, t: float, stationary_px: float, window: float = 1.0) -> None:
        cx, cy = self.det.centroid
        self.history.append((t, cx, cy))
        while len(self.history) > 2 and t - self.history[0][0] > window * 2:
            self.history.pop(0)
        # displacement over ~`window` seconds
        ref = self.history[0]
        for h in self.history:
            if t - h[0] <= window:
                ref = h
                break
        span = t - ref[0]
        if span < window * 0.6:
            return  # not enough history to judge
        moved = ((cx - ref[1]) ** 2 + (cy - ref[2]) ** 2) ** 0.5
        if moved <= stationary_px:
            if self.stationary_since is None:
                self.stationary_since = ref[0]
        else:
            self.stationary_since = None

    def stationary_for(self, t: float) -> float:
        return 0.0 if self.stationary_since is None else max(0.0, t - self.stationary_since)


class IoUTracker:
    def __init__(self, iou_thresh: float = 0.2, max_age: float = 1.0, min_hits: int = 2,
                 stationary_px: float = 6.0) -> None:
        self.iou_thresh, self.max_age, self.min_hits = iou_thresh, max_age, min_hits
        self.stationary_px = stationary_px
        self.tracks: Dict[int, Track] = {}
        self._next = 1

    def update(self, dets: List[Detection], t: float) -> List[Track]:
        pairs = []
        for tid, tr in self.tracks.items():
            for di, d in enumerate(dets):
                s = iou(tr.det.box, d.box)
                if s >= self.iou_thresh:
                    pairs.append((s, tid, di))
        pairs.sort(key=lambda x: (-x[0], x[1], x[2]))
        used_t, used_d = set(), set()
        for s, tid, di in pairs:
            if tid in used_t or di in used_d:
                continue
            used_t.add(tid); used_d.add(di)
            tr = self.tracks[tid]
            tr.det, tr.last_t = dets[di], t
            tr.hits += 1
            tr.update_motion(t, self.stationary_px)
        for di, d in enumerate(dets):
            if di in used_d:
                continue
            tr = Track(self._next, d, t, t)
            tr.history.append((t, *d.centroid))
            self.tracks[self._next] = tr
            self._next += 1
        for tid in [k for k, tr in self.tracks.items() if t - tr.last_t > self.max_age]:
            del self.tracks[tid]
        return [tr for tr in self.tracks.values() if tr.hits >= self.min_hits and tr.last_t == t]
