#!/usr/bin/env python3
"""
Download authoritative Humdrum **kern J.S. Bach score repositories from GitHub:
- craigsapp/bach-370-chorales       (370 Four-part Chorales, BWV 253–438+)
- craigsapp/art-of-the-fugue        (The Art of Fugue, BWV 1080)
- craigsapp/bach-musical-offering   (The Musical Offering, BWV 1079)
- musedata/humdrum-bach-brandenburg (Brandenburg Concertos, BWV 1046–1051)

Extracts .krn files into data/kern/<repo_name>/.
"""

import json
import os
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw" / "kern_zips"
KERN_DIR = BASE_DIR / "data" / "kern"

REPOS = [
    ("bach-370-chorales", "https://github.com/craigsapp/bach-370-chorales/archive/refs/heads/master.zip"),
    ("art-of-the-fugue", "https://github.com/craigsapp/art-of-the-fugue/archive/refs/heads/master.zip"),
    ("bach-musical-offering", "https://github.com/craigsapp/bach-musical-offering/archive/refs/heads/master.zip"),
    ("brandenburg", "https://github.com/musedata/humdrum-bach-brandenburg/archive/refs/heads/master.zip"),
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; BachPhiResearch/1.0)"}


def download_and_extract(name: str, url: str) -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    zpath = RAW_DIR / f"{name}.zip"
    if not zpath.exists():
        print(f"Downloading {name} from {url} ...")
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            zpath.write_bytes(resp.read())

    out_dir = KERN_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(zpath, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if not info.filename.lower().endswith(".krn"):
                continue
            # Preserve relative path under kern/ or top-level
            fname = os.path.basename(info.filename)
            dest = out_dir / fname
            if not dest.exists():
                dest.write_bytes(zf.read(info.filename))
            count += 1
    print(f"  {name}: {count} .krn score files")
    return count


def main():
    total = 0
    for name, url in REPOS:
        try:
            total += download_and_extract(name, url)
        except Exception as e:
            print(f"  WARN: failed {name}: {e}")

    all_krns = sorted(
        str(p.relative_to(BASE_DIR))
        for p in KERN_DIR.rglob("*.krn")
        if p.is_file()
    )
    manifest_path = BASE_DIR / "data" / "kern_manifest.json"
    manifest_path.write_text(json.dumps({"total_kern_files": len(all_krns), "files": all_krns}, indent=2))
    print(f"Total Humdrum **kern score files collected: {len(all_krns)}")


if __name__ == "__main__":
    main()
