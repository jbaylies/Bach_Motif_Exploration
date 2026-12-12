#!/usr/bin/env python3
"""
Unified J.S. Bach Symbolic Analyzer (MIDI, Humdrum **kern and MusicXML) for:
1. The B-A-C-H motif (Bb - A - C - B natural; MIDI pitch classes 10, 9, 0, 11),
   with true enharmonic spelling verification on **kern scores (Bb vs A#).
2. Cruciform ("cross shape") geometric analysis in 2D pitch-time space.
3. Double-cross detection ("larger cross over smaller cross").
4. Automated MIDI repeat-folding: detects unrolled verbatim repeat sections (binary repeats
   with 1st/2nd endings), reconstructs notated (unrepeated) bar counts, flags duplicate motifs
   occurring in repeated passes, and computes Golden Ratio (Phi) proximity in BOTH:
     - Estimated notated bars (repeats folded)
     - Performed bars / ticks / seconds / notes (as played in MIDI)
"""

import bisect
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from midi_parser import MidiSong, NoteEvent, parse_midi
from kern_parser import KernSong, parse_kern
from musicxml_parser import parse_xml
from catalogue import audit, write_csv

PARSERS = {'.mid': ('midi', parse_midi), '.krn': ('kern_score', parse_kern), '.zip': ('musicxml', parse_xml)}

PHI_MAJOR = (math.sqrt(5) - 1.0) / 2.0  # 0.6180339887498949
PHI_MINOR = 1.0 - PHI_MAJOR              # 0.3819660112501051

BACH_PCS = (10, 9, 0, 11)  # Bb, A, C, B
HCAB_PCS = (11, 0, 9, 10)  # B, C, A, Bb (retrograde)

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def midi_to_name(pitch: int) -> str:
    octave = (pitch // 12) - 1
    return f"{NOTE_NAMES[pitch % 12]}{octave}"


def detect_midi_repeats(
    song: MidiSong, bar_cache, piece_start_bar: int, total_bars_int: int
) -> Tuple[List[Dict], Set[int]]:
    """
    Detect unrolled contiguous repeat sections in MIDI files using per-bar pitch/onset
    fingerprints (allowing 1st/2nd ending differences on the final bar of a repeated block).

    Returns:
      - repeat_blocks: list of dicts describing each detected repeated section
      - folded_bars: set of 0-indexed bar offsets (relative to piece_start_bar) belonging
        to the second pass of a repeat, to be excluded from notated bar count.
    """
    if total_bars_int < 8:
        return [], set()

    bars: Dict[int, Set[Tuple[int, int]]] = defaultdict(set)
    for n in song.notes:
        b_cont = song.tick_to_bar(n.start_tick, bar_cache) - piece_start_bar
        b_idx = int(math.floor(b_cont + 1e-6))
        if 0 <= b_idx < total_bars_int:
            grid_pos = int(round((b_cont - b_idx) * 16))
            bars[b_idx].add((grid_pos, n.pitch))

    seq = [frozenset(bars.get(b, ())) for b in range(total_bars_int)]

    def bar_similar(a: frozenset, b: frozenset) -> bool:
        if not a or not b:
            return False
        if a == b:
            return True
        inter = len(a & b)
        union = len(a | b)
        return union > 0 and (inter / union) >= 0.85

    claimed = [False] * total_bars_int
    repeat_blocks: List[Dict] = []
    folded_bars: Set[int] = set()

    # Scan from longest plausible repeat length down to 4 bars
    max_L = min(total_bars_int // 2, 128)
    for L in range(max_L, 3, -1):
        i = 0
        while i <= total_bars_int - 2 * L:
            if not bar_similar(seq[i], seq[i + L]) or any(claimed[i : i + 2 * L]):
                i += 1
                continue
            # Allow 1 ending bar mismatch for L < 16, up to 2 for L >= 16
            allowed_diff = 1 if L < 16 else 2
            matches = 0
            non_empty = 0
            for k in range(L):
                if seq[i + k]:
                    non_empty += 1
                if bar_similar(seq[i + k], seq[i + L + k]):
                    matches += 1
                elif k + 1 - matches > allowed_diff:
                    break
            if non_empty >= max(4, L - 1) and matches >= L - allowed_diff:
                for k in range(2 * L):
                    claimed[i + k] = True
                for k in range(L):
                    folded_bars.add(i + L + k)
                repeat_blocks.append(
                    {
                        "first_pass_bars": [i + 1, i + L],
                        "second_pass_bars": [i + L + 1, i + 2 * L],
                        "length_bars": L,
                        "matched_bars": matches,
                    }
                )
                i += 2 * L
                continue
            i += 1

    repeat_blocks.sort(key=lambda r: r["first_pass_bars"][0])
    return repeat_blocks, folded_bars


def map_bar_to_notated(bar_0idx: float, folded_bars: Set[int]) -> float:
    """Map a continuous 0-indexed performed bar position to its notated (unrepeated) bar position."""
    if not folded_bars:
        return bar_0idx
    b_int = int(math.floor(bar_0idx + 1e-6))
    frac = bar_0idx - b_int
    prior_folded = sum(1 for fb in folded_bars if fb < b_int)
    return max(0.0, (b_int - prior_folded) + frac)


def extract_voices(notes: List[NoteEvent], ticks_per_beat: int) -> List[Tuple[str, List[NoteEvent]]]:
    by_tc: Dict[Tuple[int, int], List[NoteEvent]] = defaultdict(list)
    for n in notes:
        if n.channel == 9:
            continue
        by_tc[(n.track_idx, n.channel)].append(n)

    voices: List[Tuple[str, List[NoteEvent]]] = []
    onset_tol = max(1, ticks_per_beat // 32)
    overlap_tol = max(1, ticks_per_beat // 16)

    for (t_idx, ch), stream in sorted(by_tc.items()):
        stream.sort(key=lambda n: (n.start_tick, n.pitch))
        if not stream:
            continue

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

        active: List[List[NoteEvent]] = []
        for cluster in clusters:
            cluster_sorted = sorted(cluster, key=lambda n: n.pitch)
            used_voices = set()
            for n in cluster_sorted:
                best_v = None
                best_cost = 1e9
                for vi, vnotes in enumerate(active):
                    if vi in used_voices:
                        continue
                    last = vnotes[-1]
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

        skyline = [max(c, key=lambda n: n.pitch) for c in clusters]
        bassline = [min(c, key=lambda n: n.pitch) for c in clusters]
        if len(skyline) >= 4:
            voices.append((f"T{t_idx}C{ch}_sky", skyline))
        if len(bassline) >= 4:
            voices.append((f"T{t_idx}C{ch}_bass", bassline))

    return voices


def extract_downbeat_stream(voice_notes: List[NoteEvent], song: MidiSong, bar_cache) -> List[NoteEvent]:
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
    p1, p2, p3, p4 = [n.pitch for n in notes4]
    t1, t2, t3, t4 = [n.start_tick / ticks_per_beat for n in notes4]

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
    if len(stream) < 4:
        return []

    filtered = []
    for n in stream:
        if collapse_unisons and filtered and filtered[-1].pitch == n.pitch:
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
    # Only consider unique (non-repeated-pass) literal B-A-C-H crosses
    crosses = [
        m
        for m in motifs
        if m["motif_type"] == "BACH"
        and m["geometry"]["is_cross"]
        and not m.get("in_repeated_pass", False)
        and m.get("enharmonic_verified", True) is not False
    ]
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

            key = (large["signature_key"], small["signature_key"])
            if key in seen_pairs:
                continue

            l_start, l_end = large["start_tick"], large["end_tick"]
            s_start, s_end = small["start_tick"], small["end_tick"]

            if l_start <= s_start and s_end <= l_end:
                relation = "strictly_nested"
            elif l_start <= s_end and s_start <= l_end:
                relation = "overlapping"
            else:
                bar_dist = abs(large["notated_center_bar"] - small["notated_center_bar"])
                if bar_dist <= 4.0:
                    relation = "nearby_paired"
                else:
                    continue

            l_pmin, l_pmax = min(large["geometry"]["pitches"]), max(large["geometry"]["pitches"])
            s_pmin, s_pmax = min(small["geometry"]["pitches"]), max(small["geometry"]["pitches"])
            pitch_encloses = (l_pmin <= s_pmin and l_pmax >= s_pmax)
            pitch_overlaps = (l_pmin <= s_pmax and s_pmin <= l_pmax)
            large_above_small = large["geometry"]["cross_center_pitch"] > small["geometry"]["cross_center_pitch"]

            seen_pairs.add(key)

            best_notated_phi = min(
                large["phi"]["notated_bars"]["min_phi_dist"],
                small["phi"]["notated_bars"]["min_phi_dist"],
            )
            best_performed_phi = min(
                large["phi"]["bars"]["min_phi_dist"],
                small["phi"]["bars"]["min_phi_dist"],
            )
            any_on_notated_phi = (
                large["phi"]["notated_bars"]["tier"] == "exact_on_phi"
                or small["phi"]["notated_bars"]["tier"] == "exact_on_phi"
            )

            double_crosses.append(
                {
                    "file": song_info["rel_path"],
                    "source_format": song_info["source_format"],
                    "bwv": song_info["bwv"],
                    "title": song_info["title"],
                    "relation": relation,
                    "large_index": motifs.index(large),
                    "small_index": motifs.index(small),
                    "large_mode": large["detection_mode"],
                    "small_mode": small["detection_mode"],
                    "large_voice": large["voice"],
                    "small_voice": small["voice"],
                    "large_notated_bars": f"{large['notated_start_bar']:.2f}-{large['notated_end_bar']:.2f}",
                    "small_notated_bars": f"{small['notated_start_bar']:.2f}-{small['notated_end_bar']:.2f}",
                    "notated_total_bars": song_info["notated_total_bars"],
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
                    "large_notated_ratio": large["phi"]["notated_bars"]["center_ratio"],
                    "small_notated_ratio": small["phi"]["notated_bars"]["center_ratio"],
                    "large_bar_ratio": large["phi"]["bars"]["center_ratio"],
                    "small_bar_ratio": small["phi"]["bars"]["center_ratio"],
                    "best_notated_phi_dist": round(best_notated_phi, 5),
                    "best_bar_phi_dist": round(best_performed_phi, 5),
                    "on_golden_ratio": any_on_notated_phi,
                }
            )

    rel_rank = {"strictly_nested": 0, "overlapping": 1, "nearby_paired": 2}
    mode_rank = lambda m: 0 if m == "direct_melodic" else 1
    double_crosses.sort(
        key=lambda d: (
            rel_rank[d["relation"]],
            mode_rank(d["large_mode"]) + mode_rank(d["small_mode"]),
            d["best_notated_phi_dist"],
            -d["area_ratio_L_over_S"],
        )
    )
    return double_crosses


def infer_metadata(rel_path: str, song: MidiSong) -> Tuple[str, str]:
    if isinstance(song, KernSong):
        bwv = song.bwv_meta
        title = song.title_meta or Path(rel_path).stem
        if not bwv:
            m = re.search(r"bwv[_\-\s]?(\d{1,4}[a-z]?)", rel_path, re.I)
            if m:
                bwv = f"BWV {m.group(1).lstrip('0') or '0'}"
            elif "art-of-the-fugue" in rel_path:
                bwv = "BWV 1080"
            elif "musical-offering" in rel_path:
                bwv = "BWV 1079"
        return bwv, title

    p = rel_path.replace("\\", "/")
    bwv_match = re.search(r"bwv[_\-\s]?(\d{1,4}[a-z]?)", p, re.I)
    if not bwv_match:
        for tn in song.track_names:
            m = re.search(r"bwv[_\-\s]?(\d{1,4}[a-z]?)", tn, re.I)
            if m:
                bwv_match = m
                break
    if not bwv_match:
        fname = Path(p).stem
        m = re.search(r"(?:^|[^0-9])(10\d{2}|0?[1-9]\d{2})(?:[^0-9]|$)", fname)
        if m:
            num = int(m.group(1))
            bwv = f"BWV {num}" if 1 <= num <= 1128 else ""
        else:
            bwv = ""
    else:
        bwv = f"BWV {bwv_match.group(1).lstrip('0') or '0'}"

    title = Path(p).stem
    for tn in song.track_names:
        clean = tn.strip()
        if clean and len(clean) >= 4 and not clean.lower().startswith(("track", "midi", "channel", "staff", "voice")):
            title = f"{Path(p).stem} ({clean[:50]})"
            break
    return bwv, title


def _segment_cross(p1, p2, p3, p4, tpb):
    """
    Test exact 2D intersection of segment (p1 -> p4) and segment (p2 -> p3)
    where each pi is a NoteEvent. Returns (u, v, t_cross_beats, p_cross, angle_deg) or None.
    """
    t1, t2, t3, t4 = float(p1.start_tick), float(p2.start_tick), float(p3.start_tick), float(p4.start_tick)
    y1, y2, y3, y4 = float(p1.pitch), float(p2.pitch), float(p3.pitch), float(p4.pitch)
    dx1, dy1 = t4 - t1, y4 - y1
    dx2, dy2 = t3 - t2, y3 - y2
    denom = dx1 * dy2 - dy1 * dx2
    if abs(denom) < 1e-9:
        return None
    rx, ry = t2 - t1, y2 - y1
    u_val = (rx * dy2 - ry * dx2) / denom
    v_val = (rx * dy1 - ry * dx1) / denom
    if not (0.18 <= u_val <= 0.82 and 0.18 <= v_val <= 0.82):
        return None

    t_min = min(t1, t2, t3, t4)
    t_max = max(t1, t2, t3, t4)
    p_min = min(y1, y2, y3, y4)
    p_max = max(y1, y2, y3, y4)
    box_t = max(1.0, t_max - t_min)
    box_p = max(1.0, p_max - p_min)

    ux1, uy1 = dx1 / box_t, dy1 / box_p
    ux2, uy2 = dx2 / box_t, dy2 / box_p
    n1 = math.hypot(ux1, uy1)
    n2 = math.hypot(ux2, uy2)
    if n1 < 1e-9 or n2 < 1e-9:
        return None
    cos_a = max(-1.0, min(1.0, abs(ux1 * ux2 + uy1 * uy2) / (n1 * n2)))
    angle_deg = round(math.degrees(math.acos(cos_a)), 2)

    t_cross = (t1 + u_val * dx1) / tpb
    p_cross = y1 + u_val * dy1
    return u_val, v_val, t_cross, p_cross, angle_deg


def detect_grand_staff_crosses(
    song: MidiSong,
    all_notes_sorted: List[NoteEvent],
    bar_cache,
    piece_start_bar: int,
    folded_bars: Set[int],
) -> List[Tuple[Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent], str, Dict]]:
    """
    Generalized Grand-Staff / Cross-Voice Cruciform Detector:
    - Works on both multi-track AND single-track keyboard MIDIs (requiring bass + treble span: p_min < 60 <= p_max)
    - Supports BOTH C-above-A AND A-above-C vertical shafts (|p_C - p_A| >= 12)
    - Supports:
      1. Forward B-A-C-H: (B -> H) x (A <-> C)
      2. Retrograde H-C-A-B: (H -> B) x (C <-> A) (e.g. Goldberg Var. 30 Bar 11)
      3. General 2D X-cross BACH_X_cross: (H <-> A) x (B <-> C) (e.g. WTC II Prelude in Eb, BWV 876 bars 43-44)
    - Also detects a wider outer grand-staff cross (up to 8 beats) strictly enclosing a smaller cross
      (e.g. WTC II Fugue in Eb, BWV 876 bars 43-46)!
    """
    tpb = song.ticks_per_beat
    min_dur = int(0.45 * tpb)
    max_span_ticks = int(4.0 * tpb)
    min_span_ticks = int(0.5 * tpb)

    salient = []
    for n in all_notes_sorted:
        if n.channel == 9 or n.duration_ticks < min_dur:
            continue
        if (n.pitch % 12) not in (9, 10, 11, 0):
            continue
        b_perf = song.tick_to_bar(n.start_tick, bar_cache) - piece_start_bar
        if int(math.floor(b_perf + 1e-6)) in folded_bars:
            continue
        salient.append(n)

    if len(salient) < 4:
        return []

    by_pc = {9: [], 10: [], 11: [], 0: []}
    for n in salient:
        by_pc[n.pitch % 12].append(n)

    if not all(by_pc[pc] for pc in (9, 10, 11, 0)):
        return []

    starts_by_pc = {pc: [n.start_tick for n in lst] for pc, lst in by_pc.items()}
    best_per_bar: Dict[Tuple[str, int], Tuple[float, Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent], str, Dict]] = {}

    def scan_standard(span_limit_ticks: int, target_bars: Optional[Set[int]] = None, tag_suffix: str = ""):
        found_local = []
        for motif_type, left_pc, right_pc in (("BACH", 10, 11), ("HCAB_retrograde", 11, 10)):
            left_list = by_pc[left_pc]
            right_list = by_pc[right_pc]
            c_list = by_pc[0]
            a_list = by_pc[9]
            right_starts = starts_by_pc[right_pc]
            c_starts = starts_by_pc[0]
            a_starts = starts_by_pc[9]

            for n_left in left_list:
                t1 = n_left.start_tick
                r_lo = bisect.bisect_left(right_starts, t1 + min_span_ticks)
                r_hi = bisect.bisect_right(right_starts, t1 + span_limit_ticks)
                if r_lo >= r_hi:
                    continue
                c_lo = bisect.bisect_right(c_starts, t1)
                c_hi = bisect.bisect_left(c_starts, t1 + span_limit_ticks)
                a_lo = bisect.bisect_right(a_starts, t1)
                a_hi = bisect.bisect_left(a_starts, t1 + span_limit_ticks)
                if c_lo >= c_hi or a_lo >= a_hi:
                    continue

                for ri in range(r_lo, r_hi):
                    n_right = right_list[ri]
                    t4 = n_right.start_tick
                    span = t4 - t1

                    for ci in range(c_lo, c_hi):
                        n_c = c_list[ci]
                        tc = n_c.start_tick
                        if tc >= t4:
                            break
                        if not (0.15 * span <= (tc - t1) <= 0.85 * span):
                            continue

                        for ai in range(a_lo, a_hi):
                            n_a = a_list[ai]
                            ta = n_a.start_tick
                            if ta >= t4:
                                break
                            if not (0.15 * span <= (ta - t1) <= 0.85 * span):
                                continue

                            # Allow BOTH C above A AND A above C (|p_C - p_A| >= 12)
                            dp_shaft = abs(n_c.pitch - n_a.pitch)
                            if dp_shaft < 12:
                                continue

                            p_min = min(n_left.pitch, n_c.pitch, n_a.pitch, n_right.pitch)
                            p_max = max(n_left.pitch, n_c.pitch, n_a.pitch, n_right.pitch)
                            if not (p_min < 60 <= p_max):
                                continue

                            dt_shaft = abs(tc - ta)
                            if dt_shaft > 0.25 * span:
                                continue

                            xres = _segment_cross(n_left, n_a, n_c, n_right, tpb)
                            if xres is None:
                                continue
                            u_val, v_val, t_cross, p_cross, angle_deg = xres
                            if angle_deg < 35.0:
                                continue

                            is_vert = dt_shaft <= int(0.05 * tpb)
                            if not (is_vert or angle_deg >= 60.0):
                                continue

                            c_bar_perf = song.tick_to_bar(int(round(t_cross * tpb)), bar_cache) - piece_start_bar
                            notated_b_int = int(math.floor(map_bar_to_notated(c_bar_perf, folded_bars) + 1e-6))
                            if target_bars is not None and notated_b_int not in target_bars:
                                continue

                            notes4 = (n_left, n_a, n_c, n_right) if motif_type == "BACH" else (n_left, n_c, n_a, n_right)
                            geom = {
                                "is_cross": True,
                                "contour_type": "grand_staff_vertical" if is_vert else "grand_staff_cross",
                                "intervals": [notes4[1].pitch - notes4[0].pitch, notes4[2].pitch - notes4[1].pitch, notes4[3].pitch - notes4[2].pitch],
                                "pitches": [n.pitch for n in notes4],
                                "note_names": [midi_to_name(n.pitch) for n in notes4],
                                "cross_u": round(u_val, 4),
                                "cross_v": round(v_val, 4),
                                "cross_center_beat": round(t_cross, 4),
                                "cross_center_pitch": round(p_cross, 2),
                                "cross_angle_deg": angle_deg,
                                "time_span_beats": round(span / tpb, 4),
                                "pitch_span_semitones": dp_shaft,
                                "total_pitch_span": p_max - p_min,
                                "cross_area": round((span / tpb) * dp_shaft, 4),
                            }

                            vertical_pen = (dt_shaft / max(1.0, span)) * 10.0
                            sym_pen = abs(u_val - 0.5) + abs(v_val - 0.5)
                            angle_pen = (90.0 - angle_deg) / 90.0
                            score = vertical_pen + sym_pen + angle_pen + (0.15 * (span / tpb) if not tag_suffix else -0.05 * (span / tpb))

                            bar_key = (motif_type + tag_suffix, notated_b_int)
                            if bar_key not in best_per_bar or score < best_per_bar[bar_key][0]:
                                best_per_bar[bar_key] = (score, notes4, motif_type, geom)
                                found_local.append(notated_b_int)
        return set(found_local)

    # Pass 1: Compact grand-staff crosses (<= 4 beats)
    hit_bars = scan_standard(max_span_ticks)

    # Pass 2: Wider enclosing outer grand-staff cross (up to 8 beats) ONLY around bars that already have a cross
    if hit_bars:
        expanded = set()
        for b in hit_bars:
            expanded.update((b - 1, b, b + 1))
        scan_standard(int(8.0 * tpb), target_bars=expanded, tag_suffix="_outer")

    # Pass 3: General 2D X-crosses where diagonals are (H <-> A) x (B <-> C) (like WTC II Prelude in Eb, BWV 876 bars 43-44!)
    x_max_span = int(4.5 * tpb)
    h_list, a_list, b_list, c_list = by_pc[11], by_pc[9], by_pc[10], by_pc[0]
    a_starts, b_starts, c_starts = starts_by_pc[9], starts_by_pc[10], starts_by_pc[0]

    for n_h in h_list:
        th = n_h.start_tick
        # Look for A within +-x_max_span of H
        a_lo = bisect.bisect_left(a_starts, th - x_max_span)
        a_hi = bisect.bisect_right(a_starts, th + x_max_span)
        if a_lo >= a_hi:
            continue
        for ai in range(a_lo, a_hi):
            n_a = a_list[ai]
            ta = n_a.start_tick
            if ta == th:
                continue
            # Require diagonal H<->A to span >= 18 semitones across treble & bass clef
            if abs(n_h.pitch - n_a.pitch) < 18:
                continue
            if not (min(n_h.pitch, n_a.pitch) < 60 <= max(n_h.pitch, n_a.pitch)):
                continue
            t_lo = min(th, ta)
            t_hi = max(th, ta)
            if t_hi - t_lo < min_span_ticks or t_hi - t_lo > x_max_span:
                continue

            # Look for B and C within [t_lo, t_hi] forming the opposite diagonal
            b_lo = bisect.bisect_left(b_starts, t_lo)
            b_hi = bisect.bisect_right(b_starts, t_hi)
            c_lo = bisect.bisect_left(c_starts, t_lo)
            c_hi = bisect.bisect_right(c_starts, t_hi)
            if b_lo >= b_hi or c_lo >= c_hi:
                continue

            for bi in range(b_lo, b_hi):
                n_b = b_list[bi]
                for ci in range(c_lo, c_hi):
                    n_c = c_list[ci]
                    if abs(n_c.pitch - n_b.pitch) < 18:
                        continue
                    if not (min(n_b.pitch, n_c.pitch) < 60 <= max(n_b.pitch, n_c.pitch)):
                        continue
                    # Diagonals must have opposite pitch slopes (true X shape!)
                    slope_ha = (n_a.pitch - n_h.pitch) * (ta - th)
                    slope_bc = (n_c.pitch - n_b.pitch) * (n_c.start_tick - n_b.start_tick)
                    if slope_ha * slope_bc >= 0:
                        continue

                    xres = _segment_cross(n_h, n_b, n_c, n_a, tpb)
                    if xres is None:
                        continue
                    u_val, v_val, t_cross, p_cross, angle_deg = xres
                    if angle_deg < 45.0:
                        continue

                    # Order notes4 so P1->P4 = (B->C) and P2->P3 = (H->A) or canonical B,A,C,H
                    # For consistent plotting in app.js (crossbar P1->P4, shaft P2->P3), store (n_b, n_h, n_a, n_c)
                    notes4 = (n_b, n_h, n_a, n_c)
                    all_t = [n.start_tick for n in notes4]
                    all_p = [n.pitch for n in notes4]
                    span_beats = (max(all_t) - min(all_t)) / tpb
                    p_span = max(all_p) - min(all_p)

                    geom = {
                        "is_cross": True,
                        "contour_type": "grand_staff_X_cross",
                        "intervals": [notes4[1].pitch - notes4[0].pitch, notes4[2].pitch - notes4[1].pitch, notes4[3].pitch - notes4[2].pitch],
                        "pitches": all_p,
                        "note_names": [midi_to_name(p) for p in all_p],
                        "cross_u": round(v_val, 4),
                        "cross_v": round(u_val, 4),
                        "cross_center_beat": round(t_cross, 4),
                        "cross_center_pitch": round(p_cross, 2),
                        "cross_angle_deg": angle_deg,
                        "time_span_beats": round(span_beats, 4),
                        "pitch_span_semitones": p_span,
                        "total_pitch_span": p_span,
                        "cross_area": round(span_beats * p_span, 4),
                    }

                    sym_pen = abs(u_val - 0.5) + abs(v_val - 0.5)
                    angle_pen = (90.0 - angle_deg) / 90.0
                    score = sym_pen + angle_pen + 0.1 * span_beats

                    c_bar_perf = song.tick_to_bar(int(round(t_cross * tpb)), bar_cache) - piece_start_bar
                    notated_b_int = int(math.floor(map_bar_to_notated(c_bar_perf, folded_bars) + 1e-6))
                    bar_key = ("BACH_X_cross", notated_b_int)
                    if bar_key not in best_per_bar or score < best_per_bar[bar_key][0]:
                        best_per_bar[bar_key] = (score, notes4, "BACH_X_cross", geom)

    # Deduplicate identical note sets between Pass 1 and Pass 2
    results = []
    seen_sets = set()
    for _, (_, notes4, motif_type, geom) in sorted(best_per_bar.items()):
        nkey = (motif_type, tuple((n.start_tick, n.pitch) for n in notes4))
        if nkey not in seen_sets:
            seen_sets.add(nkey)
            results.append((notes4, motif_type, geom))
    return results


def analyze_song(path: Path, base_dir: Path, source_format: str, *,
                 song: Optional[MidiSong] = None, include_events: bool = False) -> Optional[Dict]:
    if song is None:
        song = PARSERS[path.suffix.lower()][1](path)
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

    # Repeat detection for MIDI; **kern scores are already notated (unrepeated)
    if source_format == "midi":
        repeat_blocks, folded_bars = detect_midi_repeats(
            song, bar_cache, piece_start_bar, int(math.ceil(total_bars))
        )
        notated_total_bars = max(0.25, total_bars - len(folded_bars))
    else:
        repeat_blocks, folded_bars = [], set()
        notated_total_bars = float(song.notated_bar_count) if isinstance(song, KernSong) and song.notated_bar_count > 0 else total_bars

    piece_start_sec = song.tick_to_seconds(piece_start_tick, tempo_cache)
    piece_end_sec = song.tick_to_seconds(piece_end_tick, tempo_cache)
    total_seconds = max(0.01, piece_end_sec - piece_start_sec)
    total_notes = len(all_notes_sorted)
    note_start_ticks = [n.start_tick for n in all_notes_sorted]

    def tick_to_note_idx(t: int) -> int:
        return bisect.bisect_left(note_start_ticks, t)

    voices = extract_voices(song.notes, song.ticks_per_beat)
    motifs: List[Dict] = []
    event_ids = {id(n): i for i,n in enumerate(song.notes)}
    seen_motif_keys = set()

    def record_hit(
        notes4: Tuple[NoteEvent, NoteEvent, NoteEvent, NoteEvent],
        voice_label: str,
        motif_type: str,
        detection_mode: str,
        override_geom: Optional[Dict] = None,
    ):
        sig_key = (
            motif_type,
            detection_mode,
            tuple((n.start_tick, n.pitch) for n in notes4),
        )
        if sig_key in seen_motif_keys:
            return
        seen_motif_keys.add(sig_key)

        geom = override_geom if override_geom is not None else analyze_cross_geometry(notes4, song.ticks_per_beat)
        if detection_mode != "direct_melodic" and not geom["is_cross"]:
            return

        # Enharmonic verification for **kern scores
        enharmonic_verified = None
        spelled_notes = None
        if isinstance(song, KernSong):
            spelled = [song.spellings.get((n.track_idx, n.start_tick, n.pitch), "?") for n in notes4]
            spelled_notes = spelled
            if motif_type == "BACH":
                enharmonic_verified = (spelled == ["Bb", "A", "C", "B"])
            elif motif_type == "HCAB_retrograde":
                enharmonic_verified = (spelled == ["B", "C", "A", "Bb"])

        s_tick = min(n.start_tick for n in notes4)
        e_tick = max(n.end_tick for n in notes4)
        c_tick = int(round(geom["cross_center_beat"] * song.ticks_per_beat))

        s_bar = song.tick_to_bar(s_tick, bar_cache) - piece_start_bar
        e_bar = song.tick_to_bar(e_tick, bar_cache) - piece_start_bar
        c_bar = song.tick_to_bar(c_tick, bar_cache) - piece_start_bar

        c_bar_int = int(math.floor(c_bar + 1e-6))
        in_repeated_pass = c_bar_int in folded_bars

        ns_bar = map_bar_to_notated(s_bar, folded_bars)
        nc_bar = map_bar_to_notated(c_bar, folded_bars)
        ne_bar = map_bar_to_notated(e_bar, folded_bars)

        s_sec = song.tick_to_seconds(s_tick, tempo_cache) - piece_start_sec
        e_sec = song.tick_to_seconds(e_tick, tempo_cache) - piece_start_sec
        c_sec = song.tick_to_seconds(c_tick, tempo_cache) - piece_start_sec

        s_nidx = tick_to_note_idx(s_tick)
        e_nidx = tick_to_note_idx(e_tick)
        c_nidx = tick_to_note_idx(c_tick)

        phi_notated = compute_phi_metrics(ns_bar, nc_bar, ne_bar, notated_total_bars)
        phi_bars = compute_phi_metrics(s_bar, c_bar, e_bar, total_bars)
        phi_ticks = compute_phi_metrics(
            s_tick - piece_start_tick, c_tick - piece_start_tick, e_tick - piece_start_tick, total_ticks
        )
        phi_secs = compute_phi_metrics(s_sec, c_sec, e_sec, total_seconds)
        phi_notes = compute_phi_metrics(s_nidx, c_nidx, e_nidx, total_notes)

        voice_crossing = check_contrary_voice_crossing(notes4, all_notes_sorted)

        # Readable voice label for **kern
        readable_voice = voice_label
        if isinstance(song, KernSong) and notes4[0].track_idx < len(song.track_names):
            readable_voice = f"{song.track_names[notes4[0].track_idx]} ({voice_label})"

        motifs.append(
            {
                "event_ids": [event_ids[id(n)] for n in notes4],
                "signature_key": f"{motif_type}:{detection_mode}:{s_tick}:{e_tick}:{geom['pitches']}",
                "motif_type": motif_type,
                "detection_mode": detection_mode,
                "voice": voice_label,
                "voice_display": readable_voice,
                "enharmonic_verified": enharmonic_verified,
                "spelled_notes": spelled_notes,
                "in_repeated_pass": in_repeated_pass,
                "start_tick": s_tick,
                "end_tick": e_tick,
                "start_bar": round(s_bar + 1.0, 2),
                "center_bar": round(c_bar + 1.0, 2),
                "end_bar": round(e_bar + 1.0, 2),
                "notated_start_bar": round(ns_bar + 1.0, 2),
                "notated_center_bar": round(nc_bar + 1.0, 2),
                "notated_end_bar": round(ne_bar + 1.0, 2),
                "start_sec": round(s_sec, 2),
                "end_sec": round(e_sec, 2),
                "geometry": geom,
                "contrapuntal_voice_crossing": voice_crossing,
                "phi": {
                    "notated_bars": phi_notated,
                    "bars": phi_bars,
                    "ticks": phi_ticks,
                    "seconds": phi_secs,
                    "notes": phi_notes,
                },
            }
        )
        # The score exporter needs the exact occurrences, including repeated pitches
        # and simultaneous voices. Keep these objects out of the JSON reports.
        if include_events:
            motifs[-1]["events"] = notes4

    for v_label, v_notes in voices:
        for hit in find_motifs_in_stream(v_notes, BACH_PCS, max_gap_beats=8.0, ticks_per_beat=song.ticks_per_beat):
            record_hit(hit, v_label, "BACH", "direct_melodic")

        for hit in find_motifs_in_stream(v_notes, HCAB_PCS, max_gap_beats=8.0, ticks_per_beat=song.ticks_per_beat):
            record_hit(hit, v_label, "HCAB_retrograde", "direct_melodic")

        long_notes = [n for n in v_notes if n.duration_ticks >= int(0.75 * song.ticks_per_beat)]
        if len(long_notes) >= 4:
            for hit in find_motifs_in_stream(
                long_notes, BACH_PCS, max_gap_beats=12.0, ticks_per_beat=song.ticks_per_beat, collapse_unisons=True
            ):
                if ("BACH", "direct_melodic", tuple((n.start_tick, n.pitch) for n in hit)) not in seen_motif_keys:
                    record_hit(hit, v_label, "BACH", "salient_long_note")

        db_stream = extract_downbeat_stream(v_notes, song, bar_cache)
        if len(db_stream) >= 4:
            for hit in find_motifs_in_stream(
                db_stream, BACH_PCS, max_gap_beats=32.0, ticks_per_beat=song.ticks_per_beat, collapse_unisons=False
            ):
                span_beats = (hit[3].start_tick - hit[0].start_tick) / song.ticks_per_beat
                if span_beats >= 6.0:
                    if ("BACH", "direct_melodic", tuple((n.start_tick, n.pitch) for n in hit)) not in seen_motif_keys:
                        record_hit(hit, v_label, "BACH", "structural_downbeat")

    # 5. Grand-staff / cross-voice cruciform detector (forward B-A-C-H & retrograde H-C-A-B)
    for gs_notes4, gs_mtype, gs_geom in detect_grand_staff_crosses(
        song, all_notes_sorted, bar_cache, piece_start_bar, folded_bars
    ):
        v_lbl = "GrandStaff(" + ",".join(sorted({f"T{n.track_idx}" for n in gs_notes4})) + ")"
        record_hit(gs_notes4, v_lbl, gs_mtype, "grand_staff_cross", override_geom=gs_geom)

    song_info = {
        "rel_path": rel_path,
        "source_format": source_format,
        "bwv": bwv,
        "title": title,
        "total_notes": total_notes,
        "total_bars": round(total_bars, 2),
        "notated_total_bars": round(notated_total_bars, 2),
        "repeats_detected": len(repeat_blocks),
        "repeat_blocks": repeat_blocks,
        "folded_repeat_bar_count": len(folded_bars),
        "total_seconds": round(total_seconds, 2),
        "num_voices_extracted": len(voices),
        "time_signatures": song.time_sigs[:5],
    }

    double_crosses = detect_double_crosses(motifs, song_info)
    song_info["motifs"] = motifs
    song_info["double_crosses"] = double_crosses
    return song_info


def work_statistics(coverage, songs):
    """Join movement timelines after detection. Retain zero-hit BWVs in the denominator."""
    groups = defaultdict(list)
    for song in songs:
        groups[song['bwv']].append(song)
    rows = []
    for entry in coverage:
        parts = groups[entry['bwv']]
        if not parts:
            continue
        complete = entry['status'] == 'complete set'
        length = sum(p['notated_total_bars'] for p in parts)
        offset = direct = crosses = near = 0
        for part in parts:
            for m in part['motifs']:
                if complete:
                    local = m['phi']['notated_bars']
                    values = [offset + local[k+'_ratio']*part['notated_total_bars'] for k in ('start','center','end')]
                    m['phi']['work_bars'] = compute_phi_metrics(*values, length)
                if (m['motif_type'] == 'BACH' and m['detection_mode'] == 'direct_melodic'
                        and not m['in_repeated_pass'] and m['enharmonic_verified'] is not False):
                    direct += 1
                    if m['geometry']['is_cross']:
                        crosses += 1
                        near += int(complete and m['phi']['work_bars']['min_phi_dist'] <= .05)
            offset += part['notated_total_bars']
        rows.append(dict(bwv=entry['bwv'],title=entry['title'],status=entry['status'],files=len(parts),
                         selected_bars=round(length,2),direct=direct,crosses=crosses,
                         work_crosses_within_5pct=near if complete else '',
                         double_crosses=sum(len(p['double_crosses']) for p in parts)))
    full = [r for r in rows if r['status']=='complete set']
    return rows, dict(works=len(full),works_with_cross=sum(r['crosses']>0 for r in full),
                      works_with_near_cross=sum(r['work_crosses_within_5pct']>0 for r in full),
                      crosses=sum(r['crosses'] for r in full),
                      near_crosses=sum(r['work_crosses_within_5pct'] for r in full))


def main():
    base_dir = Path(__file__).resolve().parent.parent
    results_dir = base_dir / "results"
    coverage, chosen, inventory = audit()
    all_songs = []
    for i, row in enumerate(chosen, 1):
        path = base_dir / row['file']
        fmt = PARSERS[path.suffix.lower()][0]
        info = analyze_song(path, base_dir, fmt)
        if info is None:
            raise ValueError(f'Too few notes in {path}')
        meta = coverage[row['bwv']-1]
        section = row['movement']
        title = meta['title'] or meta['bwv']
        if section!='whole':
            title += ' · ' + section
        info.update(bwv=meta['bwv'], title=title, movement=section, sha256=row['sha256'])
        for pair in info['double_crosses']:
            pair.update(bwv=info['bwv'], title=title)
        all_songs.append(info)
        if i % 100 == 0:
            print(f"Analyzed {i}/{len(chosen)} files", flush=True)
    works, work_phi = work_statistics(coverage,all_songs)
    write_csv(results_dir/'work_statistics.csv', works)
    # Aggregate statistics (separating unique notated occurrences from folded repeat duplicates)
    midi_with_repeats = sum(1 for s in all_songs if s["source_format"] == "midi" and s["repeats_detected"] > 0)
    total_folded_bars = sum(s["folded_repeat_bar_count"] for s in all_songs)

    direct_bach_unique = []
    direct_bach_repeat_dups = 0
    score_enharmonic_false_pos = 0
    salient_bach = []
    structural_bach = []
    grand_staff_crosses = []
    hcab_hits = []
    all_double_crosses = []

    songs_with_direct_bach = set()
    songs_with_bach_cross = set()
    songs_with_bach_cross_on_notated_phi = set()
    songs_with_double_cross = set()

    for s in all_songs:
        s_direct = []
        for m in s["motifs"]:
            if m["motif_type"] == "BACH" and m["detection_mode"] == "direct_melodic":
                if m["in_repeated_pass"]:
                    direct_bach_repeat_dups += 1
                    continue
                if m["enharmonic_verified"] is False:
                    score_enharmonic_false_pos += 1
                    continue
                s_direct.append(m)
            elif m["motif_type"] == "BACH" and m["detection_mode"] == "salient_long_note":
                if not m["in_repeated_pass"] and m["enharmonic_verified"] is not False:
                    salient_bach.append((s, m))
            elif m["motif_type"] == "BACH" and m["detection_mode"] == "structural_downbeat":
                if not m["in_repeated_pass"] and m["enharmonic_verified"] is not False:
                    structural_bach.append((s, m))
            elif m["detection_mode"] == "grand_staff_cross":
                if not m["in_repeated_pass"] and m["enharmonic_verified"] is not False:
                    grand_staff_crosses.append((s, m))
            elif m["motif_type"] == "HCAB_retrograde":
                if not m["in_repeated_pass"] and m["enharmonic_verified"] is not False:
                    hcab_hits.append((s, m))

        if s_direct:
            songs_with_direct_bach.add(s["bwv"])
        if any(m["geometry"]["is_cross"] for m in s_direct):
            songs_with_bach_cross.add(s["bwv"])
        if any(
            m["geometry"]["is_cross"] and m["phi"]["notated_bars"]["tier"] == "exact_on_phi"
            for m in s_direct
        ):
            songs_with_bach_cross_on_notated_phi.add(s["bwv"])
        if s["double_crosses"]:
            songs_with_double_cross.add(s["bwv"])

        for m in s_direct:
            direct_bach_unique.append((s, m))
        all_double_crosses.extend(s["double_crosses"])

    cross_direct = [(s, m) for s, m in direct_bach_unique if m["geometry"]["is_cross"]]
    n_cd = len(cross_direct)

    # Notated-score Phi stats
    straddle_notated = sum(
        1 for _, m in cross_direct
        if m["phi"]["notated_bars"]["straddles_phi_major"] or m["phi"]["notated_bars"]["straddles_phi_minor"]
    )
    within_1pct_notated = sum(1 for _, m in cross_direct if m["phi"]["notated_bars"]["min_phi_dist"] <= 0.01)
    within_25pct_notated = sum(1 for _, m in cross_direct if m["phi"]["notated_bars"]["min_phi_dist"] <= 0.025)
    within_5pct_notated = sum(1 for _, m in cross_direct if m["phi"]["notated_bars"]["min_phi_dist"] <= 0.05)

    # Performed-bar Phi stats
    within_5pct_perf = sum(1 for _, m in cross_direct if m["phi"]["bars"]["min_phi_dist"] <= 0.05)

    summary = {
        "work_phi": work_phi,
        "corpus": {
            "catalogue": len(coverage),
            "coverage": Counter(r['status'] for r in coverage),
            "original_represented": sum(r['original_files']>0 for r in coverage),
            "represented": sum(r['files']>0 for r in coverage),
            "inputs": len(inventory),
            "byte_duplicates": sum(bool(r['duplicate_of']) for r in inventory),
            "analyzed_files": len(all_songs),
            "formats": Counter(s['source_format'] for s in all_songs),
            "total_works_analyzed": len(works),
            "midi_files_with_repeats_folded": midi_with_repeats,
            "total_repeated_bars_folded": total_folded_bars,
            "repeat_pass_motif_duplicates_removed": direct_bach_repeat_dups,
            "score_enharmonic_non_BACH_filtered": score_enharmonic_false_pos,
            "parse_errors": 0,
        },
        "counts": {
            "works_with_direct_BACH": len(songs_with_direct_bach),
            "works_with_direct_BACH_cross": len(songs_with_bach_cross),
            "works_with_direct_BACH_cross_exact_on_notated_phi": len(songs_with_bach_cross_on_notated_phi),
            "works_with_double_cross": len(songs_with_double_cross),
            "total_direct_BACH_occurrences": len(direct_bach_unique),
            "total_direct_BACH_crosses": n_cd,
            "total_salient_long_note_BACH_crosses": len(salient_bach),
            "total_structural_downbeat_BACH_crosses": len(structural_bach),
            "total_grand_staff_crosses": len(grand_staff_crosses),
            "total_retrograde_HCAB_occurrences": len(hcab_hits),
            "total_double_cross_pairs": len(all_double_crosses),
        },
        "phi_statistics_direct_BACH_crosses": {
            "n": n_cd,
            "straddles_phi_notated_bars": straddle_notated,
            "within_1pct_notated_bars": within_1pct_notated,
            "within_1pct_expected_uniform": round(0.04 * n_cd, 2),
            "within_2.5pct_notated_bars": within_25pct_notated,
            "within_2.5pct_expected_uniform": round(0.10 * n_cd, 2),
            "within_5pct_notated_bars": within_5pct_notated,
            "within_5pct_expected_uniform": round(0.20 * n_cd, 2),
            "within_5pct_performed_bars": within_5pct_perf,
        },
    }

    json_out = {
        "summary": summary,
        "works_with_findings": [s for s in all_songs if s["motifs"]],
    }
    (results_dir / "bach_phi_analysis.json").write_text(json.dumps(json_out, ensure_ascii=False, indent=2))

    # Write motifs CSV
    csv_path = results_dir / "bach_phi_motifs.csv"
    with csv_path.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow([
            "file", "source_format", "bwv", "title", "motif_type", "detection_mode", "voice",
            "notes", "spelled_notes", "enharmonic_verified", "in_repeated_pass",
            "intervals", "is_cross", "contour_type", "cross_angle_deg",
            "cross_u", "cross_v", "time_span_beats", "pitch_span_semitones", "voice_crossing",
            "notated_start_bar", "notated_center_bar", "notated_end_bar", "notated_total_bars",
            "notated_bar_ratio", "notated_phi_dist", "notated_nearest_phi", "notated_phi_tier",
            "performed_start_bar", "performed_end_bar", "performed_total_bars",
            "performed_bar_ratio", "performed_phi_dist",
            "sec_center_ratio", "sec_phi_dist",
            "note_center_ratio", "note_phi_dist", "section", "work_center_ratio", "work_phi_dist",
        ])
        for s in all_songs:
            for m in s["motifs"]:
                g = m["geometry"]
                pn_b = m["phi"]["notated_bars"]
                pb = m["phi"]["bars"]
                ps = m["phi"]["seconds"]
                pno = m["phi"]["notes"]
                w.writerow([
                    s["rel_path"], s["source_format"], s["bwv"], s["title"], m["motif_type"], m["detection_mode"], m["voice_display"],
                    "-".join(g["note_names"]), "-".join(m["spelled_notes"]) if m["spelled_notes"] else "",
                    m["enharmonic_verified"], m["in_repeated_pass"],
                    str(g["intervals"]), g["is_cross"], g["contour_type"], g["cross_angle_deg"],
                    g["cross_u"], g["cross_v"], g["time_span_beats"], g["pitch_span_semitones"], m["contrapuntal_voice_crossing"],
                    m["notated_start_bar"], m["notated_center_bar"], m["notated_end_bar"], s["notated_total_bars"],
                    pn_b["center_ratio"], pn_b["min_phi_dist"], pn_b["nearest_phi"], pn_b["tier"],
                    m["start_bar"], m["end_bar"], s["total_bars"],
                    pb["center_ratio"], pb["min_phi_dist"],
                    ps["center_ratio"], ps["min_phi_dist"],
                    pno["center_ratio"], pno["min_phi_dist"], s["movement"],
                    m["phi"].get("work_bars", {}).get("center_ratio"), m["phi"].get("work_bars", {}).get("min_phi_dist"),
                ])

    # Write double crosses CSV
    dc_csv = results_dir / "bach_phi_double_crosses.csv"
    if all_double_crosses:
        rel_rank = {"strictly_nested": 0, "overlapping": 1, "nearby_paired": 2}
        mode_rank = lambda m: 0 if m == "direct_melodic" else 1
        all_double_crosses.sort(
            key=lambda d: (
                rel_rank[d["relation"]],
                mode_rank(d["large_mode"]) + mode_rank(d["small_mode"]),
                d["best_notated_phi_dist"],
                -d["area_ratio_L_over_S"],
            )
        )
        with dc_csv.open("w", newline="") as fh:
            w = csv.DictWriter(fh, lineterminator="\n", fieldnames=list(all_double_crosses[0].keys()))
            w.writeheader()
            w.writerows(all_double_crosses)

    # Human-readable summary
    lines = []
    lines.append("=" * 84)
    lines.append("J.S. BACH UNIFIED CORPUS (REPEAT-FOLDED MIDI + HUMDRUM **kern + MusicXML)")
    lines.append("=" * 84)
    lines.append(f"Analyzed {len(works)} numeric BWVs tagged authentic across {len(all_songs)} selected files.")
    lines.append(f"Of {work_phi['works']} complete sets, {work_phi['works_with_cross']} contain direct crosses.")
    lines.append(f"{work_phi['works_with_near_cross']} have a cross within ±5 percentage points of a work-level golden section.")
    lines.append(f"That includes {work_phi['near_crosses']} of {work_phi['crosses']} direct crosses in complete sets.")
    lines.append("The remaining distances use each source file as the timeline.")
    lines.append(f"MIDI files with unrolled repeats folded: {midi_with_repeats} ({total_folded_bars:,} repeated bars folded)")
    lines.append(f"Repeat-pass duplicate motifs removed:    {direct_bach_repeat_dups}")
    lines.append(f"Score enharmonic non-BACH filtered:     {score_enharmonic_false_pos} (e.g. A#-A-C-B)")
    lines.append(f"Works with unique direct B-A-C-H:        {len(songs_with_direct_bach)} ({len(songs_with_bach_cross)} with crosses)")
    lines.append(f"Works with B-A-C-H cross ON notated Phi: {len(songs_with_bach_cross_on_notated_phi)}")
    lines.append(f"Works with Double Cross (Big/Small):     {len(songs_with_double_cross)} ({len(all_double_crosses)} unique pairs)")
    lines.append(f"Total unique direct B-A-C-H crosses:     {n_cd}")
    lines.append(f"Total salient long-note crosses:         {len(salient_bach)}")
    lines.append(f"Total structural downbeat crosses:       {len(structural_bach)}")
    lines.append(f"Total grand-staff / cross-voice crosses: {len(grand_staff_crosses)}")
    lines.append("")
    lines.append("--- GOLDEN RATIO STATISTICAL CHECK (Notated / Repeat-Folded Bars) ---")
    if n_cd > 0:
        lines.append(f"  Straddles 0.618 or 0.382 (notated):    {straddle_notated}/{n_cd} ({100*straddle_notated/n_cd:.1f}%)")
        lines.append(f"  Within +-1.0% of Phi (notated):        {within_1pct_notated}/{n_cd} ({100*within_1pct_notated/n_cd:.1f}%)  [uniform: 4.0% = {0.04*n_cd:.1f}]")
        lines.append(f"  Within +-2.5% of Phi (notated):        {within_25pct_notated}/{n_cd} ({100*within_25pct_notated/n_cd:.1f}%)  [uniform: 10.0% = {0.10*n_cd:.1f}]")
        lines.append(f"  Within +-5.0% of Phi (notated):        {within_5pct_notated}/{n_cd} ({100*within_5pct_notated/n_cd:.1f}%)  [uniform: 20.0% = {0.20*n_cd:.1f}]")
        lines.append(f"  (For comparison, performed bars +-5%:  {within_5pct_perf}/{n_cd} ({100*within_5pct_perf/n_cd:.1f}%))")

    lines.append("")
    lines.append("--- TOP 25 DIRECT B-A-C-H CROSSES NEAREST TO GOLDEN RATIO (NOTATED BARS) ---")
    sorted_phi = sorted(cross_direct, key=lambda x: x[1]["phi"]["notated_bars"]["min_phi_dist"])
    for s, m in sorted_phi[:25]:
        pn = m["phi"]["notated_bars"]
        g = m["geometry"]
        tag = "[SCORE]" if s["source_format"] != "midi" else ("[FOLD]" if s["repeats_detected"] else "[MIDI]")
        strad = " [STRADDLES PHI]" if (pn["straddles_phi_major"] or pn["straddles_phi_minor"]) else ""
        lines.append(
            f"  {tag:7s} dist={pn['min_phi_dist']:.4f} ({pn['nearest_phi']}) | bar {m['notated_center_bar']:5.1f}/{s['notated_total_bars']:5.1f} "
            f"({pn['center_ratio']:.4f}) | {'-'.join(g['note_names']):15s} ({g['cross_angle_deg']}°) "
            f"| {s['bwv']:9s} {s['title'][:45]}{strad}"
        )

    lines.append("")
    lines.append("--- DOUBLE CROSSES (LARGER CROSS OVER SMALLER CROSS, REPEAT-DEDUPLICATED) ---")
    for d in all_double_crosses[:20]:
        lines.append(
            f"  [{d['relation']:15s}] area_x{d['area_ratio_L_over_S']:.1f} time_x{d['time_ratio_L_over_S']:.1f} "
            f"| L:{d['large_notes']} @notated {d['large_notated_bars']}/{d['notated_total_bars']} "
            f"| S:{d['small_notes']} @notated {d['small_notated_bars']}/{d['notated_total_bars']} "
            f"| notated_phi_d={d['best_notated_phi_dist']:.4f} (perf={d['best_bar_phi_dist']:.4f}) "
            f"| {d['bwv']} {d['file']}"
        )

    lines.append("")
    lines.append("--- TOP 25 GRAND-STAFF / CROSS-VOICE CRUCIFORM CROSSES (NEAREST TO NOTATED PHI) ---")
    gs_sorted = sorted(
        grand_staff_crosses,
        key=lambda x: (
            0 if x[1]["geometry"]["contour_type"] == "grand_staff_vertical" else 1,
            x[1]["phi"]["notated_bars"]["min_phi_dist"],
        ),
    )
    for s, m in gs_sorted[:25]:
        pn = m["phi"]["notated_bars"]
        g = m["geometry"]
        tag = "[SCORE]" if s["source_format"] != "midi" else ("[FOLD]" if s["repeats_detected"] else "[MIDI]")
        lines.append(
            f"  {tag:7s} [{m['motif_type']:15s}] dist={pn['min_phi_dist']:.4f} | bar {m['notated_center_bar']:5.1f}/{s['notated_total_bars']:5.1f} "
            f"({pn['center_ratio']:.4f}) | {'-'.join(g['note_names']):15s} ({g['contour_type']}, {g['cross_angle_deg']}°) "
            f"| {s['bwv']:9s} {s['title'][:42]}"
        )

    report = "\n".join(line.rstrip() for line in lines)
    (results_dir / "summary_report.txt").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
