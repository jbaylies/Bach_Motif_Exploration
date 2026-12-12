#!/usr/bin/env python3
"""Export the explorer dataset, Web Audio events and engraved score excerpts."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from midi_parser import parse_midi
from kern_parser import parse_kern
from analyze_bach_phi import analyze_song, extract_voices
from score import excerpt as score_excerpt, LETTERS

BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_JSON = BASE_DIR / "results" / "bach_phi_analysis.json"
OUT_JSON = BASE_DIR / "site" / "data" / "bach_explorer_data.json"

PRETTY_TITLES = {
    "data/midi/bachcentral/wtcbkii/prelude7.mid": ("BWV 876", "Well-Tempered Clavier Book II — Prelude No. 7 in E♭ major"),
    "data/midi/bachcentral/wtcbkii/fugue7.mid": ("BWV 876", "Well-Tempered Clavier Book II — Fugue No. 7 in E♭ major"),
    "data/midi/jsbach_net/goldbergvariations/988-v30.mid": ("BWV 988", "Goldberg Variations — Variation 30 (Quodlibet)"),
    "data/midi/jsbach_net/goldbergvariations/bwv988x/988-v30.mid": ("BWV 988", "Goldberg Variations — Variation 30 (Quodlibet)"),
    "data/midi/jsbach_net/organ/bwv537.mid": ("BWV 537", "Fantasia and Fugue in C minor for Organ"),
    "data/midi/jsbach_net/leipzig/bwv654.mid": ("BWV 654", "Leipzig Chorale — Schmücke dich, o liebe Seele"),
    "data/midi/jsbach_net/leipzig/bwv651.mid": ("BWV 651", "Leipzig Chorale — Fantasia super Komm, Heiliger Geist"),
    "data/midi/jsbach_net/leipzig/bwv661.mid": ("BWV 661", "Leipzig Chorale — Nun komm, der Heiden Heiland"),
    "data/midi/bachcentral/aof/unfin.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus XIV (Unfinished Quadruple Fugue)"),
    "data/midi/bachcentral/aof/tri2.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus XI (Triple Fugue)"),
    "data/midi/bachcentral/aof/tri1.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus VIII (Triple Fugue)"),
    "data/midi/bachcentral/aof/cnt1.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus V (Counter-Fugue)"),
    "data/midi/bachcentral/aof/inver1.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus XII (Mirror Fugue)"),
    "data/midi/bachcentral/aof/inver2.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus XIII (Mirror Fugue)"),
    "data/midi/bachcentral/aof/reg1.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus I"),
    "data/midi/jsbach_net/artoffugue/1080-c01.mid": ("BWV 1080", "The Art of Fugue — Contrapunctus I (jsbach.net)"),
    "data/midi/jsbach_net/english_suites/bwv811/bwv811h.mid": ("BWV 811", "English Suite No. 6 in D minor — 7. Gigue"),
    "data/midi/jsbach_net/english_suites/bwv811/bwv811e.mid": ("BWV 811", "English Suite No. 6 in D minor — 5. Sarabande Double"),
    "data/midi/jsbach_net/english_suites/bwv807/bwv807b.mid": ("BWV 807", "English Suite No. 2 in A minor — 2. Allemande"),
    "data/midi/bachcentral/organ/catech8.mid": ("BWV 678", "Clavier-Übung III (Catechism Chorales) — Movement 8"),
    "data/midi/bachcentral/organ/catechor.mid": ("BWV 671", "Clavier-Übung III — Catechism Chorale"),
    "data/midi/bachcentral/organ/prefug2.mid": ("BWV 532–548", "Organ Prelude and Fugue (Bach Central #2)"),
    "data/midi/bachcentral/organ/trio3a.mid": ("BWV 527", "Organ Trio Sonata No. 3 in D minor — I. Andante"),
    "data/midi/bachcentral/organ/trio3b.mid": ("BWV 527", "Organ Trio Sonata No. 3 in D minor — II. Adagio e dolce"),
    "data/midi/bachcentral/brandenb/brand2.mid": ("BWV 1047", "Brandenburg Concerto No. 2 in F major"),
    "data/midi/bachcentral/brandenb/brand41.mid": ("BWV 1049", "Brandenburg Concerto No. 4 in G major — I. Allegro"),
    "data/midi/bachcentral/cantatas/jesu1.mid": ("BWV 147", "Cantata 'Herz und Mund und Tat und Leben' — Jesu, Joy of Man's Desiring"),
    "data/midi/bachcentral/cantatas/jesu2.mid": ("BWV 147", "Cantata BWV 147 — Jesu, Joy of Man's Desiring (excerpt)"),
    "data/midi/bachcentral/chorales/11jesu.mid": ("BWV 227", "Chorale — Jesu, meine Freude"),
    "data/midi/bachcentral/fugues/fuguegm.mid": ("BWV 578", "Little Fugue in G minor"),
    "data/midi/bachcentral/sinfon/sinfon9.mid": ("BWV 795", "Sinfonia No. 9 in F minor"),
    "data/midi/jsbach_net/christmasoratorio/bwv0248a.mid": ("BWV 248", "Christmas Oratorio — Part I"),
    "data/midi/jsbach_net/christmasoratorio/bwv0248b.mid": ("BWV 248", "Christmas Oratorio — Part II"),
    "data/midi/jsbach_net/christmasoratorio/bwv0248d.mid": ("BWV 248", "Christmas Oratorio — Part IV"),
    "data/midi/jsbach_net/concertos/bwv1063.mid": ("BWV 1063", "Concerto for 3 Harpsichords in D minor"),
    "data/midi/jsbach_net/leipzig/bwv667.mid": ("BWV 667", "Leipzig Chorale — Komm, Gott Schöpfer, Heiliger Geist"),
    "data/midi/jsbach_net/magnificat/bwv0243.mid": ("BWV 243", "Magnificat in D major"),
    "data/midi/jsbach_net/mass_in_b/bjsbmm01.mid": ("BWV 232", "Mass in B minor — Kyrie eleison"),
    "data/midi/jsbach_net/mass_in_b/bwv232/bjsbmm22.mid": ("BWV 232", "Mass in B minor — Confiteor / Et expecto"),
    "data/midi/jsbach_net/organ/jsbwv541.mid": ("BWV 541", "Prelude and Fugue in G major for Organ"),
    "data/midi/jsbach_net/organ/bwv588.mid": ("BWV 588", "Canzona in D minor for Organ"),
    "data/midi/jsbach_net/orchestralsuites/bwv1066/FORLANE.mid": ("BWV 1066", "Orchestral Suite No. 1 in C major — Forlane"),
    "data/midi/jsbach_net/orchestralsuites/bwv1066/MENUET.mid": ("BWV 1066", "Orchestral Suite No. 1 in C major — Menuet"),
    "data/midi/jsbach_net/solo_cello/bwv1011/cs5-3cou.mid": ("BWV 1011", "Cello Suite No. 5 in C minor — Courante"),
    "data/midi/jsbach_net/solo_violin/bwv1004/vp2-3sar.mid": ("BWV 1004", "Violin Partita No. 2 in D minor — Sarabande"),
    "data/midi/jsbach_net/solo_violin/bwv1005/vs3-1ada.mid": ("BWV 1005", "Violin Sonata No. 3 in C major — 1. Adagio"),
    "data/midi/jsbach_net/solo_violin/bwv1005/vs3-2fug.mid": ("BWV 1005", "Violin Sonata No. 3 in C major — 2. Fuga"),
}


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

        # Pretty BWV & title
        if rel_path in PRETTY_TITLES:
            bwv, pretty_title = PRETTY_TITLES[rel_path]
        else:
            bwv = w["bwv"] or "—"
            pretty_title = w["title"]

        # Resolve the actual detector events, including repeated pitches, chords
        # and retrogrades. Never substitute the first matching pitch in a window.
        path = BASE_DIR / rel_path
        song = parse_kern(path) if w["source_format"] == "kern_score" else parse_midi(path)
        # These transcriptions omit the key meta event. The work titles above
        # identify the signatures unambiguously.
        if not song.key_sigs and rel_path in PRETTY_TITLES:
            if "in E♭ major" in pretty_title:
                song.key_sigs.append((0, -3))
            elif "in D minor" in pretty_title:
                song.key_sigs.append((0, -1))
            elif "in C minor" in pretty_title:
                song.key_sigs.append((0, -3))
        voices = dict(extract_voices(song.notes, song.ticks_per_beat))
        hits = analyze_song(path, BASE_DIR, w["source_format"], song=song, include_events=True)["motifs"]
        if [hit["signature_key"] for hit in hits] != [m["signature_key"] for m in w["motifs"]]:
            raise ValueError(f"Stale analysis for {rel_path}. Run analyze_bach_phi.py first.")
        for i in selected:
            m, hit = w["motifs"][i], hits[i]
            mid_id += 1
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
            dc_copy = dict(dc)
            dc_copy["bwv"] = bwv
            dc_copy["title"] = pretty_title
            double_cross_records.append(dc_copy)

    # Sort motifs: crosses first, then direct_melodic > grand_staff_cross > salient > downbeat, then closest to notated Phi
    mode_rank = {"direct_melodic": 0, "grand_staff_cross": 1, "salient_long_note": 2, "structural_downbeat": 3}
    motif_records.sort(
        key=lambda r: (
            0 if r["is_cross"] else 1,
            mode_rank.get(r["detection_mode"], 3),
            r["phi"]["notated_bars"]["min_phi_dist"],
        )
    )

    subprocess.run(["node", BASE_DIR / "scripts/engrave.mjs", mei_dir, OUT_JSON.parent / "scores"], check=True)
    for record in motif_records:
        record["excerpt"]["focus"] = score_focus(OUT_JSON.parent / "scores" / f"{record['id']}.svg")
    payload = {
        "summary": summary,
        "motifs": motif_records,
        "double_crosses": double_cross_records,
    }
    OUT_JSON.write_text(json.dumps(payload, separators=(",", ":")))
    size_kb = OUT_JSON.stat().st_size / 1024.0
    print(f"Exported {len(motif_records)} B-A-C-H motifs and {len(double_cross_records)} double-crosses to {OUT_JSON} ({size_kb:.1f} KB).")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        export(Path(tmp))
