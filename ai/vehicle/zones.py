"""Approach zones (normalized polygons) and demand extraction from tracks."""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from backend.app.demand import Demand
from backend.app.signals import APPROACHES

from .tracker import Track


def point_in_polygon(x: float, y: float, poly: Sequence[Sequence[float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi, xj, yj = poly[i][0], poly[i][1], poly[j][0], poly[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def assign_approach(cx: float, cy: float, frame_w: int, frame_h: int, zones: Dict[str, list]) -> Optional[str]:
    nx, ny = cx / float(frame_w), cy / float(frame_h)
    for a in APPROACHES:
        if a in zones and point_in_polygon(nx, ny, zones[a]):
            return a
    return None


def zone_demand(tracks: List[Track], t: float, frame_w: int, frame_h: int, zones: Dict[str, list],
                queue_min_stationary_s: float = 1.5) -> Dict[str, Demand]:
    out = {a: Demand(source="camera") for a in APPROACHES}
    for tr in tracks:
        a = assign_approach(*tr.det.centroid, frame_w, frame_h, zones)
        if a is None:
            continue
        d = out[a]
        d.count += 1
        s = tr.stationary_for(t)
        if s >= queue_min_stationary_s:
            d.queue += 1
            d.max_wait = max(d.max_wait, s)
    return out
