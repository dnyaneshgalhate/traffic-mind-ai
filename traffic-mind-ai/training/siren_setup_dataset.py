"""Download / verify / extract the Large-Scale Audio Dataset for Emergency Vehicle Sirens and Road Noises.

Source: https://figshare.com/articles/media/Large-Scale_Audio_Dataset_for_Emergency_Vehicle_Sirens_and_Road_Noises/19291472
Files (from the figshare API, checked 2026-10-16): Ambulance_final.csv, Road_final.csv,
'Emergency Vehicle Sirens.zip' (~1.09 GB), 'Road Noises.zip' (~1.21 GB). License: CC0.

The script asks the figshare API for the current file list + MD5s (so URL changes are detected),
verifies every download, extracts, and writes <dest>/manifest.json. Archive internals and CSV columns
are DISCOVERED, never assumed. If the API/download is unreachable use --manual-dir (see --help).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

from .common import ROOT, md5sum, write_json, now_iso

ARTICLE_ID = "19291472"
API = "https://api.figshare.com/v2/articles/{id}"
# Fallback expectations recorded from the figshare API on 2026-10-16 (used only to verify manual downloads
# when the API cannot be reached). If figshare changes the files these will mismatch and you will be told.
KNOWN = {
    "Ambulance_final.csv": "edac158bc68eca36e16ee760d01bf540",
    "Road_final.csv": "203ec4d0f16b13a796316846feb12db2",
    "Emergency Vehicle Sirens.zip": "c1ecd379f4733a8cce25d989f8288699",
    "Road Noises.zip": "0a31a070604c32450a2a2c497c5f8d13",
}
ZIP_LABEL = {"Emergency Vehicle Sirens.zip": "siren", "Road Noises.zip": "road"}
MANUAL_HELP = """\
MANUAL DOWNLOAD
1. Open the dataset page in a browser:
   https://figshare.com/articles/media/Large-Scale_Audio_Dataset_for_Emergency_Vehicle_Sirens_and_Road_Noises/19291472
2. Download all four files:  Ambulance_final.csv, Road_final.csv, 'Emergency Vehicle Sirens.zip', 'Road Noises.zip'
3. Put them in one folder and run:
   python -m training.siren_setup_dataset --manual-dir <that folder>
"""


def fetch_listing(article_id: str, url: str | None):
    import httpx
    r = httpx.get(url or API.format(id=article_id), timeout=30, follow_redirects=True)
    r.raise_for_status()
    j = r.json()
    return j, {f["name"]: {"md5": f.get("computed_md5"), "url": f["download_url"], "size": f.get("size")} for f in j["files"]}


def download(url: str, dest: Path, expected_md5: str | None) -> None:
    import httpx
    if dest.exists() and expected_md5 and md5sum(dest) == expected_md5:
        print(f"  ok (already downloaded): {dest.name}")
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    have = tmp.stat().st_size if tmp.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with httpx.stream("GET", url, headers=headers, timeout=60, follow_redirects=True) as r:
        if r.status_code not in (200, 206):
            raise RuntimeError(f"HTTP {r.status_code} for {url}")
        if r.status_code == 200:
            have = 0
        mode = "ab" if have and r.status_code == 206 else "wb"
        total = int(r.headers.get("content-length", 0)) + (have if mode == "ab" else 0)
        done = have if mode == "ab" else 0
        with open(tmp, mode) as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r  {dest.name}: {done / 1e6:.0f}/{total / 1e6:.0f} MB", end="", flush=True)
    print()
    tmp.replace(dest)
    if expected_md5:
        got = md5sum(dest)
        if got != expected_md5:
            raise RuntimeError(f"MD5 mismatch for {dest.name}: expected {expected_md5}, got {got}. Delete the file and retry.")
        print(f"  MD5 verified: {dest.name}")


def extract(zip_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename
            if name.endswith("/") or not name.lower().endswith(".wav"):
                continue
            target = (out_dir / name).resolve()
            if not str(target).startswith(str(out_dir.resolve())):
                raise RuntimeError(f"unsafe path in archive: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", default=str(ROOT / "data" / "siren"))
    ap.add_argument("--manual-dir", help="folder containing the 4 manually downloaded files")
    ap.add_argument("--article-id", default=ARTICLE_ID)
    ap.add_argument("--api-url", help="override figshare API URL")
    ap.add_argument("--skip-extract", action="store_true")
    ap.add_argument("--print-manual", action="store_true")
    a = ap.parse_args(argv)
    if a.print_manual:
        print(MANUAL_HELP); return 0
    dest = Path(a.dest)
    raw = dest / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    listing, license_info = {}, None
    if a.manual_dir:
        src = Path(a.manual_dir)
        for name in KNOWN:
            if not (src / name).exists():
                print(f"Missing {name} in {src}\n\n{MANUAL_HELP}"); return 2
            if not (raw / name).exists():
                shutil.copy2(src / name, raw / name)
        listing = {n: {"md5": KNOWN[n]} for n in KNOWN}
    else:
        try:
            meta, listing = fetch_listing(a.article_id, a.api_url)
            license_info = (meta.get("license") or {}).get("name")
            print(f"Dataset: {meta.get('title')}  |  license: {license_info}  |  version {meta.get('version')}")
        except Exception as exc:
            print(f"Could not reach the figshare API ({exc}).\n\n{MANUAL_HELP}"); return 2
        missing = [n for n in KNOWN if n not in listing]
        if missing:
            print(f"WARNING: figshare file list changed; missing expected files: {missing}\nFiles now: {list(listing)}")
        for name, info in listing.items():
            print(f"Downloading {name} ...")
            try:
                download(info["url"], raw / name, info.get("md5"))
            except Exception as exc:
                print(f"  FAILED: {exc}\n\n{MANUAL_HELP}"); return 2
    for name, info in listing.items():
        if (raw / name).exists() and info.get("md5") and md5sum(raw / name) != info["md5"]:
            print(f"MD5 mismatch: {name}"); return 3
    counts = {}
    if not a.skip_extract:
        for zname, sub in ZIP_LABEL.items():
            zp = raw / zname
            if not zp.exists():
                print(f"Missing archive {zname}; cannot extract."); return 2
            print(f"Extracting {zname} -> audio/{sub} ...")
            counts[sub] = extract(zp, dest / "audio" / sub)
            print(f"  {counts[sub]} WAV files")
    manifest = {"created": now_iso(), "article_id": a.article_id, "license": license_info or "CC0 (per figshare API, 2026-10-16)",
                "files": {n: {"md5": i.get("md5")} for n, i in listing.items()}, "wav_counts": counts}
    write_json(dest / "manifest.json", manifest)
    print(f"\nDone. Next:  python -m training.siren_validate_dataset --dest {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
