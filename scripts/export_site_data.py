#!/usr/bin/env python3
"""Export the explorer dataset, Web Audio events and engraved score excerpts."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hashlib import sha256
from catalogue import read_csv, RESULTS
from analyze_bach_phi import PARSERS, extract_voices
from score import excerpt as score_excerpt, LETTERS

BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_JSON = BASE_DIR / "results" / "bach_phi_analysis.json"
OUT_JSON = BASE_DIR / "site" / "data" / "bach_explorer_data.json"


def score_focus(path):
    """Center the marked passage in scrollable scores on narrow screens."""
    svg = ElementTree.parse(path)
    page = svg.find(".//*[@class='definition-scale']")
    width = float(page.get("viewBox").split()[2])
    margin = float(page.find("./*[@class='page-margin']").get("transform").split("(")[1].split(",")[0])
    xs = [float(text.get("x")) for text in page.findall(".//*[@class='dir']/{*}text")]
    return round((margin + (min(xs) + max(xs)) / 2) / width, 4)


def export(mei_dir):
    raw = json.loads(RESULTS_JSON.read_text())
    summary = raw["summary"]
    works = raw["works_with_findings"]

    motif_records = []
    double_cross_records = []

    mid_id = 0
    for w in works:
        rel_path = w["rel_path"]
        selected = [
            i
            for i, m in enumerate(w["motifs"])
            if (m["motif_type"] == "BACH" or m["detection_mode"] == "grand_staff_cross")
            and not m.get("in_repeated_pass", False)
            and m.get("enharmonic_verified", True) is not False
        ]
        if not selected and not w["double_crosses"]:
            continue

        bwv, pretty_title = w["bwv"], w["title"]
        path = BASE_DIR / rel_path
        if sha256(path.read_bytes()).hexdigest() != w["sha256"]:
            raise ValueError(f"Stale analysis for {path}")
        song = PARSERS[path.suffix.lower()][1](path)
        # Known keys omitted in some MIDI transcriptions.
        if not song.key_sigs and bwv in ("BWV 876", "BWV 811", "BWV 537"):
            song.key_sigs.append((0, -1 if bwv == "BWV 811" else -3))
        voices = dict(extract_voices(song.notes, song.ticks_per_beat))
        ids = {}
        for i in selected:
            m = w["motifs"][i]
            hit = dict(m, events=[song.notes[index] for index in m["event_ids"]])
            mid_id += 1
            ids[i] = mid_id
            excerpt, mei = score_excerpt(song, voices, hit)
            (mei_dir / f"{mid_id}.mei").write_text(mei)
            g = m["geometry"]
            p = m["phi"]
            best_phi_dist = min(
                p["notated_bars"]["min_phi_dist"],
                p["bars"]["min_phi_dist"],
                p["ticks"]["min_phi_dist"],
                p["seconds"]["min_phi_dist"],
                p["notes"]["min_phi_dist"],
            )
            straddles_any = any(
                p[k]["straddles_phi_major"] or p[k]["straddles_phi_minor"]
                for k in ("notated_bars", "bars", "ticks", "seconds", "notes")
            )

            cross_pts = [
                {
                    "letter": LETTERS[n.pitch % 12],
                    "t": round((n.start_tick - m["start_tick"]) / song.ticks_per_beat, 4),
                    "p": n.pitch,
                    "name": name,
                }
                for n, name in zip(hit["events"], g["note_names"])
            ]

            motif_records.append(
                {
                    "id": mid_id,
                    "file": rel_path,
                    "motif_type": m["motif_type"],
                    "source_format": w.get("source_format", "midi"),
                    "repeats_detected": w.get("repeats_detected", 0),
                    "folded_repeat_bar_count": w.get("folded_repeat_bar_count", 0),
                    "enharmonic_verified": m.get("enharmonic_verified"),
                    "bwv": bwv,
                    "title": pretty_title,
                    "detection_mode": m["detection_mode"],
                    "voice": m.get("voice_display", m["voice"]),
                    "start_bar": m["start_bar"],
                    "center_bar": m["center_bar"],
                    "end_bar": m["end_bar"],
                    "total_bars": w["total_bars"],
                    "notated_start_bar": m["notated_start_bar"],
                    "notated_center_bar": m["notated_center_bar"],
                    "notated_end_bar": m["notated_end_bar"],
                    "notated_total_bars": w["notated_total_bars"],
                    "total_seconds": w["total_seconds"],
                    "is_cross": g["is_cross"],
                    "contour_type": g["contour_type"],
                    "intervals": g["intervals"],
                    "note_names": g["note_names"],
                    "cross_angle_deg": g["cross_angle_deg"],
                    "cross_u": g["cross_u"],
                    "cross_v": g["cross_v"],
                    "time_span_beats": g["time_span_beats"],
                    "pitch_span_semitones": g["pitch_span_semitones"],
                    "cross_area": g["cross_area"],
                    "voice_crossing": m["contrapuntal_voice_crossing"],
                    "phi": p,
                    "best_phi_dist": round(best_phi_dist, 5),
                    "straddles_phi_any": straddles_any,
                    "cross_pts": cross_pts,
                    "excerpt": excerpt,
                }
            )

        for dc in w["double_crosses"]:
            dc_copy = dict(dc, large_id=ids[dc["large_index"]], small_id=ids[dc["small_index"]])
            dc_copy["bwv"] = bwv
            dc_copy["title"] = pretty_title
            double_cross_records.append(dc_copy)

    # Sort motifs: crosses first, then direct_melodic > grand_staff_cross > salient > downbeat, then closest to notated Phi
    mode_rank = {
        "direct_melodic": 0,
        "grand_staff_cross": 1,
        "salient_long_note": 2,
        "structural_downbeat": 3,
    }
    motif_records.sort(
        key=lambda r: (
            0 if r["is_cross"] else 1,
            mode_rank.get(r["detection_mode"], 3),
            r["phi"]["notated_bars"]["min_phi_dist"],
        )
    )

    subprocess.run(
        ["node", BASE_DIR / "scripts/engrave.mjs", mei_dir, OUT_JSON.parent / "scores"], check=True
    )
    for record in motif_records:
        record["excerpt"]["focus"] = score_focus(OUT_JSON.parent / "scores" / f"{record['id']}.svg")
    for filename in ("bwv_coverage.csv", "file_inventory.csv", "work_statistics.csv"):
        (OUT_JSON.parent / filename).write_bytes((RESULTS / filename).read_bytes())
    coverage = read_csv(RESULTS / "bwv_coverage.csv")
    stats = {r["bwv"]: r for r in read_csv(RESULTS / "work_statistics.csv")}
    payload = {
        "catalogue": [{**r, "crosses": stats.get(r["bwv"], {}).get("crosses")} for r in coverage],
        "summary": summary,
        "motifs": motif_records,
        "double_crosses": double_cross_records,
    }
    OUT_JSON.write_text(json.dumps(payload, separators=(",", ":")))
    size_kb = OUT_JSON.stat().st_size / 1024.0
    print(
        f"Exported {len(motif_records)} B-A-C-H motifs and {len(double_cross_records)} double-crosses to {OUT_JSON} ({size_kb:.1f} KB)."
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        export(Path(tmp))
