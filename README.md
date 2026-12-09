# Bach Motif Exploration (`B–A–C–H`, Cross Geometry & Golden Ratio)

An automated symbolic music analysis of **704 unique J.S. Bach compositions** (from 876 MIDI files) searching for Bach's musical cryptogram — **B♭ – A – C – B♮** (where *B* = B♭ and *H* = B♮ in German notation) — and measuring:

1. **Cruciform ("Cross") Geometry**: Whether the four notes form a geometric cross in 2D pitch–time space, where the crossbar (`B♭ → B♮`) intersects the vertical shaft (`A → C`), along with exact intersection symmetry, orthogonality angle, area, and contrapuntal voice-crossing.
2. **Golden Ratio ($\Phi$) Placement**: Whether each motif lands near or straddles $\phi^{-1} \approx 0.6180$ or $1 - \phi^{-1} \approx 0.3820$ across four independent measurements: **bars (measures)**, **beats/ticks**, **wall-clock seconds** (tempo-aware), and **cumulative note count**.
3. **Double Crosses**: Compositions where Bach spells his name twice with a **larger cross** nested over, overlapping, or paired with a **smaller cross**.

> **Interactive Explorer**: Browse all detected motifs with live **VexFlow** sheet music excerpts, 2D pitch–time cross geometry diagrams, $\Phi$ timelines, and Web Audio playback on GitHub Pages:  
> **https://jbaylies.github.io/Bach_Motif_Exploration/**

---

## Highlights from the Corpus

- **704 unique works analyzed** (2,045,311 notes parsed with zero errors) from [Bach Central](http://www.bachcentral.com/) and [Dave's J.S. Bach Page](http://www.jsbach.net/midi/).
- **45 works** contain direct melodic `B–A–C–H` occurrences (**39 works / 64 instances** forming true geometric crosses), plus **14** salient long-note and **5** structural downbeat macro-crosses.
- **English Suite No. 6 in D minor, BWV 811 (Gigue)** leads the corpus with **6 direct `B–A–C–H` crosses** and **2 larger-over-smaller double-cross pairs** — one sitting right at `0.6052` (within 1.29% of $\phi^{-1} = 0.6180$).
- **Clavier-Übung III (Catechism No. 8)** features a slow cantus-firmus `B–A–C–H` cross with contrapuntal voice-crossing that **straddles $1 - \phi^{-1} = 0.3820$ across all four metrics** (bars, ticks, seconds, and note count).
- **Corpus-level $\Phi$ test**: 15.6% of direct melodic `B–A–C–H` crosses fall within ±5% of $\phi^{-1}$ or $1 - \phi^{-1}$ in bar count (vs. 20.0% expected uniformly) — showing striking individual alignments without corpus-wide clustering above chance.

---

## Repository Structure

```text
scripts/
  download_bach_midi.py   # Downloads & extracts Bach MIDI archives into data/midi/
  midi_parser.py          # Zero-dependency Standard MIDI File (SMF) parser
  analyze_bach_phi.py     # Voice separation, B-A-C-H, cross geometry, double-cross & Phi analyzer
  export_site_data.py     # Exports VexFlow-ready musical excerpts for the gh-pages explorer
results/
  summary_report.txt      # Ranked tables & statistical summary
  bach_phi_motifs.csv     # Every detected motif with geometry & all 4 Phi metrics
  bach_phi_double_crosses.csv
  bach_phi_analysis.json  # Complete structured JSON output
data/
  manifest.json           # Index of the 876 MIDI files analyzed (raw MIDIs are gitignored)
```

---

## Reproducing Locally

All scripts use only the Python 3 standard library (no external dependencies required):

```bash
# 1. Download the Bach MIDI archives (~876 MIDI files)
python3 scripts/download_bach_midi.py

# 2. Run the B-A-C-H, cross geometry, double-cross, and Golden Ratio analysis
python3 scripts/analyze_bach_phi.py

# 3. (Optional) Export VexFlow excerpt JSON for the interactive site
python3 scripts/export_site_data.py
```
