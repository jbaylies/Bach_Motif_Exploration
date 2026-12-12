"""Regression tests for the meter, event identity, and beaming of reductions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree.ElementTree import fromstring

from kern_parser import parse_kern
from midi_parser import MidiSong, NoteEvent
from score import excerpt


def note(start, pitch, duration=120):
    return NoteEvent(start, start + duration, pitch, 80, 0, 0)


def render(song, events, grand=False):
    motif = {"voice": "test", "events": events, "start_tick": min(n.start_tick for n in events),
             "detection_mode": "grand_staff_cross" if grand else "direct_melodic"}
    audio, mei = excerpt(song, {"test": song.notes}, motif)
    return audio, fromstring(mei)


class ScoreTests(unittest.TestCase):
    def test_compound_beams_and_duplicate_pitch(self):
        notes = [note(i * 120, p) for i, p in enumerate([70, 70, 69, 72, 71, 72])]
        song = MidiSong("gigue", 1, 480, notes=notes, time_sigs=[(0, 12, 16)])
        audio, score = render(song, notes[1:5])
        self.assertEqual(audio["time_sig"], "12/16")
        self.assertEqual([len(b) for b in score.findall(".//{*}beam")], [3, 3])
        self.assertFalse(audio["notes"][0]["is_motif"])
        self.assertEqual(audio["notes"][1]["letter"], "B")

    def test_tie_over_meter_change(self):
        notes = [note(0, 70, 720), note(720, 69, 480), note(1200, 72, 480), note(1680, 71)]
        song = MidiSong("chorale", 1, 480, notes=notes, time_sigs=[(0, 3, 4), (1440, 4, 4)])
        audio, score = render(song, notes)
        self.assertEqual(audio["time_sig"], "3/4 → 4/4")
        self.assertEqual(len(score.findall(".//{*}measure")), 2)
        self.assertEqual(len(score.findall(".//{*}dir")), 4)
        self.assertTrue(any(t.get("endid") == "#n1-144-72" for t in score.findall(".//{*}tie")))
        self.assertIsNotNone(score.find(".//{*}rest"))

    def test_grand_staff_simultaneous_attacks_and_triplets(self):
        notes = [note(0, 70, 160), note(160, 45, 160), note(160, 72, 160), note(320, 71, 160)]
        audio, score = render(MidiSong("cross", 1, 480, notes=notes), notes, grand=True)
        self.assertTrue(audio["assumed_meter"])
        self.assertEqual(len(score.findall(".//{*}staff")), 2)
        self.assertIsNotNone(score.find(".//{*}tuplet"))
        self.assertEqual(audio["notes"][1]["rel_beat"], audio["notes"][2]["rel_beat"])

    def test_sustained_spine_sets_next_attack(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "held.krn"
            path.write_text("**kern\t**kern\n*M4/4\t*M4/4\n=1\t=1\n2C\t4b-\n.\t2a\n4D\t.\n4E\t4b\n=2\t=2\n*-\t*-\n")
            song = parse_kern(path)
            self.assertEqual(song.score_ticks[song.bar_ticks[-1][0]], 4 * song.ticks_per_beat)
