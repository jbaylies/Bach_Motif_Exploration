"""Fetch the pinned noncommercial study corpus from Tobis Notenarchiv."""

import csv
import hashlib
import http.client
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data" / "raw" / "tobis"
MANIFEST = ROOT / "data" / "tobis.csv"
local = threading.local()


def fetch(row):
    url = urlsplit(row["url"])
    path = FOLDER / Path(url.path).name
    if url.hostname != "www.tobis-notenarchiv.de" or path.suffix.lower() not in (".mid", ".zip"):
        raise ValueError(row["url"])
    expected = row["sha256"]
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
        return
    for retry in range(3):
        try:
            time.sleep(0.2 + retry * 2)
            if not getattr(local, "client", None):
                local.client = http.client.HTTPSConnection(url.hostname, timeout=25)
            local.client.request(
                "GET", url.path, headers={"User-Agent": "BachMotifExploration/1.0 (noncommercial research)"}
            )
            response = local.client.getresponse()
            content = response.read()
            if response.status != 200 or not content.startswith(
                b"PK" if path.suffix == ".zip" else b"MThd"
            ):
                raise ValueError(f"HTTP {response.status}, invalid score")
            if hashlib.sha256(content).hexdigest() != expected:
                raise ValueError("source checksum changed")
            path.write_bytes(content)
            return
        except (OSError, ValueError, http.client.HTTPException) as exc:
            local.client = None
            if retry == 2:
                print(path.name, exc, flush=True)
                return path.name


def main():
    FOLDER.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(MANIFEST.open()))
    failures = []
    with ThreadPoolExecutor(4) as pool:
        for i, failed in enumerate(pool.map(fetch, rows), 1):
            if failed:
                failures.append(failed)
            if i % 100 == 0:
                print(f"{i}/{len(rows)}", flush=True)
    if failures:
        raise SystemExit(f"{len(failures)} downloads failed. Rerun to resume.")


if __name__ == "__main__":
    main()
