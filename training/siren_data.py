"""Clip manifest, de-duplication and leakage-free splitting for the siren dataset.

Layout produced by siren_setup_dataset.py:  <dest>/audio/siren/**/*.wav  and  <dest>/audio/road/**/*.wav
Label comes from the archive the clip was extracted from (figshare: 'Emergency Vehicle Sirens.zip'
vs 'Road Noises.zip'). The dataset metadata contains no recording-source identifiers, so grouping is
clip-level by default; --group-regex can derive groups from file names if you verify a pattern.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from .common import md5sum


def build_manifest(dest: Path, group_regex: Optional[str] = None) -> List[dict]:
    items: List[dict] = []
    rx = re.compile(group_regex) if group_regex else None
    for label, sub in ((1, "siren"), (0, "road")):
        base = Path(dest) / "audio" / sub
        for p in sorted(base.rglob("*.wav")):
            gid = None
            if rx:
                m = rx.search(p.stem)
                gid = m.group(1) if m and m.groups() else (m.group(0) if m else None)
            items.append({"path": str(p), "label": label, "group": f"{sub}:{gid}" if gid else f"{sub}:{p.name}"})
    return items


def drop_duplicates(items: List[dict]) -> Tuple[List[dict], List[Tuple[str, str]]]:
    seen: Dict[str, str] = {}
    keep, dups = [], []
    for it in items:
        h = md5sum(Path(it["path"]))
        it["md5"] = h
        if h in seen:
            dups.append((it["path"], seen[h]))
        else:
            seen[h] = it["path"]
            keep.append(it)
    return keep, dups


def split_groups(items: List[dict], seed: int = 42, val: float = 0.15, test: float = 0.15) -> Dict[str, List[dict]]:
    """Group-stratified split: every group lands in exactly one partition (no clip/window leakage)."""
    rng = np.random.RandomState(seed)
    parts: Dict[str, List[dict]] = {"train": [], "val": [], "test": []}
    for label in (0, 1):
        groups: Dict[str, List[dict]] = {}
        for it in items:
            if it["label"] == label:
                groups.setdefault(it["group"], []).append(it)
        keys = sorted(groups)
        rng.shuffle(keys)
        total = sum(len(groups[k]) for k in keys)
        n_test, n_val = total * test, total * val
        acc_t = acc_v = 0.0
        for k in keys:
            g = groups[k]
            if acc_t < n_test:
                parts["test"] += g; acc_t += len(g)
            elif acc_v < n_val:
                parts["val"] += g; acc_v += len(g)
            else:
                parts["train"] += g
    assert_no_leakage(parts)
    return parts


def assert_no_leakage(parts: Dict[str, List[dict]]) -> None:
    seen: Dict[str, str] = {}
    for name, lst in parts.items():
        for it in lst:
            g = it["group"]
            if g in seen and seen[g] != name:
                raise AssertionError(f"group {g} appears in both {seen[g]} and {name}")
            seen[g] = name
    paths = [it["path"] for lst in parts.values() for it in lst]
    if len(paths) != len(set(paths)):
        raise AssertionError("a clip appears in more than one partition")
    md5s = [it["md5"] for lst in parts.values() for it in lst if "md5" in it]
    if len(md5s) != len(set(md5s)):
        raise AssertionError("identical audio content appears in more than one place")
