#!/usr/bin/env python3
"""
Export a compact, VexFlow-ready JSON dataset (site/data/bach_explorer_data.json)
from results/bach_phi_analysis.json + the raw MIDI files.

For each detected B-A-C-H motif, extracts:
- A clean musical excerpt (~4-6 notes before & after the motif) from the same voice
- VexFlow-ready note objects (key, accidental, duration, midi pitch, is_motif, letter)
- Automatic clef selection (treble vs bass)
- Exact 2D pitch-time coordinates for the cross-geometry visualizer
- Golden ratio metrics across bars, ticks, seconds, and note-count
- Double-cross metadata linking larger & smaller crosses
"""

import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from midi_parser import NoteEvent, parse_midi
from kern_parser import parse_kern
from analyze_bach_phi import extract_voices

BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_JSON = BASE_DIR / "results" / "bach_phi_analysis.json"
OUT_JSON = BASE_DIR / "site" / "data" / "bach_explorer_data.json"

# Standard pitch-class spellings optimized for Bach's D-minor / G-minor / C-minor / B-flat contexts
VEX_SPELLINGS = {
    0: ("c", None),
    1: ("c#", "#"),
    2: ("d", None),
    3: ("eb", "b"),
    4: ("e", None),
    5: ("f", None),
    6: ("f#", "#"),
    7: ("g", None),
    8: ("ab", "b"),
    9: ("a", None),
    10: ("bb", "b"),
    11: ("b", "n"),
}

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


def quantize_vex_duration(beats: float) -> Tuple[str, float, bool]:
    """
    Map beat duration to (vexflow_code, quantized_beats, is_dotted).
    """
    candidates = [
        ("w", 4.0, False),
        ("hd", 3.0, True),
        ("h", 2.0, False),
        ("qd", 1.5, True),
        ("q", 1.0, False),
        ("8d", 0.75, True),
        ("8", 0.5, False),
        ("16", 0.25, False),
    ]
    best = min(candidates, key=lambda c: abs(math.log(max(0.125, beats) / c[1])))
    return best


def midi_to_vex_key(pitch: int) -> Tuple[str, str]:
    octave = (pitch // 12) - 1
    step, acc = VEX_SPELLINGS[pitch % 12]
    return f"{step}/{octave}", acc


def extract_excerpt_for_motif(song, voices_dict: Dict[str, List[NoteEvent]], motif: Dict) -> Dict:
    """
    Extract ~12-16 notes around the motif from its voice stream, formatted for VexFlow + Web Audio.
    """
    v_notes = voices_dict.get(motif["voice"])
    if not v_notes:
        # Fallback: pick voice with notes matching start_tick
        v_notes = sorted(song.notes, key=lambda n: (n.start_tick, n.pitch))

    s_tick = motif["start_tick"]
    e_tick = motif["end_tick"]
    motif_pitches = motif["geometry"]["pitches"]
    tpb = song.ticks_per_beat

    # Find indices of notes within [s_tick, e_tick]
    in_window = [i for i, n in enumerate(v_notes) if s_tick - 2 <= n.start_tick <= e_tick + 2]
    if not in_window:
        # Fallback: synthetic 4 notes
        return {
            "clef": "bass" if sum(motif_pitches) / 4 < 60 else "treble",
            "time_sig": "4/4",
            "notes": [
                {
                    "key": midi_to_vex_key(p)[0],
                    "acc": midi_to_vex_key(p)[1],
                    "dur": "q",
                    "dotted": False,
                    "beats": 1.0,
                    "midi": p,
                    "is_motif": True,
                    "letter": ["B", "A", "C", "H"][idx],
                    "rel_beat": float(idx),
                }
                for idx, p in enumerate(motif_pitches)
            ],
        }

    first_idx = in_window[0]
    last_idx = in_window[-1]

    # Identify the exact 4 motif note indices inside v_notes
    target_pcs = [10, 9, 0, 11]
    motif_indices = []
    search_idx = first_idx
    for step_i, target_p in enumerate(motif_pitches):
        found = None
        for k in range(search_idx, min(len(v_notes), last_idx + 4)):
            if v_notes[k].pitch == target_p:
                found = k
                search_idx = k + 1
                break
        if found is not None:
            motif_indices.append(found)

    # Take up to 4 context notes before and 4 context notes after, capped at 18 notes total
    ctx_before = 4
    ctx_after = 4
    win_start = max(0, first_idx - ctx_before)
    win_end = min(len(v_notes), last_idx + 1 + ctx_after)
    if win_end - win_start > 18:
        # Trim context symmetrically around motif
        win_start = max(0, first_idx - 2)
        win_end = min(len(v_notes), last_idx + 3)
        if win_end - win_start > 18:
            win_end = win_start + 18

    slice_notes = v_notes[win_start:win_end]
    motif_idx_map = {idx - win_start: ["B", "A", "C", "H"][j] for j, idx in enumerate(motif_indices)}

    avg_pitch = sum(n.pitch for n in slice_notes) / max(1, len(slice_notes))
    clef = "bass" if avg_pitch < 60 else "treble"

    t0 = slice_notes[0].start_tick
    out_notes = []
    for i, n in enumerate(slice_notes):
        # Use inter-onset interval (capped by actual duration * 2) for cleaner notation
        dur_beats = max(0.25, n.duration_ticks / tpb)
        if i + 1 < len(slice_notes):
            ioi = (slice_notes[i + 1].start_tick - n.start_tick) / tpb
            if 0.2 <= ioi <= 4.0:
                eff_beats = min(4.0, max(dur_beats, ioi)) if dur_beats < ioi * 0.9 else dur_beats
            else:
                eff_beats = dur_beats
        else:
            eff_beats = dur_beats

        vex_dur, q_beats, is_dotted = quantize_vex_duration(eff_beats)
        key, acc = midi_to_vex_key(n.pitch)
        letter = motif_idx_map.get(i)
        # Always force explicit flat on B and natural on H for the motif notes
        if letter == "B":
            acc = "b"
        elif letter == "H":
            acc = "n"

        out_notes.append(
            {
                "key": key,
                "acc": acc,
                "dur": vex_dur,
                "dotted": is_dotted,
                "beats": q_beats,
                "midi": n.pitch,
                "is_motif": letter is not None,
                "letter": letter,
                "rel_beat": round((n.start_tick - t0) / tpb, 3),
                "dur_beats": round(dur_beats, 3),
            }
        )

    # Time signature at motif start
    ts_num, ts_den = 4, 4
    for t, num, den in sorted(song.time_sigs, key=lambda x: x[0]):
        if t <= s_tick:
            ts_num, ts_den = num, den
        else:
            break

    return {
        "clef": clef,
        "time_sig": f"{ts_num}/{ts_den}",
        "notes": out_notes,
    }


def extract_grand_staff_excerpt(song, motif: Dict) -> Dict:
    """
    Extract a Grand Staff (treble + bass) excerpt around a grand_staff_cross motif.
    Groups simultaneous notes into chords per stave and highlights the 4 cross notes.
    """
    tpb = song.ticks_per_beat
    s_tick = motif["start_tick"]
    e_tick = motif["end_tick"]
    motif_pitches = motif["geometry"]["pitches"]
    mtype = motif["motif_type"]
    letters = (
        ["B", "A", "C", "H"]
        if mtype == "BACH"
        else (["B", "H", "A", "C"] if mtype == "BACH_X_cross" else ["H", "C", "A", "B"])
    )

    # Window: 2 beats before start to 2 beats after end
    w_start = max(0, s_tick - int(2.0 * tpb))
    w_end = e_tick + int(2.0 * tpb)
    win_notes = sorted(
        [n for n in song.notes if n.channel != 9 and w_start <= n.start_tick <= w_end],
        key=lambda n: (n.start_tick, n.pitch),
    )

    # Identify exact 4 motif notes (closest match in pitch & time within [s_tick, e_tick])
    motif_note_map = {}  # id(n) -> letter
    used_ids = set()
    for idx, target_p in enumerate(motif_pitches):
        # Match pitch within [s_tick - 2, e_tick + 2]
        cands = [
            n for n in win_notes
            if n.pitch == target_p and id(n) not in used_ids and s_tick - 4 <= n.start_tick <= e_tick + 4
        ]
        if cands:
            # Prefer earliest for first note, latest for last note
            chosen = cands[0] if idx == 0 else (cands[-1] if idx == 3 else cands[0])
            motif_note_map[id(chosen)] = letters[idx]
            used_ids.add(id(chosen))

    t0 = win_notes[0].start_tick if win_notes else s_tick

    def build_stave(notes_subset):
        if not notes_subset:
            return []
        # Cluster simultaneous notes (within 1/32 beat) -> pick motif note if present, else outer note
        tol = max(1, tpb // 32)
        clusters = []
        cur = [notes_subset[0]]
        for n in notes_subset[1:]:
            if n.start_tick - cur[0].start_tick <= tol:
                cur.append(n)
            else:
                clusters.append(cur)
                cur = [n]
        clusters.append(cur)

        # Cap at 14 events centered around motif
        if len(clusters) > 14:
            m_idxs = [i for i, c in enumerate(clusters) if any(id(n) in motif_note_map for n in c)]
            mid = (m_idxs[0] + m_idxs[-1]) // 2 if m_idxs else len(clusters) // 2
            lo = max(0, mid - 7)
            clusters = clusters[lo : lo + 14]

        out = []
        for i, c in enumerate(clusters):
            m_notes = [n for n in c if id(n) in motif_note_map]
            rep = m_notes[0] if m_notes else c[0]
            dur_beats = max(0.25, rep.duration_ticks / tpb)
            if i + 1 < len(clusters):
                ioi = (clusters[i + 1][0].start_tick - rep.start_tick) / tpb
                if 0.2 <= ioi <= 4.0:
                    dur_beats = min(4.0, ioi)
            vex_dur, q_beats, is_dotted = quantize_vex_duration(dur_beats)
            key, acc = midi_to_vex_key(rep.pitch)
            letter = motif_note_map.get(id(rep))
            if letter == "B":
                acc = "b"
            elif letter == "H":
                acc = "n"
            out.append(
                {
                    "key": key,
                    "acc": acc,
                    "dur": vex_dur,
                    "dotted": is_dotted,
                    "beats": q_beats,
                    "midi": rep.pitch,
                    "is_motif": letter is not None,
                    "letter": letter,
                    "rel_beat": round((rep.start_tick - t0) / tpb, 3),
                    "dur_beats": round(dur_beats, 3),
                }
            )
        return out

    treble_notes = build_stave([n for n in win_notes if n.pitch >= 60])
    bass_notes = build_stave([n for n in win_notes if n.pitch < 60])

    # Combined playable note list (sorted by rel_beat)
    combined = sorted(treble_notes + bass_notes, key=lambda x: (x["rel_beat"], x["midi"]))

    ts_num, ts_den = 4, 4
    for t, num, den in sorted(song.time_sigs, key=lambda x: x[0]):
        if t <= s_tick:
            ts_num, ts_den = num, den
        else:
            break

    return {
        "clef": "grand",
        "time_sig": f"{ts_num}/{ts_den}",
        "treble": treble_notes,
        "bass": bass_notes,
        "notes": combined,
    }


def main():
    raw = json.loads(RESULTS_JSON.read_text())
    summary = raw["summary"]
    works = raw["works_with_findings"]

    motif_records = []
    double_cross_records = []
    midi_cache = {}

    mid_id = 0
    for w in works:
        rel_path = w["rel_path"]
        bach_motifs = [
            m
            for m in w["motifs"]
            if (m["motif_type"] == "BACH" or m["detection_mode"] == "grand_staff_cross")
            and not m.get("in_repeated_pass", False)
            and m.get("enharmonic_verified", True) is not False
        ]
        if not bach_motifs and not w["double_crosses"]:
            continue

        # Pretty BWV & title
        if rel_path in PRETTY_TITLES:
            bwv, pretty_title = PRETTY_TITLES[rel_path]
        else:
            bwv = w["bwv"] or "—"
            pretty_title = w["title"]

        # Parse MIDI or **kern once per work
        if rel_path not in midi_cache:
            song = parse_kern(BASE_DIR / rel_path) if w.get("source_format") == "kern_score" else parse_midi(BASE_DIR / rel_path)
            voices_dict = dict(extract_voices(song.notes, song.ticks_per_beat))
            midi_cache[rel_path] = (song, voices_dict)
        song, voices_dict = midi_cache[rel_path]

        for m in bach_motifs:
            mid_id += 1
            excerpt = (
                extract_grand_staff_excerpt(song, m)
                if m["detection_mode"] == "grand_staff_cross"
                else extract_excerpt_for_motif(song, voices_dict, m)
            )
            g = m["geometry"]
            p = m["phi"]
            letters_seq = (
                ["B", "A", "C", "H"]
                if m["motif_type"] == "BACH"
                else (["B", "H", "A", "C"] if m["motif_type"] == "BACH_X_cross" else ["H", "C", "A", "B"])
            )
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

            # Compute relative pitch-time coords for the 4 motif notes specifically
            motif_only = [n for n in excerpt["notes"] if n["is_motif"]]
            if len(motif_only) == 4:
                # Re-order motif_only to match letters_seq (important for simultaneous grand-staff shafts!)
                by_let = {n["letter"]: n for n in motif_only}
                ordered = [by_let[l] for l in letters_seq if l in by_let]
                if len(ordered) == 4:
                    b0 = min(n["rel_beat"] for n in ordered)
                    cross_pts = [
                        {
                            "letter": n["letter"],
                            "t": round(n["rel_beat"] - b0, 3),
                            "p": n["midi"],
                            "name": g["note_names"][idx],
                        }
                        for idx, n in enumerate(ordered)
                    ]
                else:
                    cross_pts = [
                        {
                            "letter": letters_seq[idx],
                            "t": round(idx * (g["time_span_beats"] / 3.0), 3),
                            "p": g["pitches"][idx],
                            "name": g["note_names"][idx],
                        }
                        for idx in range(4)
                    ]
            else:
                cross_pts = [
                    {
                        "letter": letters_seq[idx],
                        "t": round(idx * (g["time_span_beats"] / 3.0), 3),
                        "p": g["pitches"][idx],
                        "name": g["note_names"][idx],
                    }
                    for idx in range(4)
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

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": summary,
        "motifs": motif_records,
        "double_crosses": double_cross_records,
    }
    OUT_JSON.write_text(json.dumps(payload, separators=(",", ":")))
    size_kb = OUT_JSON.stat().st_size / 1024.0
    print(f"Exported {len(motif_records)} B-A-C-H motifs and {len(double_cross_records)} double-crosses to {OUT_JSON} ({size_kb:.1f} KB).")


if __name__ == "__main__":
    main()
