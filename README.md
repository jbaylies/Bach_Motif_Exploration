# Bach Motif Exploration

[Open the interactive explorer](https://jbaylies.github.io/Bach_Motif_Exploration/) to search the catalogue, inspect engraved music, hear the notes and compare the placement of **B♭–A–C–B♮** within a file and across an entire work. In German notation the four pitches spell B–A–C–H.

## How much Bach is here?

The December 12, 2026 audit maps the original 876 MIDI and 417 Humdrum files to **550 numeric BWVs**. Adding 2,789 MIDI files and four MusicXML scores brought that to **1,134 of 1,179** numbered entries. This includes extracts, disputed attributions and works by other composers. The old figure of 1,121 counted files after removing byte-identical MIDI copies. The [earlier analysis](https://github.com/jbaylies/Bach_Motif_Exploration/tree/05e9739/results) remains available.

| Coverage of numbered entries | Original | Expanded |
|---|---:|---:|
| Apparently complete source set | 428 | 1,110 |
| Partial, fragmentary or reconstructed | 121 | 24 |
| Unverified extent | 1 | 0 |
| Missing from the collection | 593 | 10 |
| Lost music without a score here | 30 | 29 |
| Theory or teaching material | 6 | 6 |

The **Coffee Cantata** (211) and **Easter Oratorio** (249) are now included. For the **St Matthew Passion** (244) and **St John Passion** (245), the original collection had 11 chorale files each. The chosen sequences now run through Nos. 68 and 40 respectively. Several files group adjacent movements.

**Missing** means no usable encoding was identified in the sources checked. Four missing numbers are tagged authentic in the reference index, BWV **1083, 1127, 1178 and 1179**. The other six are BWV 221, 223, 1149, 1164, 1166 and 1167. This does not establish whether all their music survives. Lost scores are counted separately, including the [St Mark Passion](https://imslp.org/wiki/Markus_Passion_%28reconstruction_1744%29_%28Bach%2C_Johann_Sebastian%29), [BWV 1142](https://www.bach-cantatas.com/Texts/BWV1142-Ger5.htm) and [BWV 1143, formerly 244a](https://en.wikipedia.org/wiki/Klagt,_Kinder,_klagt_es_aller_Welt,_BWV_244a). The newly represented sketch associated with BWV 1137 moves from lost to partial.

### Audit files

- [Coverage by number](results/bwv_coverage.csv) includes both snapshots, attribution, editions, distinct file counts and selected sections in order.
- [File inventory](results/file_inventory.csv) lists all 4,086 inputs, SHA-256 hashes, source links, BWV assignments, movement labels, exact duplicates and selection decisions. The Bach Central file `fugues/fuguecm.mid` remains unidentified. Two appendix entries lack a numeric assignment.
- [Versions and appendix](results/versions_and_appendix.csv) covers the other 516 catalogue records. 105 have explicit source labels. The other 411 are unconfirmed. Alternative numbering can refer to the same music.
- [Statistics by work](results/work_statistics.csv) includes every analyzed BWV, including those with no detections. [Summary](results/summary_report.txt) · [Motifs](results/bach_phi_motifs.csv) · [Double crosses](results/bach_phi_double_crosses.csv) · [Detailed JSON](results/bach_phi_analysis.json)

### How the audit works

[Selection rules](scripts/catalogue.py) run before detection. The numeric BWV is the counting unit. File names, source sequence numbers and Humdrum SCT/ONB references identify sections. A shared chorale uses its first cited number and retains the full reference. A label of `whole` indicates a whole-file source without a narrower section label. A complete set means an apparently whole score or a sequence from one edition, subject to known exceptions. These are estimates from source organization and metadata. They have not been checked measure by measure against a critical edition. For example, BWV 75 ends at No. 13 in this source and BWV 1080 includes an unfinished fugue. Both are counted as partial.

The inventory flags 176 byte duplicates. Selection also removes differing encodings and overlapping extracts of the same BWV. It favors Humdrum for individual chorales and the Art of Fugue, ordered MIDI sets for selected suites, solo works and keyboard pairs, and the main reading in Tobis Notenarchiv elsewhere. Alternate endings and variants are kept in the inventory. Different BWVs can reuse music. The analysis does not attempt to collapse all such borrowings. The attribution filter follows the pinned index, whose classifications can differ from other scholarship.

## Results

The analysis covers **1,000 numbered entries tagged authentic** in 2,451 files (2,243 MIDI, 205 Humdrum and 3 MusicXML). It includes 17 partial entries in the file-level analysis. Of 162 direct melodic B–A–C–H occurrences, **147 form crosses in 94 BWVs**. A cross is an intersection in pitch and time between the segments B♭–B♮ and A–C. The explorer also shows longer-note, downbeat and cross-voice candidates. Those modes can overlap, so their counts should not be added to the direct total.

| Timeline | Direct crosses near a golden section | Share |
|---|---:|---:|
| Whole BWV, complete sets only | 26 / 131 | 19.8% |
| Individual files, repeats folded | 36 / 147 | 24.5% |
| Individual files, as played | 32 / 147 | 21.8% |

Of **983 complete sets**, 92 had at least one direct cross and 21 had one within five percentage points of 38.2% or 61.8% of the whole work. The two windows cover 20% of a uniform timeline. These are descriptive counts. Multiple hits in one work are correlated, and the findings alone cannot establish compositional intent.

The detector runs within each file. Whole-work positions concatenate the selected files in source order using their estimated repeat-folded bar lengths. This preserves files with zero hits in the timeline and avoids inventing motifs across file boundaries. Source files can contain multiple movements. MIDI repeat folding compares adjacent bar blocks and can miss repeats or fold deliberate repetitions. Timing and voice separation are approximate. Score spellings can distinguish B♭ from A♯, while MIDI alone cannot. Double-cross pairs are local to a file.

## Sources and reuse

- Original MIDI from [Bach Central](http://www.bachcentral.com/) and [Dave's J.S. Bach Page](http://www.jsbach.net/midi/). Humdrum sources include [370 chorales](https://github.com/craigsapp/bach-370-chorales), [The Art of Fugue](https://github.com/craigsapp/art-of-the-fugue), [The Musical Offering](https://github.com/craigsapp/bach-musical-offering) and [Brandenburg Concertos](https://github.com/musedata/humdrum-bach-brandenburg).
- Tobias Schölkopf, [Tobis Notenarchiv](https://tobis-notenarchiv.de/wp/en/bach-archive/), [CC BY-NC](https://tobis-notenarchiv.de/wp/en/terms-of-use/). The [download manifest](data/tobis.csv) links each encoding and source page. The excerpts adapt these files through quantization, reduction, highlighting, engraving and synthesized playback. Reuse of these adaptations must be noncommercial and attributed.
- See [individual source links, licences and credits](data/bwv.csv) for catalogue metadata. Source: Bach Digital (CC BY-NC). Applicable adaptations of Wikipedia and IMSLP metadata retain [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). RISM entries retain [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Compilation by Ethan Blackburn, [Bach Database](https://bachdatabase.com/downloads), [works.json](https://bachdatabase.com/data/works.json) version `2026-11-19+dec039416c`, accessed December 12, 2026. This project extracts identification and attribution fields, groups numeric entries and adds coverage and analysis data.

## Reproduce locally

Use Python 3.10+ and the standard library. The raw scores stay local. The new archive downloader verifies the pinned hashes and resumes interrupted downloads. The original import scripts depend on upstream sites and can change as their collections evolve. Compare the resulting inventory with the committed hashes.

```bash
python3 scripts/download_bach_midi.py
python3 scripts/download_bach_kern.py
python3 scripts/download_archive.py
python3 scripts/analyze_bach_phi.py
python3 -m unittest discover -s scripts
npm ci
python3 scripts/export_site_data.py
```

The exporter writes the JSON, three downloadable CSVs and SVG excerpts to `site/data/`. Deploy those together to `data/` on the `gh-pages` branch alongside its HTML, JavaScript and CSS. [Verovio](https://www.verovio.org/) runs at build time. The browser requests only the selected score.

Each excerpt covers the measures containing the four detected attacks. A single melodic line or a two-staff reduction uses one rhythmic stream per staff. Playback follows the reduction. Geometry uses the original detector times. The caption flags the 4/4 fallback when MIDI meter is missing. Independent inner voices and performance markings are omitted. The MusicXML reader is scoped to the four pinned partwise scores, including an extra rest correction in BWV 182.
