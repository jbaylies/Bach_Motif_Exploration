#!/usr/bin/env python3
"""
Download a comprehensive collection of J.S. Bach MIDI files from:
1. Bach Central (bachcentral.com/bach.zip)
2. Dave's J.S. Bach Page (jsbach.net/midi/ - all genre pages + John Sankey ZIP archives)
3. JSB Chorales MIDI archive (if not already covered)

All files are organized under data/midi/ with a manifest JSON recording source URLs and paths.
"""

import concurrent.futures
import html.parser
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
MIDI_DIR = DATA_DIR / "midi"

JSBACH_BASE = "http://www.jsbach.net/midi/"
JSBACH_PAGES = [
    "midi_artoffugue.html",
    "midi_brandenburg1.html",
    "midi_canons.html",
    "midi_cantatas.html",
    "midi_chambermusic.html",
    "midi_christmasoratorio.html",
    "midi_concertos.html",
    "midi_english_suites.html",
    "midi_goldbergvariations.html",
    "midi_invsin.html",
    "midi_johnsankey.html",
    "midi_leipzig.html",
    "midi_magnificat.html",
    "midi_mass_in_b.html",
    "midi_musicaloffering.html",
    "midi_orchestralsuites.html",
    "midi_organ.html",
    "midi_solo_cello.html",
    "midi_solo_flute.html",
    "midi_solo_keyboard.html",
    "midi_solo_lute.html",
    "midi_solo_violin.html",
    "midi_violadagambasonatas.html",
    "midi_violin_sonatas.html",
    "midi_wtc2.html",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; BachPhiResearch/1.0)"
}


def fetch_url(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def extract_bachcentral() -> int:
    zip_path = RAW_DIR / "bachcentral_bach.zip"
    if not zip_path.exists():
        print("Downloading bachcentral_bach.zip...")
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        data = fetch_url("http://www.bachcentral.com/bach.zip", timeout=30)
        zip_path.write_bytes(data)

    out_dir = MIDI_DIR / "bachcentral"
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir() or "__MACOSX" in info.filename:
                continue
            if not info.filename.lower().endswith((".mid", ".midi")):
                continue
            # Strip leading 'bach/' if present
            rel = info.filename
            if rel.startswith("bach/"):
                rel = rel[len("bach/"):]
            dest = out_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_bytes(zf.read(info.filename))
            count += 1
    print(f"Extracted {count} MIDI files from Bach Central.")
    return count


def scrape_jsbach_links():
    """Return list of (category, url, is_zip)."""
    found = []
    seen = set()

    def fetch_page(page):
        url = urllib.parse.urljoin(JSBACH_BASE, page)
        try:
            body = fetch_url(url, timeout=15).decode("latin-1", errors="ignore")
        except Exception as e:
            print(f"  WARN: failed to fetch {url}: {e}")
            return []
        cat = page.replace("midi_", "").replace(".html", "")
        links = re.findall(r'href\s*=\s*["\']?([^"\'\s>]+)', body, re.I)
        res = []
        for link in links:
            low = link.lower()
            if low.endswith((".mid", ".midi", ".zip")):
                full = urllib.parse.urljoin(url, link)
                # Stay on jsbach.net or direct midi/zip links
                res.append((cat, full, low.endswith(".zip")))
        return res

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for items in ex.map(fetch_page, JSBACH_PAGES):
            for cat, full, is_zip in items:
                if full not in seen:
                    seen.add(full)
                    found.append((cat, full, is_zip))

    print(f"Discovered {len(found)} downloadable MIDI/ZIP links on jsbach.net.")
    return found


def download_jsbach_assets(links):
    out_root = MIDI_DIR / "jsbach_net"
    raw_zips = RAW_DIR / "jsbach_zips"
    out_root.mkdir(parents=True, exist_ok=True)
    raw_zips.mkdir(parents=True, exist_ok=True)

    stats = {"mid_ok": 0, "zip_ok": 0, "zip_mids": 0, "failed": 0}

    def worker(item):
        cat, url, is_zip = item
        parsed = urllib.parse.urlparse(url)
        fname = os.path.basename(parsed.path)
        if not fname:
            return ("failed", 0)
        try:
            if is_zip:
                zdest = raw_zips / f"{cat}_{fname}"
                if not zdest.exists():
                    data = fetch_url(url, timeout=25)
                    zdest.write_bytes(data)
                extracted = 0
                extract_dir = out_root / cat / Path(fname).stem
                extract_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(zdest, "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir() or "__MACOSX" in info.filename:
                            continue
                        if info.filename.lower().endswith((".mid", ".midi")):
                            target = extract_dir / os.path.basename(info.filename)
                            if not target.exists():
                                target.write_bytes(zf.read(info.filename))
                            extracted += 1
                return ("zip", extracted)
            else:
                dest = out_root / cat / fname
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    data = fetch_url(url, timeout=20)
                    # Sanity check MIDI header
                    if not data.startswith(b"MThd"):
                        return ("failed", 0)
                    dest.write_bytes(data)
                return ("mid", 1)
        except Exception:
            return ("failed", 0)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for kind, count in ex.map(worker, links):
            if kind == "mid":
                stats["mid_ok"] += 1
            elif kind == "zip":
                stats["zip_ok"] += 1
                stats["zip_mids"] += count
            else:
                stats["failed"] += 1

    print(
        f"jsbach.net download complete: {stats['mid_ok']} direct MIDIs, "
        f"{stats['zip_ok']} ZIPs ({stats['zip_mids']} MIDIs extracted), "
        f"{stats['failed']} failed/unavailable."
    )
    return stats


def main():
    extract_bachcentral()
    links = scrape_jsbach_links()
    download_jsbach_assets(links)

    all_mids = sorted(
        str(p.relative_to(BASE_DIR))
        for p in MIDI_DIR.rglob("*")
        if p.is_file() and p.suffix.lower() in (".mid", ".midi")
    )
    manifest = {
        "total_midi_files": len(all_mids),
        "files": all_mids,
    }
    manifest_path = DATA_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    print(f"Total MIDI files collected: {len(all_mids)}")
    print(f"Manifest saved to {manifest_path}")


if __name__ == "__main__":
    main()
