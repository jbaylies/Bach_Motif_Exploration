# Bach Motif Exploration (`B–A–C–H`, Cross Geometry & Golden Ratio)

An automated symbolic music analysis of **1,121 J.S. Bach works** — **704 unique MIDI files (with automated repeat-folding)** + **417 score-verified Humdrum `**kern` files** — searching for Bach's musical cryptogram (**B♭ – A – C – B♮**, where *B* = B♭ and *H* = B♮ in German notation) and measuring:

1. **Cruciform ("Cross") Geometry**: Whether the four notes form a geometric cross in 2D pitch–time space where the crossbar (`B♭ → B♮`) intersects the vertical shaft (`A → C`), with exact intersection symmetry, orthogonality angle, area, and contrapuntal voice-crossing.
2. **Repeat-Aware Golden Ratio ($\Phi$) Placement**: Because raw MIDI unrolls binary repeats into linear time, the analyzer automatically detects and folds repeated bar blocks (tolerating 1st/2nd endings) and cross-validates against repeat-free Humdrum `**kern` scores — reporting **both Notated (repeat-folded)** and **Performed** $\Phi$ proximity across bars, beats/ticks, seconds, and cumulative note count.
3. **Enharmonic Verification**: On Humdrum `**kern` scores, verifies that Bach literally spelled `B♭–A–C–B♮` (not enharmonic coincidences like `A♯–A–C–B`).
4. **Double Crosses**: Compositions where Bach spells his name twice with a **larger cross** over/paired with a **smaller cross** (deduplicated across repeated sections).

> [**Open the interactive explorer**](https://jbaylies.github.io/Bach_Motif_Exploration/) to browse the motifs with Verovio sheet music, Web Audio playback, cross geometry diagrams, Φ timelines and a toggle between notated and performed bars.

---

## Highlights from the Unified Corpus

- **1,121 works analyzed**: 704 unique MIDI works (from [Bach Central](http://www.bachcentral.com/) & [Dave's J.S. Bach Page](http://www.jsbach.net/midi/)) + 417 Humdrum `**kern` scores ([370 Four-Part Chorales](https://github.com/craigsapp/bach-370-chorales), [The Art of Fugue](https://github.com/craigsapp/art-of-the-fugue), [The Musical Offering](https://github.com/craigsapp/bach-musical-offering), and [Brandenburg Concertos](https://github.com/musedata/humdrum-bach-brandenburg)).
- **MIDI repeat-folding**: Detected and folded **9,361 unrolled repeat bars** across **239 MIDI works**, removing **8 duplicate repeat-pass motif hits**.
- **59 works / 87 unique direct melodic `B–A–C–H` crosses** (plus 13 salient long-note and 7 structural downbeat macro-crosses). All `**kern` hits passed strict enharmonic `B♭–A–C–B♮` verification (0 false positives).
- **Closest Notated-Score $\Phi$ Hits**:
  - **English Suite No. 2 in A minor, BWV 807 — Allemande** (`bwv807b.mid`, repeat-folded to 25.9 bars): bar **16.9 / 25.9 = 0.6150** — **straddles $\phi^{-1} = 0.6180$** ($\Delta = 0.31\%$).
  - **Violin Partita No. 2 in D minor, BWV 1004 — Sarabande** (`vp2-3sar.mid`, repeat-folded to 28.0 bars): bar **18.1 / 28.0 = 0.6091** — **straddles $\phi^{-1}$** ($\Delta = 0.89\%$).
  - **English Suite No. 6 in D minor, BWV 811 — Gigue** (`bwv811h.mid`, repeat-folded from 112 → 56 bars): bass cross at bar **36.2 / 56.0 = 0.6300** ($\Delta = 1.20\%$), plus a **unique larger-over-smaller double-cross pair** at notated bars 42.3–43.1 & 44.6–45.0.
  - **Chorale BWV 305 (*Erbarm dich mein, o Herre Gott*, `**kern` score)**: bar **8.8 / 13.0 = 0.6012** — **straddles $\phi^{-1}$** ($\Delta = 1.68\%$).
- **Corpus-level $\Phi$ test**: 14.9% of unique direct melodic `B–A–C–H` crosses fall within ±5% of $\phi^{-1}$ or $1-\phi^{-1}$ in notated bars (vs. 20.0% expected uniformly).

---

## Reproducing Locally

The analysis uses the Python 3 standard library. Building the explorer also requires Node.js and npm for [Verovio](https://www.verovio.org/).

```bash
# 1. Download Bach MIDI archives (~876 MIDI files) and Humdrum **kern scores (417 .krn files)
python3 scripts/download_bach_midi.py
python3 scripts/download_bach_kern.py

# 2. Run the unified repeat-folded MIDI + **kern score analysis
python3 scripts/analyze_bach_phi.py

# 3. Generate the explorer data and self-contained SVG excerpts
npm ci
python3 scripts/export_site_data.py
```

### Score excerpts

The exporter writes `site/data/bach_explorer_data.json` and `site/data/scores/<id>.svg`. Deploy both together to `data/` on `gh-pages`, which holds the HTML, JavaScript and CSS. The browser requests one score at a time and needs no external engraving library.

Each excerpt covers the measures containing the four detected attacks. The exporter builds a single melodic line or a two-staff reduction of the participating parts, with one rhythmic stream per staff. The four colored notes come directly from the detector. Playback follows the reduction, including simultaneous attacks. The geometry diagram uses the original analysis times.

Humdrum excerpts use source barlines and spellings. MIDI timing, releases and enharmonic spellings are approximations. When a MIDI file lacks a time signature, the caption identifies the assumed 4/4 meter. These reductions omit independent inner voices and performance markings.

Run `python3 -m unittest discover -s scripts` to check the score exporter without downloading the corpus.
