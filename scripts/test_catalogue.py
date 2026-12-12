"""Audit and statistical invariants. Runs against the published CSVs without downloads."""

from collections import defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from analyze_bach_phi import compute_phi_metrics, work_statistics
from catalogue import DATA, RESULTS, archive, original, read_csv
from musicxml_parser import parse_xml


class CatalogueTests(unittest.TestCase):
    def test_crosswalk(self):
        self.assertEqual(
            original(Path("data/midi/jsbach_net/solo_violin/bwv1005/vs3-2fug.mid"))[:2], (1005, "2fug")
        )
        self.assertEqual(
            original(Path("data/midi/bachcentral/organ/catech8.mid"))[:2], (768, "variation 8")
        )
        self.assertIsNone(original(Path("data/midi/bachcentral/fugues/fuguecm.mid"))[0])
        self.assertEqual(archive("BWV_1046a_2"), (1071, "2", "BWV 1046a"))
        self.assertEqual(archive("BWV_Anh_205")[0], 1121)

    def test_inventory(self):
        rows = read_csv(RESULTS / "file_inventory.csv")
        files = {r["file"]: r for r in rows}
        paths = [
            f
            for manifest in ("manifest", "kern_manifest")
            for f in json.loads((DATA / (manifest + ".json")).read_text())["files"]
        ]
        paths += ["data/raw/tobis/" + Path(r["url"]).name for r in read_csv(DATA / "tobis.csv")]
        self.assertEqual(sorted(paths), sorted(files))
        self.assertEqual(len(files), len(rows))
        chosen = defaultdict(list)
        hashes = set()
        for r in rows:
            self.assertTrue(r["decision"] and r["movement"])
            if r["duplicate_of"]:
                self.assertEqual(r["sha256"], files[r["duplicate_of"]]["sha256"])
            if r["decision"] == "selected":
                self.assertNotIn(r["sha256"], hashes)
                hashes.add(r["sha256"])
                chosen["BWV " + r["bwv"]].append(r)
        coverage = {r["bwv"]: r for r in read_csv(RESULTS / "bwv_coverage.csv")}
        variants = {r["bwv"] for r in read_csv(RESULTS / "versions_and_appendix.csv")}
        self.assertEqual(set(coverage) | variants, {r["bwv"] for r in read_csv(DATA / "bwv.csv")})
        for bwv, group in chosen.items():
            self.assertEqual("authentic", coverage[bwv]["authenticity"])
            self.assertEqual(len(group), int(coverage[bwv]["selected_files"]))
            self.assertEqual(len({r["edition"] for r in group}), 1)
            self.assertEqual(len({r["movement"] for r in group}), len(group))
            self.assertEqual(sorted(int(r["order"]) for r in group), list(range(1, len(group) + 1)))
        self.assertEqual(set(chosen), {r["bwv"] for r in read_csv(RESULTS / "work_statistics.csv")})
        for n in (211, 244, 245, 249):
            row = coverage[f"BWV {n}"]
            self.assertEqual(row["original"], "partial" if n in (244, 245) else "missing")
            self.assertEqual(row["status"], "complete set")

    def test_work_placement(self):
        def part(key, bars, hits):
            return dict(bwv=key, notated_total_bars=bars, motifs=hits, double_crosses=[])

        def hit():
            return dict(
                motif_type="BACH",
                detection_mode="direct_melodic",
                geometry={"is_cross": True},
                in_repeated_pass=False,
                enharmonic_verified=None,
                phi={"notated_bars": compute_phi_metrics(1, 2, 3, 10)},
            )

        full, partial = hit(), hit()
        groups = [dict(bwv=k, title=k, status="partial" if k == "C" else "complete set") for k in "ABC"]
        rows, stats = work_statistics(
            groups, [part("A", 10, []), part("A", 10, [full]), part("B", 5, []), part("C", 10, [partial])]
        )
        self.assertEqual(full["phi"]["work_bars"]["center_ratio"], 0.6)
        self.assertNotIn("work_bars", partial["phi"])
        self.assertEqual(rows[1]["direct"], 0)
        self.assertEqual(stats["works"], 2)
        self.assertEqual(stats["near_crosses"], 1)

    def test_musicxml(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "score.zip"
            with ZipFile(path, "w") as z:
                z.writestr(
                    "score.xml",
                    """<score-partwise>
                <part-list><score-part id="P"><part-name>Bass</part-name></score-part></part-list>
                <part id="P"><measure><attributes><divisions>480</divisions>
                <transpose><chromatic>-12</chromatic></transpose></attributes>
                <note><pitch><step>B</step><alter>-1</alter><octave>4</octave></pitch>
                <duration>480</duration><tie type="start"/></note></measure><measure>
                <note><pitch><step>B</step><alter>-1</alter><octave>4</octave></pitch>
                <duration>480</duration><tie type="stop"/></note>
                <backup><duration>480</duration></backup>
                <note><voice>2</voice><pitch><step>C</step><octave>4</octave></pitch>
                <duration>480</duration></note></measure></part></score-partwise>""",
                )
            song = parse_xml(path)
            self.assertEqual(song.spellings[0, 0, 58], "Bb")
            self.assertEqual(song.notes[0].end_tick, 960)
            self.assertEqual(song.notes[1].start_tick, 480)
            self.assertEqual(song.tick_to_bar(720), 1.5)
