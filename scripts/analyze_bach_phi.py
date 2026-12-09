#!/usr/bin/env python3
"""
Comprehensive J.S. Bach MIDI Analyzer for:
1. The B-A-C-H motif (Bb - A - C - B natural; MIDI pitch classes 10, 9, 0, 11),
   plus optional tracking of retrograde H-C-A-B (11, 0, 9, 10).
2. Cruciform ("cross shape") geometric analysis in 2D pitch-time space:
   - Exact segment intersection of crossbar (P1->P4: Bb->B) and shaft (P2->P3: A->C)
   - Cross center, orthogonality angle, symmetry (u, v), span, and area
   - Multi-voice contrary-motion voice-crossing detection
3. Double-cross detection ("larger cross over smaller cross"):
   - Nested, overlapping, or paired B-A-C-H crosses across voices/scales
   - Includes both direct melodic voices (augmentation over diminution) and
     structural downbeat macro-crosses over local micro-crosses
4. Golden Ratio (Phi) proximity analysis:
   - Primary golden section: phi^-1 = 0.6180339887...
   - Complementary golden section: 1 - phi^-1 = 0.3819660113...
   - Evaluated across 4 independent measurements: bars (measures), beats/ticks,
     wall-clock seconds (tempo-aware), and cumulative note-count index.
"""

import csv
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from midi_parser import MidiSong, NoteEvent, parse_midi

PHI_MAJOR = (math.sqrt(5) - 1.0) / 2.0  # 0.6180339887498949
PHI_MINOR = 1.0 - PHI_MAJOR              # 0.3819660112501051

BACH_PCS = (10, 9, 0, 11)  # Bb, A, C, B
HCAB_PCS = (11, 0, 9, 10)  # B, C, A, Bb (retrograde)

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def midi_to_name(pitch: int) -> str:
    octave = (pitch // 12) - 1
    return f"{NOTE_NAMES[pitch % 12]}{octave}"


def extract_voices(notes: List[NoteEvent], ticks_per_beat: int) -> List[Tuple[str, List[NoteEvent]]]:
    """
    Separate MIDI notes into clean monophonic voice streams for melodic motif search.
    Returns list of (voice_label, sorted_notes).
    """
    by_tc: Dict[Tuple[int, int], List[NoteEvent]] = defaultdict(list)
    for n in notes:
        if n.channel == 9:  # skip percussion channel if any
            continue
        by_tc[(n.track_idx, n.channel)].append(n)

    voices: List[Tuple[str, List[NoteEvent]]] = []
    onset_tol = max(1, ticks_per_beat // 32)
    overlap_tol = max(1, ticks_per_beat // 16)

    for (t_idx, ch), stream in sorted(by_tc.items()):
        stream.sort(key=lambda n: (n.start_tick, n.pitch))
        if not stream:
            continue

        # Group into onset clusters
        clusters: List[List[NoteEvent]] = []
        cur_cluster = [stream[0]]
        for n in stream[1:]:
            if n.start_tick - cur_cluster[0].start_tick <= onset_tol:
                cur_cluster.append(n)
            else:
                clusters.append(cur_cluster)
                cur_cluster = [n]
        clusters.append(cur_cluster)

        max_poly = max(len(c) for c in clusters)
        if max_poly == 1:
            voices.append((f"T{t_idx}C{ch}", stream))
            continue

        # Polyphonic track: greedy pitch-proximity voice splitting
        active: List[List[NoteEvent]] = []
        for cluster in clusters:
            cluster_sorted = sorted(cluster, key=lambda n: n.pitch)
            used_voices = set()
            # Match each note in cluster to closest available voice
            for n in cluster_sorted:
                best_v = None
                best_cost = 1e9
                for vi, vnotes in enumerate(active):
                    if vi in used_voices:
                        continue
                    last = vnotes[-1]
                    # Prefer voices whose previous note ended before (or barely overlaps) this note
                    if last.end_tick <= n.start_tick + overlap_tol:
                        cost = abs(n.pitch - last.pitch)
                        if cost < best_cost:
                            best_cost = cost
                            best_v = vi
                if best_v is not None and best_cost <= 24:
                    active[best_v].append(n)
                    used_voices.add(best_v)
                else:
                    active.append([n])
                    used_voices.add(len(active) - 1)

        for vi, vnotes in enumerate(active):
            if len(vnotes) >= 4:
                voices.append((f"T{t_idx}C{ch}_v{vi}", vnotes))

        # Also extract skyline (highest note per onset) & bassline (lowest note per onset)
        # in case keyboard voices cross or merge into chords
        skyline = [max(c, key=lambda n: n.pitch) for c in clusters]
        bassline = [min(c, key=lambda n: n.pitch) for c in clusters]
        if len(skyline) >= 4:
            voices.append((f"T{t_idx}C{ch}_sky", skyline))
        if len(bassline) >= 4:
            voices.append((f"T{t_idx}C{ch}_bass", bassline))

    return voices


def extract_downbeat_stream(
    voice_notes: List[NoteEvent], song: MidiSong, bar_cache
) -> List[NoteEvent]:
    """
    Extract one salient note per measure (the first/downbeat note in each bar)
    to detect long-range structural B-A-C-H crosses spanning multiple measures.
    """
    by_bar: Dict[int, NoteEvent] = {}
    for n in voice_notes:
        b = int(math.floor(song.tick_to_bar(n.start_tick, bar_cache) + 1e-6))
        if b not in by_bar:
            by_bar[b] = n
    return [by_bar[b] for b in sorted(by_bar.keys())]


def analyze_cross_geometry(
    notes4: Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent],
    ticks_per_beat: int,
) -> Dict:
    """
    Analyze 2D pitch-time geometry of a 4-note motif (P1, P2, P3, P4).
    Crossbar segment: P1 -> P4 (B -> H)
    Shaft segment:    P2 -> P3 (A -> C)
    """
    p1, p2, p3, p4 = [n.pitch for n in notes4]
    t1, t2, t3, t4 = [n.start_tick / ticks_per_beat for n in notes4]

    # Segment intersection: P1 + u*(P4-P1) = P2 + v*(P3-P2)
    dx1 = t4 - t1
    dy1 = float(p4 - p1)
    dx2 = t3 - t2
    dy2 = float(p3 - p2)

    denom = dx1 * dy2 - dy1 * dx2
    raw_intersect = False
    u = None
    v = None
    t_cross = (t1 + t4) / 2.0
    p_cross = (p1 + p2 + p3 + p4) / 4.0

    if abs(denom) > 1e-9:
        rx = t2 - t1
        ry = float(p2 - p1)
        u_val = (rx * dy2 - ry * dx2) / denom
        v_val = (rx * dy1 - ry * dx1) / denom
        if 0.0 < u_val < 1.0 and 0.0 < v_val < 1.0:
            raw_intersect = True
            u = round(u_val, 4)
            v = round(v_val, 4)
            t_cross = t1 + u_val * dx1
            p_cross = p1 + u_val * dy1

    # Normalized orthogonality angle (scale time by avg inter-onset step = (t4-t1)/3)
    dt_step = max(1e-6, (t4 - t1) / 3.0)
    vx1, vy1 = dx1 / dt_step, dy1
    vx2, vy2 = dx2 / dt_step, dy2
    norm1 = math.hypot(vx1, vy1)
    norm2 = math.hypot(vx2, vy2)
    if norm1 > 1e-9 and norm2 > 1e-9:
        cos_a = max(-1.0, min(1.0, abs(vx1 * vx2 + vy1 * vy2) / (norm1 * norm2)))
        angle_deg = round(math.degrees(math.acos(cos_a)), 2)
    else:
        angle_deg = 0.0

    # A true cruciform cross requires alternating zigzag contour (down-up-down or up-down-up)
    # so the shaft (P2->P3) genuinely crosses the crossbar (P1->P4) transversely,
    # rather than a nearly parallel descending/ascending leap with a grazing intersection.
    intervals = (p2 - p1, p3 - p2, p4 - p3)
    is_zigzag_bach = (intervals[0] < 0 and intervals[1] > 0 and intervals[2] < 0)
    is_zigzag_inv = (intervals[0] > 0 and intervals[1] < 0 and intervals[2] > 0)
    is_cross = raw_intersect and (is_zigzag_bach or is_zigzag_inv) and angle_deg >= 15.0

    if intervals == (-1, 3, -1):
        contour_type = "canonical_close"
    elif is_cross and is_zigzag_bach:
        contour_type = "cruciform_wide"
    elif is_cross and is_zigzag_inv:
        contour_type = "cruciform_inverted"
    else:
        contour_type = "non_cruciform"

    time_span_beats = round(t4 - t1, 4)
    pitch_span = abs(p3 - p2)
    total_pitch_span = max(p1, p2, p3, p4) - min(p1, p2, p3, p4)
    cross_area = round(time_span_beats * max(1, pitch_span), 4)

    return {
        "is_cross": is_cross,
        "contour_type": contour_type,
        "intervals": list(intervals),
        "pitches": [p1, p2, p3, p4],
        "note_names": [midi_to_name(p) for p in (p1, p2, p3, p4)],
        "cross_u": u,
        "cross_v": v,
        "cross_center_beat": round(t_cross, 4),
        "cross_center_pitch": round(p_cross, 2),
        "cross_angle_deg": angle_deg,
        "time_span_beats": time_span_beats,
        "pitch_span_semitones": pitch_span,
        "total_pitch_span": total_pitch_span,
        "cross_area": cross_area,
    }


def check_contrary_voice_crossing(
    notes4: Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent],
    all_notes: List[NoteEvent],
) -> bool:
    """
    Check if another track/voice moves across the pitch span of this motif
    during [start_tick, end_tick] (contrapuntal chiasmus / voice-crossing).
    """
    t_start = notes4[0].start_tick
    t_end = notes4[3].end_tick
    p_low = min(n.pitch for n in notes4)
    p_high = max(n.pitch for n in notes4)
    motif_track = notes4[0].track_idx

    other_by_track: Dict[int, List[int]] = defaultdict(list)
    for n in all_notes:
        if n.track_idx == motif_track:
            continue
        if n.start_tick <= t_end and n.end_tick >= t_start:
            other_by_track[n.track_idx].append(n.pitch)

    for pitches in other_by_track.values():
        if len(pitches) >= 2 and min(pitches) < p_low and max(pitches) > p_high:
            return True
    return False


def compute_phi_metrics(
    start_val: float, center_val: float, end_val: float, total_val: float
) -> Dict:
    if total_val <= 1e-9:
        return {
            "start_ratio": 0.0,
            "center_ratio": 0.0,
            "end_ratio": 0.0,
            "straddles_phi_major": False,
            "straddles_phi_minor": False,
            "dist_phi_major": 1.0,
            "dist_phi_minor": 1.0,
            "min_phi_dist": 1.0,
            "nearest_phi": "none",
            "tier": "far",
        }
    sr = max(0.0, min(1.0, start_val / total_val))
    cr = max(0.0, min(1.0, center_val / total_val))
    er = max(0.0, min(1.0, end_val / total_val))

    d_maj = abs(cr - PHI_MAJOR)
    d_min = abs(cr - PHI_MINOR)
    strad_maj = sr <= PHI_MAJOR <= er
    strad_min = sr <= PHI_MINOR <= er

    if d_maj <= d_min:
        nearest = "phi_618"
        min_d = d_maj
    else:
        nearest = "phi_382"
        min_d = d_min

    if strad_maj or strad_min or min_d <= 0.01:
        tier = "exact_on_phi"
    elif min_d <= 0.025:
        tier = "very_near_phi"
    elif min_d <= 0.05:
        tier = "near_phi"
    else:
        tier = "far"

    return {
        "start_ratio": round(sr, 5),
        "center_ratio": round(cr, 5),
        "end_ratio": round(er, 5),
        "straddles_phi_major": strad_maj,
        "straddles_phi_minor": strad_min,
        "dist_phi_major": round(d_maj, 5),
        "dist_phi_minor": round(d_min, 5),
        "min_phi_dist": round(min_d, 5),
        "nearest_phi": nearest,
        "tier": tier,
    }


def find_motifs_in_stream(
    stream: List[NoteEvent],
    target_pcs: Tuple[int, int, int, int],
    max_gap_beats: float,
    ticks_per_beat: int,
    collapse_unisons: bool = True,
) -> List[Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent]]:
    """
    Scan a monophonic note stream for consecutive 4-note occurrences of target_pcs.
    Optionally collapses immediate unison repetitions (same pitch).
    """
    if len(stream) < 4:
        return []

    filtered = []
    for n in stream:
        if collapse_unisons and filtered and filtered[-1].pitch == n.pitch:
            # Keep the first onset of repeated pitch
            continue
        filtered.append(n)

    if len(filtered) < 4:
        return []

    max_gap_ticks = max_gap_beats * ticks_per_beat
    hits = []
    for i in range(len(filtered) - 3):
        n0, n1, n2, n3 = filtered[i], filtered[i + 1], filtered[i + 2], filtered[i + 3]
        if (
            n0.pitch % 12 == target_pcs[0]
            and n1.pitch % 12 == target_pcs[1]
            and n2.pitch % 12 == target_pcs[2]
            and n3.pitch % 12 == target_pcs[3]
        ):
            # Ensure notes are strictly ordered in time and not separated by huge rests
            if not (n0.start_tick < n1.start_tick < n2.start_tick < n3.start_tick):
                continue
            gaps = [
                n1.start_tick - n0.end_tick,
                n2.start_tick - n1.end_tick,
                n3.start_tick - n2.end_tick,
            ]
            if max(gaps) > max_gap_ticks:
                continue
            hits.append((n0, n1, n2, n3))
    return hits


def detect_double_crosses(motifs: List[Dict], song_info: Dict) -> List[Dict]:
    """
    Detect pairs of cross-shaped B-A-C-H motifs in the same composition where
    one forms a LARGER cross over/around another forming a SMALLER cross.
    """
    crosses = [m for m in motifs if m["motif_type"] == "BACH" and m["geometry"]["is_cross"]]
    if len(crosses) < 2:
        return []

    double_crosses = []
    seen_pairs = set()

    for i in range(len(crosses)):
        for j in range(len(crosses)):
            if i == j:
                continue
            large = crosses[i]
            small = crosses[j]

            # Size criterion: large must be meaningfully bigger in time OR pitch (and area)
            l_dt = large["geometry"]["time_span_beats"]
            s_dt = small["geometry"]["time_span_beats"]
            l_dp = large["geometry"]["pitch_span_semitones"]
            s_dp = small["geometry"]["pitch_span_semitones"]
            l_area = large["geometry"]["cross_area"]
            s_area = small["geometry"]["cross_area"]

            bigger_time = l_dt >= 1.5 * max(0.01, s_dt)
            bigger_pitch = l_dp >= s_dp + 6
            bigger_area = l_area >= 1.5 * max(0.01, s_area)
            if not (bigger_area and (bigger_time or bigger_pitch)):
                continue

            # Exclude identical start+end note sets
            key = (large["signature_key"], small["signature_key"])
            if key in seen_pairs:
                continue

            l_start, l_end = large["start_tick"], large["end_tick"]
            s_start, s_end = small["start_tick"], small["end_tick"]

            # Classify temporal relationship
            if l_start <= s_start and s_end <= l_end:
                relation = "strictly_nested"
            elif l_start <= s_end and s_start <= l_end:
                relation = "overlapping"
            else:
                # Check if centers are within 4 bars
                bar_dist = abs(large["center_bar"] - small["center_bar"])
                if bar_dist <= 4.0:
                    relation = "nearby_paired"
                else:
                    continue

            # Check pitch enclosure / superposition ("larger cross over smaller cross")
            l_pmin, l_pmax = min(large["geometry"]["pitches"]), max(large["geometry"]["pitches"])
            s_pmin, s_pmax = min(small["geometry"]["pitches"]), max(small["geometry"]["pitches"])
            pitch_encloses = (l_pmin <= s_pmin and l_pmax >= s_pmax)
            pitch_overlaps = (l_pmin <= s_pmax and s_pmin <= l_pmax)
            large_above_small = large["geometry"]["cross_center_pitch"] > small["geometry"]["cross_center_pitch"]

            seen_pairs.add(key)

            # Combined phi proximity (best of large or small)
            best_bar_phi = min(
                large["phi"]["bars"]["min_phi_dist"],
                small["phi"]["bars"]["min_phi_dist"],
            )
            any_on_phi = (
                large["phi"]["bars"]["tier"] == "exact_on_phi"
                or small["phi"]["bars"]["tier"] == "exact_on_phi"
                or large["phi"]["ticks"]["tier"] == "exact_on_phi"
                or small["phi"]["ticks"]["tier"] == "exact_on_phi"
            )

            double_crosses.append(
                {
                    "file": song_info["rel_path"],
                    "bwv": song_info["bwv"],
                    "title": song_info["title"],
                    "relation": relation,
                    "large_mode": large["detection_mode"],
                    "small_mode": small["detection_mode"],
                    "large_voice": large["voice"],
                    "small_voice": small["voice"],
                    "large_bars": f"{large['start_bar']:.2f}-{large['end_bar']:.2f}",
                    "small_bars": f"{small['start_bar']:.2f}-{small['end_bar']:.2f}",
                    "total_bars": song_info["total_bars"],
                    "large_notes": "-".join(large["geometry"]["note_names"]),
                    "small_notes": "-".join(small["geometry"]["note_names"]),
                    "time_ratio_L_over_S": round(l_dt / max(0.01, s_dt), 2),
                    "pitch_ratio_L_over_S": round(l_dp / max(1, s_dp), 2),
                    "area_ratio_L_over_S": round(l_area / max(0.01, s_area), 2),
                    "pitch_encloses": pitch_encloses,
                    "pitch_overlaps": pitch_overlaps,
                    "large_above_small": large_above_small,
                    "large_bar_ratio": large["phi"]["bars"]["center_ratio"],
                    "small_bar_ratio": small["phi"]["bars"]["center_ratio"],
                    "best_bar_phi_dist": round(best_bar_phi, 5),
                    "on_golden_ratio": any_on_phi,
                }
            )

    # Sort best first: strictly_nested > overlapping > nearby_paired, direct_melodic preferred
    rel_rank = {"strictly_nested": 0, "overlapping": 1, "nearby_paired": 2}
    mode_rank = lambda m: 0 if m == "direct_melodic" else 1
    double_crosses.sort(
        key=lambda d: (
            rel_rank[d["relation"]],
            mode_rank(d["large_mode"]) + mode_rank(d["small_mode"]),
            d["best_bar_phi_dist"],
            -d["area_ratio_L_over_S"],
        )
    )
    return double_crosses


def infer_metadata(rel_path: str, song: MidiSong) -> Tuple[str, str]:
    """Infer BWV number and readable title from path and track names."""
    p = rel_path.replace("\\", "/")
    bwv_match = re.search(r"bwv[_\-\s]?(\d{1,4}[a-z]?)", p, re.I)
    if not bwv_match:
        # Check track names
        for tn in song.track_names:
            m = re.search(r"bwv[_\-\s]?(\d{1,4}[a-z]?)", tn, re.I)
            if m:
                bwv_match = m
                break
    if not bwv_match:
        # Check filename patterns like 0846, 1080, 988, etc.
        fname = Path(p).stem
        m = re.search(r"(?:^|[^0-9])(10\d{2}|0?[1-9]\d{2})(?:[^0-9]|$)", fname)
        if m:
            num = int(m.group(1))
            if 1 <= num <= 1128:
                bwv = f"BWV {num}"
            else:
                bwv = ""
        else:
            bwv = ""
    else:
        bwv = f"BWV {bwv_match.group(1).lstrip('0') or '0'}"

    # Build readable title
    parts = Path(p).parts
    # e.g. data/midi/bachcentral/aof/contrap14.mid -> bachcentral / aof / contrap14
    short = "/".join(parts[-3:]) if len(parts) >= 3 else p
    title = Path(p).stem
    for tn in song.track_names:
        clean = tn.strip()
        if clean and len(clean) >= 4 and not clean.lower().startswith(("track", "midi", "channel", "staff", "voice")):
            title = f"{Path(p).stem} ({clean[:50]})"
            break
    return bwv, title


def analyze_song(path: Path, base_dir: Path) -> Optional[Dict]:
    song = parse_midi(path)
    if len(song.notes) < 4:
        return None

    rel_path = str(path.relative_to(base_dir))
    bwv, title = infer_metadata(rel_path, song)

    tempo_cache = song._build_tempo_segments()
    bar_cache = song._build_bar_segments()

    all_notes_sorted = sorted(song.notes, key=lambda n: (n.start_tick, n.pitch))
    piece_start_tick = all_notes_sorted[0].start_tick
    piece_end_tick = max(n.end_tick for n in all_notes_sorted)
    total_ticks = max(1, piece_end_tick - piece_start_tick)

    piece_start_bar = math.floor(song.tick_to_bar(piece_start_tick, bar_cache))
    piece_end_bar = song.tick_to_bar(piece_end_tick, bar_cache)
    total_bars = max(0.25, piece_end_bar - piece_start_bar)

    piece_start_sec = song.tick_to_seconds(piece_start_tick, tempo_cache)
    piece_end_sec = song.tick_to_seconds(piece_end_tick, tempo_cache)
    total_seconds = max(0.01, piece_end_sec - piece_start_sec)

    total_notes = len(all_notes_sorted)

    # Precompute note start ticks for binary search of note-count ordinal index
    note_start_ticks = [n.start_tick for n in all_notes_sorted]

    import bisect

    def tick_to_note_idx(t: int) -> int:
        return bisect.bisect_left(note_start_ticks, t)

    voices = extract_voices(song.notes, song.ticks_per_beat)

    motifs: List[Dict] = []
    seen_motif_keys = set()

    def record_hit(
        notes4: Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent],
        voice_label: str,
        motif_type: str,
        detection_mode: str,
    ):
        sig_key = (
            motif_type,
            detection_mode,
            tuple((n.start_tick, n.pitch) for n in notes4),
        )
        if sig_key in seen_motif_keys:
            return
        seen_motif_keys.add(sig_key)

        geom = analyze_cross_geometry(notes4, song.ticks_per_beat)
        # For structural/salient modes, only keep genuine crosses (avoids noise)
        if detection_mode != "direct_melodic" and not geom["is_cross"]:
            return

        s_tick = notes4[0].start_tick
        e_tick = notes4[3].end_tick
        c_tick = int(round(geom["cross_center_beat"] * song.ticks_per_beat))

        s_bar = song.tick_to_bar(s_tick, bar_cache) - piece_start_bar
        e_bar = song.tick_to_bar(e_tick, bar_cache) - piece_start_bar
        c_bar = song.tick_to_bar(c_tick, bar_cache) - piece_start_bar

        s_sec = song.tick_to_seconds(s_tick, tempo_cache) - piece_start_sec
        e_sec = song.tick_to_seconds(e_tick, tempo_cache) - piece_start_sec
        c_sec = song.tick_to_seconds(c_tick, tempo_cache) - piece_start_sec

        s_nidx = tick_to_note_idx(s_tick)
        e_nidx = tick_to_note_idx(e_tick)
        c_nidx = tick_to_note_idx(c_tick)

        phi_bars = compute_phi_metrics(s_bar, c_bar, e_bar, total_bars)
        phi_ticks = compute_phi_metrics(
            s_tick - piece_start_tick, c_tick - piece_start_tick, e_tick - piece_start_tick, total_ticks
        )
        phi_secs = compute_phi_metrics(s_sec, c_sec, e_sec, total_seconds)
        phi_notes = compute_phi_metrics(s_nidx, c_nidx, e_nidx, total_notes)

        voice_crossing = check_contrary_voice_crossing(notes4, all_notes_sorted)

        motifs.append(
            {
                "signature_key": f"{motif_type}:{detection_mode}:{s_tick}:{e_tick}:{geom['pitches']}",
                "motif_type": motif_type,
                "detection_mode": detection_mode,
                "voice": voice_label,
                "start_tick": s_tick,
                "end_tick": e_tick,
                "start_bar": round(s_bar + 1.0, 2),  # 1-indexed human bar number
                "center_bar": round(c_bar + 1.0, 2),
                "end_bar": round(e_bar + 1.0, 2),
                "start_sec": round(s_sec, 2),
                "end_sec": round(e_sec, 2),
                "geometry": geom,
                "contrapuntal_voice_crossing": voice_crossing,
                "phi": {
                    "bars": phi_bars,
                    "ticks": phi_ticks,
                    "seconds": phi_secs,
                    "notes": phi_notes,
                },
            }
        )

    for v_label, v_notes in voices:
        # 1. Direct melodic B-A-C-H (max gap 8 beats between consecutive motif notes)
        for hit in find_motifs_in_stream(v_notes, BACH_PCS, max_gap_beats=8.0, ticks_per_beat=song.ticks_per_beat):
            record_hit(hit, v_label, "BACH", "direct_melodic")

        # 2. Direct melodic retrograde H-C-A-B
        for hit in find_motifs_in_stream(v_notes, HCAB_PCS, max_gap_beats=8.0, ticks_per_beat=song.ticks_per_beat):
            record_hit(hit, v_label, "HCAB_retrograde", "direct_melodic")

        # 3. Salient / long-note B-A-C-H (notes lasting >= 0.75 beats, ignoring brief ornaments/passing notes)
        long_notes = [n for n in v_notes if n.duration_ticks >= int(0.75 * song.ticks_per_beat)]
        if len(long_notes) >= 4:
            for hit in find_motifs_in_stream(
                long_notes, BACH_PCS, max_gap_beats=12.0, ticks_per_beat=song.ticks_per_beat, collapse_unisons=True
            ):
                # Only record as salient_long_note if not already caught identically as direct_melodic
                if ("BACH", "direct_melodic", tuple((n.start_tick, n.pitch) for n in hit)) not in seen_motif_keys:
                    record_hit(hit, v_label, "BACH", "salient_long_note")

        # 4. Structural downbeat macro-B-A-C-H (one salient note per bar, spanning multiple bars)
        db_stream = extract_downbeat_stream(v_notes, song, bar_cache)
        if len(db_stream) >= 4:
            for hit in find_motifs_in_stream(
                db_stream, BACH_PCS, max_gap_beats=32.0, ticks_per_beat=song.ticks_per_beat, collapse_unisons=False
            ):
                span_beats = (hit[3].start_tick - hit[0].start_tick) / song.ticks_per_beat
                if span_beats >= 6.0:
                    if ("BACH", "direct_melodic", tuple((n.start_tick, n.pitch) for n in hit)) not in seen_motif_keys:
                        record_hit(hit, v_label, "BACH", "structural_downbeat")

    song_info = {
        "rel_path": rel_path,
        "bwv": bwv,
        "title": title,
        "total_notes": total_notes,
        "total_bars": round(total_bars, 2),
        "total_seconds": round(total_seconds, 2),
        "num_voices_extracted": len(voices),
        "time_signatures": song.time_sigs[:5],
    }

    double_crosses = detect_double_crosses(motifs, song_info)
    song_info["motifs"] = motifs
    song_info["double_crosses"] = double_crosses
    return song_info


def main():
    base_dir = Path(__file__).resolve().parent.parent
    midi_dir = base_dir / "data" / "midi"
    results_dir = base_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    all_files = sorted(
        p for p in midi_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".mid", ".midi")
    )

    # Deduplicate byte-identical MIDI files
    unique_files = []
    seen_hashes = {}
    dup_count = 0
    for f in all_files:
        h = hashlib.md5(f.read_bytes()).hexdigest()
        if h in seen_hashes:
            dup_count += 1
        else:
            seen_hashes[h] = str(f.relative_to(base_dir))
            unique_files.append(f)

    print(f"Found {len(all_files)} MIDI files ({len(unique_files)} unique, {dup_count} byte-identical duplicates skipped).")

    all_songs = []
    errors = []
    for idx, f in enumerate(unique_files, 1):
        try:
            res = analyze_song(f, base_dir)
            if res is not None:
                all_songs.append(res)
        except Exception as e:
            errors.append((str(f), str(e)))
        if idx % 200 == 0 or idx == len(unique_files):
            print(f"  Analyzed {idx}/{len(unique_files)} works...")

    # Aggregate statistics
    direct_bach = []
    salient_bach = []
    structural_bach = []
    hcab_hits = []
    all_double_crosses = []

    songs_with_direct_bach = 0
    songs_with_bach_cross = 0
    songs_with_bach_cross_on_phi = 0
    songs_with_double_cross = 0

    for s in all_songs:
        s_direct = [m for m in s["motifs"] if m["motif_type"] == "BACH" and m["detection_mode"] == "direct_melodic"]
        s_salient = [m for m in s["motifs"] if m["motif_type"] == "BACH" and m["detection_mode"] == "salient_long_note"]
        s_struct = [m for m in s["motifs"] if m["motif_type"] == "BACH" and m["detection_mode"] == "structural_downbeat"]
        s_hcab = [m for m in s["motifs"] if m["motif_type"] == "HCAB_retrograde"]

        if s_direct:
            songs_with_direct_bach += 1
        if any(m["geometry"]["is_cross"] for m in s_direct):
            songs_with_bach_cross += 1
        if any(
            m["geometry"]["is_cross"]
            and (
                m["phi"]["bars"]["tier"] == "exact_on_phi"
                or m["phi"]["ticks"]["tier"] == "exact_on_phi"
                or m["phi"]["seconds"]["tier"] == "exact_on_phi"
            )
            for m in s_direct
        ):
            songs_with_bach_cross_on_phi += 1
        if s["double_crosses"]:
            songs_with_double_cross += 1

        for m in s_direct:
            direct_bach.append((s, m))
        for m in s_salient:
            salient_bach.append((s, m))
        for m in s_struct:
            structural_bach.append((s, m))
        for m in s_hcab:
            hcab_hits.append((s, m))
        all_double_crosses.extend(s["double_crosses"])

    # Statistical check: Phi enrichment for direct melodic B-A-C-H crosses
    # Under uniform distribution on [0, 1], fraction within +/-0.025 of 0.6180 or 0.3820 is 2 * 0.05 = 10.0%.
    # Within +/-0.01 of either is 4.0%.
    cross_direct = [(s, m) for s, m in direct_bach if m["geometry"]["is_cross"]]
    n_cd = len(cross_direct)
    within_1pct_bar = sum(1 for _, m in cross_direct if m["phi"]["bars"]["min_phi_dist"] <= 0.01)
    within_25pct_bar = sum(1 for _, m in cross_direct if m["phi"]["bars"]["min_phi_dist"] <= 0.025)
    within_5pct_bar = sum(1 for _, m in cross_direct if m["phi"]["bars"]["min_phi_dist"] <= 0.05)
    straddle_bar = sum(
        1
        for _, m in cross_direct
        if m["phi"]["bars"]["straddles_phi_major"] or m["phi"]["bars"]["straddles_phi_minor"]
    )
    within_1pct_618 = sum(1 for _, m in cross_direct if m["phi"]["bars"]["dist_phi_major"] <= 0.01)
    within_25pct_618 = sum(1 for _, m in cross_direct if m["phi"]["bars"]["dist_phi_major"] <= 0.025)

    # Save full JSON (only include songs that have motifs to keep file compact, plus summary stats)
    summary = {
        "corpus": {
            "total_midi_files_found": len(all_files),
            "unique_works_analyzed": len(all_songs),
            "duplicates_skipped": dup_count,
            "parse_errors": len(errors),
        },
        "counts": {
            "works_with_direct_BACH": songs_with_direct_bach,
            "works_with_direct_BACH_cross": songs_with_bach_cross,
            "works_with_direct_BACH_cross_exact_on_phi": songs_with_bach_cross_on_phi,
            "works_with_double_cross": songs_with_double_cross,
            "total_direct_BACH_occurrences": len(direct_bach),
            "total_direct_BACH_crosses": n_cd,
            "total_salient_long_note_BACH_crosses": len(salient_bach),
            "total_structural_downbeat_BACH_crosses": len(structural_bach),
            "total_retrograde_HCAB_occurrences": len(hcab_hits),
            "total_double_cross_pairs": len(all_double_crosses),
        },
        "phi_statistics_direct_BACH_crosses": {
            "n": n_cd,
            "straddles_phi_618_or_382_bars": straddle_bar,
            "within_1pct_of_phi_bars": within_1pct_bar,
            "within_1pct_expected_uniform": round(0.04 * n_cd, 2),
            "within_2.5pct_of_phi_bars": within_25pct_bar,
            "within_2.5pct_expected_uniform": round(0.10 * n_cd, 2),
            "within_5pct_of_phi_bars": within_5pct_bar,
            "within_5pct_expected_uniform": round(0.20 * n_cd, 2),
            "within_1pct_of_618_only_bars": within_1pct_618,
            "within_2.5pct_of_618_only_bars": within_25pct_618,
        },
    }

    json_out = {
        "summary": summary,
        "works_with_findings": [s for s in all_songs if s["motifs"]],
    }
    (results_dir / "bach_phi_analysis.json").write_text(json.dumps(json_out, indent=2))

    # Write motifs CSV
    csv_path = results_dir / "bach_phi_motifs.csv"
    with csv_path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "file", "bwv", "title", "motif_type", "detection_mode", "voice",
            "notes", "intervals", "is_cross", "contour_type", "cross_angle_deg",
            "cross_u", "cross_v", "time_span_beats", "pitch_span_semitones",
            "voice_crossing", "start_bar", "center_bar", "end_bar", "total_bars",
            "bar_center_ratio", "bar_phi_dist", "bar_nearest_phi", "bar_phi_tier",
            "straddles_phi_618", "straddles_phi_382",
            "tick_center_ratio", "tick_phi_dist",
            "sec_center_ratio", "sec_phi_dist",
            "note_center_ratio", "note_phi_dist",
        ])
        for s in all_songs:
            for m in s["motifs"]:
                g = m["geometry"]
                pb = m["phi"]["bars"]
                pt = m["phi"]["ticks"]
                ps = m["phi"]["seconds"]
                pn = m["phi"]["notes"]
                w.writerow([
                    s["rel_path"], s["bwv"], s["title"], m["motif_type"], m["detection_mode"], m["voice"],
                    "-".join(g["note_names"]), str(g["intervals"]), g["is_cross"], g["contour_type"], g["cross_angle_deg"],
                    g["cross_u"], g["cross_v"], g["time_span_beats"], g["pitch_span_semitones"],
                    m["contrapuntal_voice_crossing"], m["start_bar"], m["center_bar"], m["end_bar"], s["total_bars"],
                    pb["center_ratio"], pb["min_phi_dist"], pb["nearest_phi"], pb["tier"],
                    pb["straddles_phi_major"], pb["straddles_phi_minor"],
                    pt["center_ratio"], pt["min_phi_dist"],
                    ps["center_ratio"], ps["min_phi_dist"],
                    pn["center_ratio"], pn["min_phi_dist"],
                ])

    # Write double crosses CSV
    dc_csv = results_dir / "bach_phi_double_crosses.csv"
    if all_double_crosses:
        # Sort globally
        rel_rank = {"strictly_nested": 0, "overlapping": 1, "nearby_paired": 2}
        mode_rank = lambda m: 0 if m == "direct_melodic" else 1
        all_double_crosses.sort(
            key=lambda d: (
                rel_rank[d["relation"]],
                mode_rank(d["large_mode"]) + mode_rank(d["small_mode"]),
                d["best_bar_phi_dist"],
                -d["area_ratio_L_over_S"],
            )
        )
        with dc_csv.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(all_double_crosses[0].keys()))
            w.writeheader()
            w.writerows(all_double_crosses)

    # Print concise report
    lines = []
    lines.append("=" * 78)
    lines.append("J.S. BACH MIDI CORPUS — B-A-C-H MOTIF, CROSS & GOLDEN RATIO ANALYSIS")
    lines.append("=" * 78)
    lines.append(f"Unique works analyzed:                {len(all_songs)} (from {len(all_files)} MIDI files)")
    lines.append(f"Works with direct melodic B-A-C-H:    {songs_with_direct_bach}")
    lines.append(f"Works with cruciform B-A-C-H cross:   {songs_with_bach_cross}")
    lines.append(f"Works with B-A-C-H cross ON Phi:      {songs_with_bach_cross_on_phi}")
    lines.append(f"Works with Double Cross (Big/Small):  {songs_with_double_cross}")
    lines.append(f"Total direct B-A-C-H occurrences:     {len(direct_bach)} ({n_cd} crosses)")
    lines.append(f"Total salient long-note crosses:      {len(salient_bach)}")
    lines.append(f"Total structural downbeat crosses:    {len(structural_bach)}")
    lines.append(f"Total retrograde H-C-A-B occurrences: {len(hcab_hits)}")
    lines.append(f"Total double-cross pairs found:       {len(all_double_crosses)}")
    lines.append("")
    lines.append("--- GOLDEN RATIO STATISTICAL CHECK (Direct Melodic B-A-C-H Crosses) ---")
    if n_cd > 0:
        lines.append(
            f"  Straddles 0.618 or 0.382 (bars):  {straddle_bar}/{n_cd} ({100*straddle_bar/n_cd:.1f}%)"
        )
        lines.append(
            f"  Within +-1.0% of Phi (bars):      {within_1pct_bar}/{n_cd} ({100*within_1pct_bar/n_cd:.1f}%)  [uniform expected: 4.0% = {0.04*n_cd:.1f}]"
        )
        lines.append(
            f"  Within +-2.5% of Phi (bars):      {within_25pct_bar}/{n_cd} ({100*within_25pct_bar/n_cd:.1f}%)  [uniform expected: 10.0% = {0.10*n_cd:.1f}]"
        )
        lines.append(
            f"  Within +-5.0% of Phi (bars):      {within_5pct_bar}/{n_cd} ({100*within_5pct_bar/n_cd:.1f}%)  [uniform expected: 20.0% = {0.20*n_cd:.1f}]"
        )

    # Top works by count of direct B-A-C-H crosses
    lines.append("")
    lines.append("--- TOP 20 WORKS BY DIRECT B-A-C-H CROSS COUNT ---")
    by_work = Counter()
    work_meta = {}
    for s, m in cross_direct:
        by_work[s["rel_path"]] += 1
        work_meta[s["rel_path"]] = s
    for rp, cnt in by_work.most_common(20):
        s = work_meta[rp]
        lines.append(f"  [{cnt:2d}x] {s['bwv']:10s} | {s['rel_path']} ({s['total_bars']} bars)")

    # Top 25 closest B-A-C-H crosses to Golden Ratio (bars)
    lines.append("")
    lines.append("--- TOP 25 DIRECT B-A-C-H CROSSES NEAREST TO GOLDEN RATIO (BARS) ---")
    sorted_phi = sorted(cross_direct, key=lambda x: x[1]["phi"]["bars"]["min_phi_dist"])
    for s, m in sorted_phi[:25]:
        pb = m["phi"]["bars"]
        g = m["geometry"]
        strad = " [STRADDLES PHI]" if (pb["straddles_phi_major"] or pb["straddles_phi_minor"]) else ""
        lines.append(
            f"  dist={pb['min_phi_dist']:.4f} ({pb['nearest_phi']}) | bar {m['center_bar']:.1f}/{s['total_bars']:.1f} "
            f"({pb['center_ratio']:.4f}) | {'-'.join(g['note_names']):18s} ({g['contour_type']}, {g['cross_angle_deg']}°) "
            f"| {s['bwv']} {s['rel_path']}{strad}"
        )

    # Top 25 Double Crosses (Larger Cross over Smaller Cross)
    lines.append("")
    lines.append("--- TOP 25 DOUBLE CROSSES (LARGER CROSS OVER SMALLER CROSS) ---")
    for d in all_double_crosses[:25]:
        phi_tag = " [ON PHI!]" if d["on_golden_ratio"] else f" (phi_dist={d['best_bar_phi_dist']:.4f})"
        lines.append(
            f"  [{d['relation']:15s}] ({d['large_mode']} over {d['small_mode']}) "
            f"area_x{d['area_ratio_L_over_S']:.1f} time_x{d['time_ratio_L_over_S']:.1f} "
            f"| L:{d['large_notes']} @bars {d['large_bars']} ({d['large_voice']}) "
            f"| S:{d['small_notes']} @bars {d['small_bars']} ({d['small_voice']}) "
            f"| {d['bwv']} {d['file']}{phi_tag}"
        )

    report = "\n".join(lines)
    (results_dir / "summary_report.txt").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
