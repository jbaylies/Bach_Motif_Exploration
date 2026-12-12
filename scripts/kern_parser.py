#!/usr/bin/env python3
"""
Zero-dependency Humdrum **kern parser.
Extracts:
- Exact notated barlines (=1, =2, ...) without unrolled repeats
- True polyphonic voices (one track per **kern spine)
- True enharmonic note spellings (e.g. 'Bb' vs 'A#', 'B' vs 'Cb')
- Merged tied notes, durations, time signatures, tempos, BWV & title metadata
Produces a KernSong compatible with MidiSong/NoteEvent for unified analysis.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from midi_parser import MidiSong, NoteEvent

TICKS_PER_BEAT = 480

LETTER_TO_PC = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
PITCH_RE = re.compile(r"([A-Ga-g])\1*([#-]*|n)?")
DUR_RE = re.compile(r"(00|0|[1-9]\d*)(\.*)")
BAR_RE = re.compile(r"^=(\d+)")
METER_RE = re.compile(r"^\*M(\d+)/(\d+)")
TEMPO_RE = re.compile(r"^\*MM(\d+(?:\.\d+)?)")


@dataclass
class KernSong(MidiSong):
    bwv_meta: str = ""
    title_meta: str = ""
    notated_bar_count: int = 0
    # Maps (track_idx, start_tick, pitch) -> spelled pitch string e.g. 'Bb', 'A', 'C', 'B'
    spellings: Dict[Tuple[int, int, int], str] = field(default_factory=dict)
    # Bar start ticks: [(tick, bar_number)]
    bar_ticks: List[Tuple[int, int]] = field(default_factory=list)
    # Map the analysis timeline to score time, accounting for held notes in
    # other spines without changing the event IDs/ticks used by existing reports.
    score_ticks: Dict[int, int] = field(default_factory=dict)
    score_ends: Dict[Tuple[int, int, int], int] = field(default_factory=dict)


def parse_kern_duration(token: str) -> Optional[float]:
    """Return duration in quarter-note beats, or None if grace/no duration."""
    if "q" in token or "Q" in token:
        return None
    m = DUR_RE.search(token)
    if not m:
        return None
    num_str, dots = m.group(1), m.group(2)
    if num_str == "00":
        base = 16.0
    elif num_str == "0":
        base = 8.0
    else:
        val = int(num_str)
        if val <= 0:
            return None
        base = 4.0 / val
    if dots:
        base *= 2.0 - (0.5 ** len(dots))
    return base


def parse_kern_pitch(subtoken: str) -> Optional[Tuple[int, str]]:
    """
    Parse a single **kern note token (not a chord) into (midi_pitch, spelling_class).
    Example: 'b-' -> (70, 'Bb'), 'a' -> (69, 'A'), 'cc' -> (72, 'C'), 'b' -> (71, 'B').
    """
    if "r" in subtoken or "q" in subtoken or "Q" in subtoken:
        return None
    # Strip editorial/slur/beam/tie/duration symbols to isolate pitch letters + accidentals
    # Match contiguous identical pitch letters followed by optional # / - / n
    m = re.search(r"([A-Ga-g])\1*([#-]+|n)?", subtoken)
    if not m:
        return None
    full_letters = m.group(0)
    # Extract just the letter run
    lm = re.match(r"([A-Ga-g]+)", full_letters)
    if not lm:
        return None
    letters = lm.group(1)
    ch = letters[0]
    count = len(letters)
    acc_str = full_letters[len(letters):]

    if ch.islower():
        octave = 4 + (count - 1)  # c = C4 (60), cc = C5 (72)
    else:
        octave = 3 - (count - 1)  # C = C3 (48), CC = C2 (36)

    acc_shift = 0
    if acc_str and acc_str != "n":
        for a in acc_str:
            if a == "#":
                acc_shift += 1
            elif a == "-":
                acc_shift -= 1

    midi_pitch = (octave + 1) * 12 + LETTER_TO_PC[ch.lower()] + acc_shift
    if not (0 <= midi_pitch <= 127):
        return None

    # Spelled pitch class (e.g., 'Bb', 'A', 'C', 'B', 'F#', 'C#', etc.)
    sp_acc = ""
    if acc_shift == -1:
        sp_acc = "b"
    elif acc_shift == -2:
        sp_acc = "bb"
    elif acc_shift == 1:
        sp_acc = "#"
    elif acc_shift == 2:
        sp_acc = "##"
    spelling = ch.upper() + sp_acc
    return midi_pitch, spelling


def parse_kern(path: str | Path) -> KernSong:
    path = Path(path)
    raw_lines = path.read_text(encoding="latin-1", errors="ignore").splitlines()

    song = KernSong(
        path=str(path),
        smf_format=1,
        ticks_per_beat=TICKS_PER_BEAT,
    )

    # Metadata extraction
    otl_en = ""
    otl_de = ""
    otl_any = ""
    bwv_meta = ""
    for line in raw_lines:
        if line.startswith("!!!"):
            if line.startswith("!!!SCT:"):
                bwv_meta = line.split(":", 1)[1].strip()
            elif line.startswith("!!!OTL@EN:"):
                otl_en = line.split(":", 1)[1].strip()
            elif line.startswith("!!!OTL@@DE:"):
                otl_de = line.split(":", 1)[1].strip()
            elif line.startswith("!!!OTL:"):
                otl_any = line.split(":", 1)[1].strip()
        elif line.startswith("**"):
            break

    song.bwv_meta = bwv_meta
    song.title_meta = otl_any or (f"{otl_de} ({otl_en})" if otl_de and otl_en else otl_de or otl_en)

    # Track spines: each active column maps to (is_kern, voice_id)
    spines: List[Tuple[bool, int]] = []
    voice_names: Dict[int, str] = {}
    next_voice_id = 0

    # Active tied notes: (voice_id, pitch) -> NoteEvent
    open_ties: Dict[Tuple[int, int], NoteEvent] = {}

    cur_tick = score_tick = 0
    pending_ends = set()
    seen_bar_nums = set()
    max_bar_num = 0
    header_found = False

    for line in raw_lines:
        if not line or line.startswith("!"):
            continue

        song.score_ticks[cur_tick] = score_tick
        fields = line.split("\t")

        # Exclusive interpretation header (**kern, **text, etc.)
        if not header_found:
            if any(f.startswith("**") for f in fields):
                header_found = True
                for f in fields:
                    is_k = (f.strip() == "**kern")
                    if is_k:
                        spines.append((True, next_voice_id))
                        voice_names[next_voice_id] = f"Voice {next_voice_id + 1}"
                        next_voice_id += 1
                    else:
                        spines.append((False, -1))
            continue

        # Spine manipulators & tandem interpretations
        if fields[0].startswith("*"):
            # Check for spine split/merge/terminate
            has_manip = any(f in ("*^", "*v", "*-", "*+") for f in fields)
            if has_manip:
                new_spines = []
                i = 0
                while i < len(fields) and i < len(spines):
                    f = fields[i]
                    is_k, vid = spines[i]
                    if f == "*-":
                        i += 1
                        continue
                    elif f == "*^":
                        new_spines.append((is_k, vid))
                        if is_k:
                            # Sub-spine shares parent voice_id (or new sub-voice)
                            new_spines.append((True, vid))
                        else:
                            new_spines.append((False, -1))
                        i += 1
                    elif f == "*v":
                        # Merge contiguous *v spines into the first one
                        new_spines.append((is_k, vid))
                        i += 1
                        while i < len(fields) and i < len(spines) and fields[i] == "*v":
                            i += 1
                    else:
                        new_spines.append((is_k, vid))
                        i += 1
                spines = new_spines
                if not spines:
                    break
                continue

            # Tandem interpretations (meter, tempo, voice name)
            for col, f in enumerate(fields):
                if col >= len(spines):
                    break
                is_k, vid = spines[col]
                if not is_k:
                    continue
                if f.startswith('*I"'):
                    voice_names[vid] = f[3:].strip()
                elif f.startswith("*k["):
                    signature = (cur_tick, f.count("#") - f.count("-"))
                    if not song.key_sigs or song.key_sigs[-1] != signature:
                        song.key_sigs.append(signature)
                elif f.startswith("*M"):
                    mm = METER_RE.match(f)
                    if mm:
                        num, den = int(mm.group(1)), int(mm.group(2))
                        if num > 0 and den > 0:
                            song.time_sigs.append((cur_tick, num, den))
                elif f.startswith("*MM"):
                    tm = TEMPO_RE.match(f)
                    if tm:
                        bpm = float(tm.group(1))
                        if bpm > 0:
                            song.tempos.append((cur_tick, int(round(60_000_000 / bpm))))
            continue

        # Barlines (=1, =2, ==)
        if fields[0].startswith("="):
            bm = BAR_RE.match(fields[0])
            if bm:
                bnum = int(bm.group(1))
                seen_bar_nums.add(bnum)
                if bnum > max_bar_num:
                    max_bar_num = bnum
                song.bar_ticks.append((cur_tick, bnum))
            continue

        # Data record: parse notes across all **kern spines and advance cur_tick by min token duration
        min_dur_ticks = None
        for col, tok in enumerate(fields):
            if col >= len(spines):
                break
            is_k, vid = spines[col]
            if not is_k or tok == ".":
                continue

            # Multiple chord notes in a spine are space-separated
            subtokens = tok.split()
            for st in subtokens:
                dur_beats = parse_kern_duration(st)
                if dur_beats is None:
                    continue
                dur_ticks = max(1, int(round(dur_beats * TICKS_PER_BEAT)))
                if min_dur_ticks is None or dur_ticks < min_dur_ticks:
                    min_dur_ticks = dur_ticks

                pending_ends.add(score_tick + dur_ticks)
                parsed = parse_kern_pitch(st)
                if parsed is None:
                    continue
                pitch, spelling = parsed

                tie_start = "[" in st
                tie_cont = "_" in st
                tie_end = "]" in st

                key = (vid, pitch)
                if (tie_cont or tie_end) and key in open_ties:
                    ne = open_ties[key]
                    # Extend existing tied note
                    open_ties[key].end_tick = cur_tick + dur_ticks
                    if tie_end:
                        del open_ties[key]
                else:
                    ne = NoteEvent(
                        start_tick=cur_tick,
                        end_tick=cur_tick + dur_ticks,
                        pitch=pitch,
                        velocity=80,
                        track_idx=vid,
                        channel=0,
                    )
                    song.notes.append(ne)
                    song.spellings[(vid, cur_tick, pitch)] = spelling
                    if tie_start:
                        open_ties[key] = ne
                song.score_ends[(vid, ne.start_tick, pitch)] = score_tick + dur_ticks

        if min_dur_ticks is not None:
            cur_tick += min_dur_ticks
            # A null token can finish sooner than every new note on this row.
            score_tick = min(pending_ends)
            pending_ends.remove(score_tick)

    song.track_names = [voice_names.get(i, f"Voice {i+1}") for i in range(next_voice_id)]
    song.notated_bar_count = max_bar_num if max_bar_num > 0 else len(seen_bar_nums)
    return song


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/kern")
    files = sorted(root.rglob("*.krn"))
    ok = 0
    total_notes = 0
    errs = []
    for f in files:
        try:
            s = parse_kern(f)
            ok += 1
            total_notes += len(s.notes)
        except Exception as e:
            errs.append((str(f), str(e)))
    print(f"Parsed {ok}/{len(files)} **kern score files successfully ({total_notes:,} total notes).")
    if errs:
        print(f"Errors ({len(errs)}):")
        for f, e in errs[:10]:
            print(f"  {f}: {e}")
