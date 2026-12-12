"""Read the pinned partwise MusicXML scores from Tobis Notenarchiv (480 divisions)."""

from bisect import bisect_right
from xml.etree import ElementTree
from zipfile import ZipFile

from kern_parser import KernSong, LETTER_TO_PC
from midi_parser import NoteEvent


class XMLSong(KernSong):
    def _build_bar_segments(self):
        starts = [t for t, _ in self.bar_ticks] + [max(self.score_ticks)]
        return starts

    def tick_to_bar(self, tick, _cache=None):
        starts = _cache or self._build_bar_segments()
        i = min(len(starts) - 2, bisect_right(starts, tick) - 1)
        return i + (tick - starts[i]) / (starts[i + 1] - starts[i])


def parse_xml(path):
    with ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read(path.stem + ".xml"))
    if root.tag != "score-partwise" or {d.text for d in root.iter("divisions")} != {"480"}:
        raise ValueError(path)
    song = XMLSong(str(path), 1, 480)
    voices, ties = {}, {}
    names = {p.get("id"): p.findtext("part-name") for p in root.findall("part-list/score-part")}
    for i, part in enumerate(root.findall("part")):
        tick = transpose = 0
        for j, measure in enumerate(part.findall("measure")):
            start = high = onset = tick
            if not i:
                song.bar_ticks.append((tick, j + 1))
            for e in measure:
                duration = int(e.findtext("duration", "0"))
                if e.tag == "attributes":
                    transpose = int(e.findtext("transpose/chromatic", transpose))
                    if transpose % 12:
                        raise ValueError("Only octave transposition supported")
                    if not i and e.find("time") is not None:
                        song.time_sigs.append(
                            (tick, int(e.findtext("time/beats")), int(e.findtext("time/beat-type")))
                        )
                    if not i and e.find("key") is not None:
                        song.key_sigs.append((tick, int(e.findtext("key/fifths"))))
                elif e.tag in ("backup", "forward"):
                    tick += duration if e.tag == "forward" else -duration
                elif e.tag == "note" and duration:
                    if e.find("chord") is None:
                        onset = tick
                        tick += duration
                    if e.find("pitch") is not None:
                        label = (part.get("id"), e.findtext("staff", "1"), e.findtext("voice", "1"))
                        if label not in voices:
                            voices[label] = len(voices)
                            song.track_names.append(names[label[0]])
                        track = voices[label]
                        letter = e.findtext("pitch/step")
                        alter = int(e.findtext("pitch/alter", "0"))
                        pitch = (
                            12 * (int(e.findtext("pitch/octave")) + 1)
                            + LETTER_TO_PC[letter.lower()]
                            + alter
                            + transpose
                        )
                        key = (track, pitch)
                        types = {t.get("type") for t in e.findall("tie")}
                        if "stop" in types and key in ties:
                            note = ties.pop(key)
                            note.end_tick = onset + duration
                        else:
                            note = NoteEvent(onset, onset + duration, pitch, 80, track, 0)
                            song.notes.append(note)
                        if "start" in types:
                            ties[key] = note
                        event = track, note.start_tick, pitch
                        song.spellings[event] = letter + "#" * alter + "b" * -alter
                        song.score_ends[event] = note.end_tick
                        song.score_ticks[note.start_tick] = note.start_tick
                high = max(tick, high)
            # BWV 182 P11 has a redundant four-beat rest in voice 1 at m.59.
            tick = start + 960 if (path.stem, i, j) == ("BWV_0182", 10, 58) else high
        if not i:
            end = tick
        if tick != end:
            raise ValueError(f"Unaligned part {i} in {path}")
    song.notated_bar_count = len(song.bar_ticks)
    song.score_ticks.update({t: t for t, _ in song.bar_ticks})
    song.score_ticks[end] = end
    return song
