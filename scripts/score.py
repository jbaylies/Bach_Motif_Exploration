"""Turn detected events into a metered MEI reduction and matching audio events."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import groupby
from statistics import median
from xml.etree.ElementTree import Element, SubElement, tostring

from kern_parser import KernSong

# Units per quarter: binary subdivisions through 64ths and eighth/sixteenth triplets.
Q = 48
RED = "#b91c1c"
LETTERS = {10: "B", 9: "A", 0: "C", 11: "H"}
VALUES = sorted(
    [(4 * Q // d, str(d), "0") for d in (1, 2, 4, 8, 16, 32, 64)]
    + [(6 * Q // d, str(d), "1") for d in (2, 4, 8, 16, 32)],
    reverse=True,
)


@dataclass
class Bar:
    start: int
    end: int
    count: int
    unit: int
    fifths: int

    @property
    def meter(self):
        return f"{self.count}/{self.unit}"

    @property
    def pulse(self):
        # Three subdivisions per compound beat, including the 12/16 Gigue.
        group = 3 if self.count % 3 == 0 and (self.count > 3 or self.unit >= 8) else 1
        return group * 4 * Q // self.unit


def bars_for(song, events):
    """Use actual score barlines or count from the last MIDI meter change."""
    start = min(n.start_tick for n in events)
    last = max(n.start_tick for n in events)
    kern = isinstance(song, KernSong)
    signatures = sorted(song.time_sigs)
    keys = sorted(song.key_sigs)
    # A few sequencers insert a common delay before every attack.
    delay = 0
    if not kern:
        subdivision = song.ticks_per_beat // 4
        offsets = Counter(n.start_tick % subdivision for n in song.notes)
        offset, count = offsets.most_common(1)[0]
        if count > 0.9 * len(song.notes) and min(n.start_tick for n in song.notes) == offset:
            delay = offset
        start -= delay
        last -= delay
    bars = []
    while start <= last:
        anchor, count, unit = next((s for s in reversed(signatures) if s[0] <= start), (0, 4, 4))
        length = 4 * song.ticks_per_beat * count // unit
        if kern:
            left = max((t for t, _ in song.bar_ticks if t <= start), default=0)
            right = min((t for t, _ in song.bar_ticks if t > start), default=max(song.score_ticks))
            a, b = song.score_ticks[left], song.score_ticks[right]
        else:
            left = a = anchor + (start - anchor) // length * length
            right = b = min([a + length] + [t for t, _, _ in signatures if t > a])
        if right <= start or b <= a:
            raise ValueError(f"Invalid bar at {song.path} tick {start}")
        fifths = next((k for t, k in reversed(keys) if t <= left), 0)
        bars.append(Bar(a + delay, b + delay, count, unit, fifths))
        start = right
    return bars


def spell(song, note, fifths):
    if isinstance(song, KernSong):
        return song.spellings[note.track_idx, note.start_tick, note.pitch]
    # MIDI supplies pitch, not spelling. Prefer the key's accidentals, preserving B-flat.
    names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
    if fifths < 0:
        names[8] = "Ab"
    if fifths <= -4:
        names[1] = "Db"
    if fifths <= -5:
        names[6] = "Gb"
    if fifths > 0:
        names[3] = "D#"
    return names[note.pitch % 12]


def note_attrs(name, pitch, fifths, state, letter, continuation):
    step = name[0]
    octave = pitch // 12 - 1
    if name.startswith("Cb"):
        octave += 1
    if name.startswith("B#"):
        octave -= 1
    attrs = {"pname": step.lower(), "oct": str(octave)}
    default = "n"
    if fifths > 0 and step in "FCGDAEB"[:fifths]:
        default = "s"
    if fifths < 0 and step in "BEADGCF"[:-fifths]:
        default = "f"
    acc = name[1:].replace("#", "s").replace("b", "f") or "n"
    if not continuation:
        if acc != state.get((step, octave), default) or letter in ("B", "H"):
            attrs["accid"] = acc
        state[step, octave] = acc
    if "accid" not in attrs and acc != "n":
        attrs["accid.ges"] = acc
    if letter:
        attrs["color"] = RED
    return attrs


def triplet_beats(onsets, length):
    """Only switch grids when both thirds of a quarter are present."""
    beats = set()
    for beat in range(0, length - Q + 1, Q):
        if all(any(abs(t - beat - offset) < 2 for t in onsets) for offset in (16, 32)):
            beats.add(beat)
    return beats


def split_values(start, end, pulse, triplets):
    """Split at strong beats, leaving aligned long values and dots intact."""
    while start < end:
        beat = start // Q * Q
        triple = beat in triplets
        limit = min(end, beat + Q) if triple else min([end] + [t for t in triplets if t > start])
        boundary = (start // pulse + 1) * pulse
        for written, dur, dots in VALUES:
            value = written * 2 // 3 if triple else written
            if triple and (value % 8 or dots == "1"):
                continue
            if start + value > limit:
                continue
            if start + value > boundary and (start % pulse or value % pulse and value != pulse * 3 // 2):
                continue
            # Avoid hiding the beat subdivision in an offbeat dotted value.
            if not triple and start % pulse and (start % pulse) % (4 * Q // int(dur)):
                continue
            yield start, start + value, dur, dots, beat if triple else None
            start += value
            break
        else:
            raise ValueError(f"Unnotatable duration {start}–{end} (pulse {pulse})")


def staff_attacks(song, notes, bars):
    ppq = song.ticks_per_beat
    first, last = bars[0].start, bars[-1].end

    def pos(t):
        return (t - first) * Q / ppq

    attacks = []
    for n in notes:
        a, b = n.start_tick, n.end_tick
        if isinstance(song, KernSong):
            a = song.score_ticks[a]
            b = song.score_ends[n.track_idx, n.start_tick, n.pitch]
        if first <= a < last:
            attacks.append((pos(a), pos(b), n))
    return attacks


def rhythm_grid(staff_events, bars, ppq):
    """Quantize both staves on the same timeline, even for sparse voices."""
    length = round((bars[-1].end - bars[0].start) * Q / ppq)
    onsets = sorted({a for attacks in staff_events for a, _, _ in attacks})
    triples = triplet_beats(onsets, length)
    if any(bar.unit >= 8 for bar in bars):
        triples.clear()

    # Performances with rubato need a coarser grid than sequenced ornaments.
    # Derive it from the prevailing inter-onset interval, never from release time.
    gaps = [b - a for a, b in zip(onsets, onsets[1:]) if b - a >= 6]
    sequenced = all(abs(a / 3 - round(a / 3)) < 0.01 for a in onsets)
    grid = 3 if sequenced else (24 if gaps and median(gaps) >= 20 else 12)
    return grid, triples, length


def reduce_staff(song, attacks, labels, staff, rhythm):
    """Reduce each attack to a chord. Use one rhythmic stream per staff."""
    grid, triples, length = rhythm
    clusters = defaultdict(dict)
    for a, b, n in attacks:
        step = 8 if int(a // Q) * Q in triples else grid
        t = round(a / step) * step
        if t >= length:
            t = length - step
        chord = clusters[t]
        if n.pitch not in chord or id(n) in labels:
            chord[n.pitch] = (n, b)
    # A part sustaining through the other staff's triplet needs no tuplet.
    triples = {beat for beat in triples if any(beat < t < beat + Q for t in clusters)}
    times = sorted(clusters)
    stream = []
    for t, nxt in zip(times, times[1:] + [length]):
        chord = clusters[t]
        # A reduction keeps the outer line and simultaneous motif pitches.
        pitches = sorted(chord, reverse=staff == 1)
        chosen = [p for p in pitches if id(chord[p][0]) in labels]
        if not chosen:
            chosen = pitches[:1]
        if len(pitches) == 2 and 2 <= abs(pitches[0] - pitches[1]) <= 12:
            chosen = pitches
        ends = [chord[p][1] for p in chosen]
        gap = nxt - t
        sustain = max(ends) - t
        # Restore articulated releases to their nominal value, keeping real rests.
        dur = gap
        if isinstance(song, KernSong):
            dur = min(gap, round(sustain))
        elif sustain < 0.7 * gap and gap >= Q / 2:
            candidates = [v for v, _, _ in VALUES if max(6, grid) <= v <= gap and v % grid == 0]
            if t // Q * Q in triples:
                candidates = [v for v in (8, 16, 24, 32, 48) if v <= gap]
            dur = min(candidates, key=lambda v: abs(v - sustain * 1.1))
        stream.append((t, t + dur, [chord[p][0] for p in sorted(chosen)]))
    return stream, triples


def write_layer(layer, measure, stream, triples, start, end, bar, staff, song, labels):
    cursor = start
    parts = []
    local_triples = {t - start for t in triples if start <= t < end}

    def append(a, b, chord):
        left, right = max(a, start) - start, min(b, end) - start
        for offset, nxt, dur, dots, tuplet in split_values(left, right, bar.pulse, local_triples):
            tie_to = start + nxt if start + nxt < b else None
            parts.append((offset, dur, dots, tuplet, chord, start + offset > a, tie_to))

    for a, b, chord in stream:
        if a >= end or b <= start:
            continue
        append(cursor, a, [])
        append(a, b, chord)
        cursor = min(b, end)
    if cursor == start:
        SubElement(layer, "mRest")
        return
    append(cursor, end, [])
    state = {}

    def beam_group(item):
        offset, dur, _, tuplet, chord, *_ = item
        if not chord or int(dur) < 8:
            return None
        return offset // bar.pulse, tuplet

    wrappers = {}
    for key, run in groupby(parts, beam_group):
        group = list(run)
        beam = None
        for offset, dur, dots, tuplet, chord, continuation, tie_to in group:
            parent = layer
            if tuplet is not None:
                if tuplet not in wrappers:
                    wrappers[tuplet] = SubElement(layer, "tuplet", num="3", numbase="2")
                parent = wrappers[tuplet]
            if key is not None and len(group) > 1:
                if beam is None:
                    beam = SubElement(parent, "beam")
                parent = beam
            duration = {"dur": dur}
            if dots == "1":
                duration["dots"] = dots
            if not chord:
                SubElement(parent, "rest", duration)
                continue
            if len(chord) > 1:
                parent = SubElement(parent, "chord", duration)
                duration = {}
            for n in chord:
                letter = labels.get(id(n))
                attrs = note_attrs(spell(song, n, bar.fifths), n.pitch, bar.fifths, state, letter, continuation)
                note_id = f"n{staff}-{start + offset}-{n.pitch}"
                SubElement(parent, "note", {"xml:id": note_id, **attrs, **duration})
                if letter and not continuation:
                    label = SubElement(measure, "dir", staff=str(staff), startid="#" + note_id,
                                       place="above" if staff == 1 else "below", color=RED)
                    SubElement(label, "rend", fontweight="bold", halign="center", fontstyle="normal").text = letter
                if tie_to is not None:
                    SubElement(measure, "tie", startid="#" + note_id,
                               endid=f"#n{staff}-{tie_to}-{n.pitch}")


def excerpt(song, voices, motif):
    events = motif["events"]
    labels = {id(n): LETTERS[n.pitch % 12] for n in events}
    bars = bars_for(song, events)
    grand = motif["detection_mode"] == "grand_staff_cross"
    if grand:
        tracks = {(n.track_idx, n.channel) for n in events}
        notes = [n for n in song.notes if (n.track_idx, n.channel) in tracks]
        # Follow the register of each participating part around middle C.
        # This avoids hopping between staves when a part crosses middle C.
        parts = defaultdict(list)
        for n in events:
            parts[n.track_idx, n.channel].append(n.pitch)

        def upper(n):
            if id(n) in labels:
                return n.pitch >= 60
            pitches = parts[n.track_idx, n.channel]
            split = max(55, min(65, (max(pitches) + min(pitches)) // 2))
            if min(pitches) >= 60:
                split = 55
            elif max(pitches) < 60:
                split = 65
            return n.pitch >= split

        staves = [("treble", [n for n in notes if upper(n)]),
                  ("bass", [n for n in notes if not upper(n)])]
    else:
        clef = "bass" if sum(n.pitch for n in events) < 240 else "treble"
        line = voices[motif["voice"]]
        # For a split MIDI part, preserve its lead-in before the detected
        # voice enters. Never replace or fill gaps inside the analyzed line.
        if not isinstance(song, KernSong) and "_v" in motif["voice"]:
            entrance = min(n.start_tick for n in line if n.start_tick >= bars[0].start)
            track = events[0].track_idx, events[0].channel
            lead = [n for n in song.notes if (n.track_idx, n.channel) == track
                    and bars[0].start <= n.start_tick < entrance]
            line = lead + line
        staves = [(clef, line)]

    mei = Element("mei", xmlns="http://www.music-encoding.org/ns/mei", meiversion="5.0")
    desc = SubElement(SubElement(mei, "meiHead"), "fileDesc")
    SubElement(SubElement(desc, "titleStmt"), "title").text = "B–A–C–H"
    SubElement(desc, "pubStmt")
    score = SubElement(SubElement(SubElement(SubElement(mei, "music"), "body"), "mdiv"), "score")

    def signature(bar):
        key = str(abs(bar.fifths)) + ("s" if bar.fifths > 0 else "f" if bar.fifths < 0 else "")
        return {"meter.count": str(bar.count), "meter.unit": str(bar.unit), "keysig": key}

    definition = SubElement(score, "scoreDef", signature(bars[0]))
    group = SubElement(definition, "staffGrp", {"symbol": "brace", "bar.thru": "true"} if grand else {})
    section = SubElement(score, "section")
    measures = []
    for i, bar in enumerate(bars):
        if i and signature(bar) != signature(bars[i - 1]):
            SubElement(section, "scoreDef", signature(bar))
        measure = SubElement(section, "measure", n=str(i + 1))
        if (bar.end - bar.start) * bar.unit != 4 * bar.count * song.ticks_per_beat:
            measure.set("metcon", "false")
        measures.append(measure)

    audio = []
    attacks = [staff_attacks(song, notes, bars) for _, notes in staves]
    rhythm = rhythm_grid(attacks, bars, song.ticks_per_beat)
    for staff, (clef, _) in enumerate(staves, 1):
        SubElement(group, "staffDef", {"n": str(staff), "lines": "5",
                   "clef.shape": "G" if clef == "treble" else "F",
                   "clef.line": "2" if clef == "treble" else "4"})
        stream, triples = reduce_staff(song, attacks[staff - 1], labels, staff, rhythm)
        for a, b, chord in stream:
            for n in chord:
                audio.append({"rel_beat": a / Q, "beats": (b - a) / Q, "midi": n.pitch,
                              "is_motif": id(n) in labels, "letter": labels.get(id(n))})
        for bar, measure in zip(bars, measures):
            layer = SubElement(SubElement(measure, "staff", n=str(staff)), "layer", n="1")
            start, end = [round((t - bars[0].start) * Q / song.ticks_per_beat) for t in (bar.start, bar.end)]
            write_layer(layer, measure, stream, triples, start, end, bar, staff, song, labels)

    if sorted(n["letter"] for n in audio if n["is_motif"]) != sorted("BACH"):
        raise ValueError(f"Missing motif notes in {song.path} {motif['signature_key']}")
    return {
        "time_sig": " → ".join(k for k, _ in groupby(bar.meter for bar in bars)),
        "assumed_meter": not any(t <= motif["start_tick"] for t, _, _ in song.time_sigs),
        "clef": "grand" if grand else staves[0][0],
        "notes": sorted(audio, key=lambda n: n["rel_beat"]),
    }, tostring(mei, encoding="unicode")
