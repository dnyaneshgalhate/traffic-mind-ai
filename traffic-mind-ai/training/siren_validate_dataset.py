"""Validate the extracted siren dataset: counts, readability, durations, duplicate audio, CSV schema.
Everything is discovered from the files; expectations from the dataset description (900+900 clips,
3-15 s, 26 features) are reported as MATCH / MISMATCH, never silently assumed."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from .common import ROOT, write_json
from .siren_data import build_manifest, drop_duplicates


def inspect_csv(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rd = csv.reader(f)
        header = next(rd)
        rows = 0
        numeric = [True] * len(header)
        for r in rd:
            rows += 1
            for i, v in enumerate(r[:len(header)]):
                if numeric[i]:
                    try:
                        float(v)
                    except ValueError:
                        numeric[i] = False
    return {"file": path.name, "rows": rows, "columns": header,
            "numeric_columns": [h for h, n in zip(header, numeric) if n],
            "non_numeric_columns": [h for h, n in zip(header, numeric) if not n]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dest", default=str(ROOT / "data" / "siren"))
    ap.add_argument("--max-check", type=int, default=0, help="only decode this many WAVs (0 = all)")
    ap.add_argument("--group-regex")
    a = ap.parse_args(argv)
    dest = Path(a.dest)
    import soundfile as sf
    items = build_manifest(dest, a.group_regex)
    rep: dict = {"dest": str(dest), "problems": [], "notes": []}
    by = {0: 0, 1: 0}
    for it in items:
        by[it["label"]] += 1
    rep["clips"] = {"siren": by[1], "road": by[0], "total": len(items)}
    rep["expected_from_description"] = {"siren": 900, "road": 900, "total": 1800}
    rep["counts_match_description"] = (by[1], by[0]) == (900, 900)
    if not items:
        print(f"No WAV files found under {dest}/audio. Run siren_setup_dataset first."); return 2
    durs, bad = [], []
    for k, it in enumerate(items):
        if a.max_check and k >= a.max_check:
            break
        try:
            info = sf.info(it["path"])
            durs.append(info.frames / info.samplerate)
            if info.frames == 0:
                bad.append(it["path"])
        except Exception as exc:
            bad.append(f"{it['path']}: {exc}")
    if bad:
        rep["problems"].append(f"{len(bad)} unreadable/empty WAV files"); rep["unreadable"] = bad[:20]
    if durs:
        rep["duration_s"] = {"min": round(min(durs), 2), "max": round(max(durs), 2), "mean": round(sum(durs) / len(durs), 2),
                             "within_3_to_15s": sum(1 for d in durs if 3 <= d <= 15.5) / len(durs)}
    _, dups = drop_duplicates(items)
    rep["duplicate_audio_files"] = len(dups)
    if dups:
        rep["notes"].append(f"{len(dups)} byte-identical duplicates will be removed before splitting")
    csvs = {}
    for p in sorted((dest / "raw").glob("*.csv")):
        csvs[p.name] = inspect_csv(p)
    rep["csv"] = csvs
    for name, c in csvs.items():
        rep["notes"].append(f"{name}: {c['rows']} rows, {len(c['numeric_columns'])} numeric / {len(c['non_numeric_columns'])} non-numeric columns")
        if len(c["numeric_columns"]) != 26:
            rep["notes"].append(f"{name}: expected 26 feature columns, found {len(c['numeric_columns'])} numeric (inspect 'columns' in the report)")
    rep["leakage_note"] = ("The dataset provides no recording-source IDs. Splitting is group-stratified at clip level "
                           "(or by --group-regex if you verified a naming pattern); windows from one clip never cross partitions.")
    write_json(dest / "validation_report.json", rep)
    print(f"Clips: siren={by[1]} road={by[0]}  (matches description: {rep['counts_match_description']})")
    for n in rep["notes"] + rep["problems"]:
        print(" -", n)
    print(f"Report: {dest / 'validation_report.json'}")
    return 1 if rep["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
