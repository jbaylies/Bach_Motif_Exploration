/* Bach Motif Explorer — VexFlow + 2D Cross Geometry + Golden Ratio Timeline + Web Audio */

const PHI_MAJOR = 0.6180339887;
const PHI_MINOR = 0.3819660113;

let DATA = null;
let SELECTED_ID = null;
let AUDIO_CTX = null;
let ACTIVE_TIMEOUTS = [];

const MODE_LABELS = {
  direct_melodic: "Direct Melodic",
  grand_staff_cross: "Grand-Staff Cross",
  salient_long_note: "Salient Long-Note",
  structural_downbeat: "Structural Downbeat",
};

function midiToFreq(midi) {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

function stopPlayback() {
  for (const t of ACTIVE_TIMEOUTS) clearTimeout(t);
  ACTIVE_TIMEOUTS = [];
}

function playNotes(notes, bpm = 100) {
  stopPlayback();
  if (!notes || !notes.length) return;
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return;
  if (!AUDIO_CTX) AUDIO_CTX = new AudioCtx();
  if (AUDIO_CTX.state === "suspended") AUDIO_CTX.resume();

  const secPerBeat = 60 / bpm;
  const now = AUDIO_CTX.currentTime + 0.04;
  const t0 = notes[0].rel_beat ?? 0;

  // Compress long gaps if structural_downbeat spans many bars
  let prevBeat = t0;
  let playCursor = 0;

  notes.forEach((n, idx) => {
    const rawGap = idx === 0 ? 0 : Math.max(0.18, (n.rel_beat ?? idx) - prevBeat);
    const clampedGap = Math.min(rawGap, 2.0);
    if (idx > 0) playCursor += clampedGap * secPerBeat;
    prevBeat = n.rel_beat ?? idx;

    const start = now + playCursor;
    const dur = Math.max(0.16, Math.min(1.4, (n.beats || 0.75) * secPerBeat * 0.92));

    // Gentle harpsichord/organ hybrid voice
    const osc1 = AUDIO_CTX.createOscillator();
    const osc2 = AUDIO_CTX.createOscillator();
    const filter = AUDIO_CTX.createBiquadFilter();
    const gain = AUDIO_CTX.createGain();

    osc1.type = "triangle";
    osc2.type = "sawtooth";
    const freq = midiToFreq(n.midi);
    osc1.frequency.setValueAtTime(freq, start);
    osc2.frequency.setValueAtTime(freq, start);

    filter.type = "lowpass";
    filter.frequency.setValueAtTime(n.is_motif ? 2600 : 1700, start);
    filter.frequency.exponentialRampToValueAtTime(600, start + dur);

    const peak = n.is_motif ? 0.20 : 0.12;
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.linearRampToValueAtTime(peak, start + 0.015);
    gain.gain.exponentialRampToValueAtTime(peak * 0.45, start + dur * 0.6);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);

    osc1.connect(filter);
    osc2.connect(filter);
    filter.connect(gain);
    gain.connect(AUDIO_CTX.destination);

    osc1.start(start);
    osc2.start(start);
    osc1.stop(start + dur + 0.03);
    osc2.stop(start + dur + 0.03);
  });
}

function getBasis() {
  const el = document.getElementById("basis-select");
  return el ? el.value : "notated_bars";
}

function sourceBadgeHtml(m) {
  if (m.source_format === "kern_score") {
    return `<span class="badge score" title="Humdrum **kern score: exact barlines, unrepeated, enharmonic B♭–A–C–B♮ verified">Score **kern ✓</span>`;
  }
  if (m.repeats_detected > 0) {
    return `<span class="badge folded" title="${m.folded_repeat_bar_count} repeated bars folded out of MIDI">MIDI (Folded)</span>`;
  }
  return `<span class="badge">MIDI</span>`;
}

function renderCorpusStrip(motifs) {
  const container = document.getElementById("corpus-strip-svg");
  const basis = getBasis();
  const titleEl = document.getElementById("strip-title");
  if (titleEl) {
    titleEl.textContent =
      basis === "notated_bars"
        ? "Corpus-Wide Position of All Direct B–A–C–H Crosses (Notated / Repeat-Folded Bars, 0% → 100%)"
        : "Corpus-Wide Position of All Direct B–A–C–H Crosses (Performed / Raw MIDI Bars, 0% → 100%)";
  }

  const directCrosses = motifs.filter(
    (m) => m.detection_mode === "direct_melodic" && m.is_cross
  );

  const W = 1080;
  const H = 68;
  const padL = 28;
  const padR = 28;
  const trackW = W - padL - padR;

  const xOf = (r) => padL + Math.max(0, Math.min(1, r)) * trackW;
  const x382 = xOf(PHI_MINOR);
  const x618 = xOf(PHI_MAJOR);

  let dots = "";
  directCrosses.forEach((m, idx) => {
    const r = m.phi[basis].center_ratio;
    const cx = xOf(r).toFixed(1);
    const cy = (24 + ((idx * 11) % 24)).toFixed(1);
    const isSelected = m.id === SELECTED_ID;
    const radius = isSelected ? 6.5 : 4.2;
    const fill = isSelected ? "#ffffff" : m.source_format === "kern_score" ? "#34d399" : "#f87171";
    const stroke = isSelected ? "#f3c65f" : "#231f1b";
    const sw = isSelected ? 2.5 : 1;
    const barDisp = basis === "notated_bars" ? `${m.notated_center_bar}/${m.notated_total_bars}` : `${m.center_bar}/${m.total_bars}`;
    const tip = `${m.bwv} ${m.title} — bar ${barDisp} (${(r * 100).toFixed(1)}%)`;
    dots += `<circle class="strip-dot" data-id="${m.id}" cx="${cx}" cy="${cy}" r="${radius}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" style="cursor:pointer"><title>${escapeHtml(tip)}</title></circle>`;
  });

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="Corpus golden ratio distribution">
      <line x1="${padL}" y1="36" x2="${W - padR}" y2="36" stroke="rgba(255,255,255,0.22)" stroke-width="2" />
      <line x1="${x382}" y1="8" x2="${x382}" y2="56" stroke="#f3c65f" stroke-width="2" stroke-dasharray="4,3" />
      <text x="${x382}" y="66" fill="#f3c65f" font-size="11" text-anchor="middle" font-weight="600">1 − φ⁻¹ (38.2%)</text>
      <line x1="${x618}" y1="8" x2="${x618}" y2="56" stroke="#f3c65f" stroke-width="2" stroke-dasharray="4,3" />
      <text x="${x618}" y="66" fill="#f3c65f" font-size="11" text-anchor="middle" font-weight="600">φ⁻¹ (61.8%)</text>
      <text x="${padL}" y="66" fill="#cfc6b8" font-size="10" text-anchor="start">0%</text>
      <text x="${W - padR}" y="66" fill="#cfc6b8" font-size="10" text-anchor="end">100%</text>
      ${dots}
    </svg>
  `;

  container.querySelectorAll(".strip-dot").forEach((el) => {
    el.addEventListener("click", () => {
      const id = Number(el.getAttribute("data-id"));
      selectMotif(id, true);
    });
  });
}

function buildVexNotes(VF, notesData, clef, annJustify) {
  const vexNotes = notesData.map((nd) => {
    const baseDur = nd.dur.replace("d", "");
    const sn = new VF.StaveNote({
      clef: clef || "treble",
      keys: [nd.key],
      duration: baseDur,
      auto_stem: true,
    });

    if (nd.acc) {
      sn.addModifier(new VF.Accidental(nd.acc), 0);
    }
    if (nd.dotted) {
      VF.Dot.buildAndAttach([sn], { all: true });
    }

    if (nd.is_motif) {
      sn.setStyle({ fillStyle: "#b91c1c", strokeStyle: "#b91c1c" });
      const ann = new VF.Annotation(nd.letter || "")
        .setFont("Georgia", 14, "bold")
        .setVerticalJustification(annJustify);
      ann.setStyle({ fillStyle: "#b91c1c" });
      sn.addModifier(ann, 0);
    } else {
      sn.setStyle({ fillStyle: "#2c2825", strokeStyle: "#2c2825" });
    }
    return sn;
  });

  const beams = [];
  let run = [];
  vexNotes.forEach((sn, idx) => {
    const d = notesData[idx].dur.replace("d", "");
    if (d === "8" || d === "16") {
      run.push(sn);
      if (run.length === 4) {
        beams.push(new VF.Beam(run));
        run = [];
      }
    } else {
      if (run.length >= 2) beams.push(new VF.Beam(run));
      run = [];
    }
  });
  if (run.length >= 2) beams.push(new VF.Beam(run));
  return { vexNotes, beams };
}

function renderVexFlow(motif) {
  const container = document.getElementById("vexflow-container");
  container.innerHTML = "";

  const VF = window.Vex && window.Vex.Flow;
  if (!VF) {
    container.innerHTML = `<p class="muted">VexFlow library could not load. Notes: ${motif.note_names.join(" – ")}</p>`;
    return;
  }

  const excerpt = motif.excerpt;
  if (excerpt.clef === "grand") {
    const trebleData = excerpt.treble || [];
    const bassData = excerpt.bass || [];
    const maxLen = Math.max(trebleData.length, bassData.length, 4);
    const width = Math.max(680, Math.min(1060, maxLen * 62 + 150));
    const height = 265;

    const renderer = new VF.Renderer(container, VF.Renderer.Backends.SVG);
    renderer.resize(width, height);
    const ctx = renderer.getContext();

    const staveTop = new VF.Stave(34, 24, width - 54);
    staveTop.addClef("treble");
    try { staveTop.addTimeSignature(excerpt.time_sig || "4/4"); } catch (_) { staveTop.addTimeSignature("4/4"); }
    staveTop.setContext(ctx).draw();

    const staveBot = new VF.Stave(34, 134, width - 54);
    staveBot.addClef("bass");
    try { staveBot.addTimeSignature(excerpt.time_sig || "4/4"); } catch (_) { staveBot.addTimeSignature("4/4"); }
    staveBot.setContext(ctx).draw();

    new VF.StaveConnector(staveTop, staveBot).setType(VF.StaveConnector.type.BRACE).setContext(ctx).draw();
    new VF.StaveConnector(staveTop, staveBot).setType(VF.StaveConnector.type.SINGLE_LEFT).setContext(ctx).draw();
    new VF.StaveConnector(staveTop, staveBot).setType(VF.StaveConnector.type.SINGLE_RIGHT).setContext(ctx).draw();

    const fmtW = width - 150;
    if (trebleData.length) {
      const { vexNotes, beams } = buildVexNotes(VF, trebleData, "treble", VF.Annotation.VerticalJustify.TOP);
      const vTop = new VF.Voice({ num_beats: 4, beat_value: 4 }).setStrict(false).addTickables(vexNotes);
      new VF.Formatter().joinVoices([vTop]).format([vTop], fmtW);
      vTop.draw(ctx, staveTop);
      beams.forEach((b) => b.setContext(ctx).draw());
    }
    if (bassData.length) {
      const { vexNotes, beams } = buildVexNotes(VF, bassData, "bass", VF.Annotation.VerticalJustify.BOTTOM);
      const vBot = new VF.Voice({ num_beats: 4, beat_value: 4 }).setStrict(false).addTickables(vexNotes);
      new VF.Formatter().joinVoices([vBot]).format([vBot], fmtW);
      vBot.draw(ctx, staveBot);
      beams.forEach((b) => b.setContext(ctx).draw());
    }

    document.getElementById("score-caption").textContent =
      `Grand Staff (Treble + Bass) · Meter: ${excerpt.time_sig} · ${motif.voice}`;
    return;
  }

  const notesData = excerpt.notes || [];
  if (!notesData.length) return;

  const width = Math.max(660, Math.min(1060, notesData.length * 56 + 130));
  const height = 160;

  const renderer = new VF.Renderer(container, VF.Renderer.Backends.SVG);
  renderer.resize(width, height);
  const ctx = renderer.getContext();

  const stave = new VF.Stave(16, 26, width - 32);
  stave.addClef(excerpt.clef || "treble");
  if (excerpt.time_sig) {
    try {
      stave.addTimeSignature(excerpt.time_sig);
    } catch (_) {
      stave.addTimeSignature("4/4");
    }
  }
  stave.setContext(ctx).draw();

  const { vexNotes, beams } = buildVexNotes(VF, notesData, excerpt.clef || "treble", VF.Annotation.VerticalJustify.TOP);
  const voice = new VF.Voice({ num_beats: 4, beat_value: 4 });
  voice.setStrict(false);
  voice.addTickables(vexNotes);

  new VF.Formatter().joinVoices([voice]).format([voice], width - 120);
  voice.draw(ctx, stave);
  beams.forEach((b) => b.setContext(ctx).draw());

  document.getElementById("score-caption").textContent =
    `Clef: ${excerpt.clef} · Meter: ${excerpt.time_sig} · Voice: ${motif.voice}`;
}

function renderCrossGeometry(motif) {
  const container = document.getElementById("cross-svg-container");
  const pts = motif.cross_pts;
  const W = 420;
  const H = 210;
  const padX = 52;
  const padY = 30;

  const ts = pts.map((p) => p.t);
  const ps = pts.map((p) => p.p);
  const minT = Math.min(...ts);
  const maxT = Math.max(...ts) || 1;
  const minP = Math.min(...ps) - 1;
  const maxP = Math.max(...ps) + 1;

  const xOf = (t) => padX + ((t - minT) / Math.max(0.01, maxT - minT)) * (W - 2 * padX);
  const yOf = (p) => H - padY - ((p - minP) / Math.max(1, maxP - minP)) * (H - 2 * padY);

  const coords = pts.map((pt) => ({ ...pt, x: xOf(pt.t), y: yOf(pt.p) }));
  const [p1, p2, p3, p4] = coords;

  // Intersection point if cross
  let crossDot = "";
  if (motif.is_cross && motif.cross_u !== null) {
    const ix = p1.x + motif.cross_u * (p4.x - p1.x);
    const iy = p1.y + motif.cross_u * (p4.y - p1.y);
    crossDot = `
      <circle cx="${ix.toFixed(1)}" cy="${iy.toFixed(1)}" r="7" fill="none" stroke="#b47b08" stroke-width="2" />
      <circle cx="${ix.toFixed(1)}" cy="${iy.toFixed(1)}" r="3" fill="#b47b08" />
    `;
  }

  // Faint melodic path P1 -> P2 -> P3 -> P4
  const poly = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");

  let pitchGrid = "";
  for (let p = Math.ceil(minP); p <= Math.floor(maxP); p++) {
    const y = yOf(p).toFixed(1);
    pitchGrid += `<line x1="${padX - 10}" y1="${y}" x2="${W - padX + 10}" y2="${y}" stroke="#ece5d8" stroke-width="1" />`;
  }

  const nodeCircles = coords
    .map((c, i) => {
      const dy = i === 1 ? 19 : i === 2 ? -12 : -11;
      return `
        <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="6" fill="#b91c1c" stroke="#fff" stroke-width="1.8" />
        <text x="${c.x.toFixed(1)}" y="${(c.y + dy).toFixed(1)}" text-anchor="middle" font-size="12" font-weight="700" fill="#1e1b18">
          ${c.letter} (${c.name})
        </text>
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" width="100%" style="max-width:440px" role="img" aria-label="2D pitch-time cross geometry">
      ${pitchGrid}
      <polyline points="${poly}" fill="none" stroke="#c8bfb0" stroke-width="1.5" stroke-dasharray="4,3" />
      <!-- Crossbar B -> H -->
      <line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p4.x.toFixed(1)}" y2="${p4.y.toFixed(1)}" stroke="#b47b08" stroke-width="3" />
      <!-- Shaft A -> C -->
      <line x1="${p2.x.toFixed(1)}" y1="${p2.y.toFixed(1)}" x2="${p3.x.toFixed(1)}" y2="${p3.y.toFixed(1)}" stroke="#b91c1c" stroke-width="3" />
      ${crossDot}
      ${nodeCircles}
    </svg>
  `;

  document.getElementById("cross-caption").textContent = motif.is_cross
    ? `Crossbar (B→H) × Shaft (A→C) · ${motif.cross_angle_deg}°`
    : "Non-cruciform contour";

  document.getElementById("geom-stats").innerHTML = `
    <span>Contour: <strong>${motif.contour_type.replace("_", " ")}</strong></span>
    <span>Intervals: <strong class="mono">[${motif.intervals.join(", ")}]</strong></span>
    <span>Symmetry (u, v): <strong class="mono">${motif.cross_u ?? "—"}, ${motif.cross_v ?? "—"}</strong></span>
    <span>Span: <strong>${motif.time_span_beats} beats × ${motif.pitch_span_semitones} st</strong></span>
    <span>Voice Crossing: <strong>${motif.voice_crossing ? "Yes" : "No"}</strong></span>
  `;
}

function renderPhiBars(motif) {
  const container = document.getElementById("phi-bars-container");
  const rows = [
    { key: "notated_bars", label: "Notated Bars (Repeats Folded)" },
    { key: "bars", label: "Performed Bars (As Played)" },
    { key: "ticks", label: "Musical Beats / Ticks" },
    { key: "seconds", label: "Performance Time (Seconds)" },
    { key: "notes", label: "Cumulative Note Index" },
  ];

  container.innerHTML = rows
    .map(({ key, label }) => {
      const pm = motif.phi[key];
      const leftPct = (pm.start_ratio * 100).toFixed(2);
      const widthPct = Math.max(1.2, (pm.end_ratio - pm.start_ratio) * 100).toFixed(2);
      const strad = pm.straddles_phi_major || pm.straddles_phi_minor;
      const distPct = (pm.min_phi_dist * 100).toFixed(2);
      const phiLabel = pm.nearest_phi === "phi_618" ? "φ⁻¹ (61.8%)" : "1−φ⁻¹ (38.2%)";
      const tag = strad
        ? `<span class="phi-hit">STRADDLES ${phiLabel}</span>`
        : pm.min_phi_dist <= 0.025
        ? `<span class="phi-hit">Δ ${distPct}% from ${phiLabel}</span>`
        : `<span class="muted">Δ ${distPct}% from ${phiLabel}</span>`;

      return `
        <div class="phi-row">
          <div class="phi-row-head">
            <span><strong>${label}</strong> · ${(pm.center_ratio * 100).toFixed(2)}%</span>
            <span>${tag}</span>
          </div>
          <div class="phi-track">
            <div class="phi-marker-line" style="left:38.197%" title="1 - phi^-1 = 38.20%"></div>
            <div class="phi-marker-line" style="left:61.803%" title="phi^-1 = 61.80%"></div>
            <div class="phi-motif-span" style="left:${leftPct}%;width:${widthPct}%" title="${label}: ${(pm.start_ratio * 100).toFixed(1)}%–${(pm.end_ratio * 100).toFixed(1)}%"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function selectMotif(id, scrollIntoView = false) {
  const motif = DATA.motifs.find((m) => m.id === id);
  if (!motif) return;
  SELECTED_ID = id;
  stopPlayback();

  // Badges
  const badges = [];
  if (motif.bwv && motif.bwv !== "—") badges.push(`<span class="badge bwv">${escapeHtml(motif.bwv)}</span>`);
  badges.push(sourceBadgeHtml(motif));
  badges.push(`<span class="badge mode">${MODE_LABELS[motif.detection_mode] || motif.detection_mode}</span>`);
  if (motif.motif_type === "HCAB_retrograde") badges.push(`<span class="badge">Retrograde H–C–A–B</span>`);
  if (motif.motif_type === "BACH_X_cross") badges.push(`<span class="badge">X-Cross (B↔C × H↔A)</span>`);
  if (motif.is_cross) badges.push(`<span class="badge cross">Cruciform Cross (${motif.cross_angle_deg}°)</span>`);
  if (motif.straddles_phi_any || motif.best_phi_dist <= 0.025) {
    badges.push(`<span class="badge phi">On / Very Near Φ</span>`);
  }
  document.getElementById("insp-badges").innerHTML = badges.join("");
  document.getElementById("insp-title").textContent = motif.title;
  const repeatNote =
    motif.repeats_detected > 0
      ? `Notated bars ${motif.notated_start_bar}–${motif.notated_end_bar} of ${motif.notated_total_bars} (performed MIDI: ${motif.start_bar}–${motif.end_bar} of ${motif.total_bars}, ${motif.folded_repeat_bar_count} repeat bars folded)`
      : `Bars ${motif.notated_start_bar}–${motif.notated_end_bar} of ${motif.notated_total_bars}`;
  document.getElementById("insp-meta").textContent =
    `${repeatNote} · Notes: ${motif.note_names.join(" – ")} · File: ${motif.file}`;

  renderVexFlow(motif);
  renderCrossGeometry(motif);
  renderPhiBars(motif);
  renderCorpusStrip(DATA.motifs);

  // Highlight selected table row
  document.querySelectorAll("#motif-tbody tr").forEach((tr) => {
    tr.classList.toggle("selected", Number(tr.getAttribute("data-id")) === id);
  });

  if (scrollIntoView) {
    document.getElementById("inspector").scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function renderDoubleCrosses() {
  const grid = document.getElementById("double-cross-grid");
  const allDcs = DATA.double_crosses || [];
  if (!allDcs.length) {
    document.getElementById("double-cross-section").style.display = "none";
    return;
  }
  // Show top 12 unique double-crosses sorted by strictly_nested + closest to notated Phi
  const dcs = [...allDcs]
    .sort((a, b) => {
      const ra = a.relation === "strictly_nested" ? 0 : a.relation === "overlapping" ? 1 : 2;
      const rb = b.relation === "strictly_nested" ? 0 : b.relation === "overlapping" ? 1 : 2;
      if (ra !== rb) return ra - rb;
      return a.best_notated_phi_dist - b.best_notated_phi_dist;
    })
    .slice(0, 12);

  grid.innerHTML = dcs
    .map((dc, idx) => {
      // Find matching motif IDs for Large and Small crosses
      const lBar = parseFloat(dc.large_bars.split("-")[0]);
      const sBar = parseFloat(dc.small_bars.split("-")[0]);
      const lMotif = DATA.motifs.find(
        (m) => m.file === dc.file && Math.abs(m.start_bar - lBar) < 0.2
      );
      const sMotif = DATA.motifs.find(
        (m) => m.file === dc.file && Math.abs(m.start_bar - sBar) < 0.2
      );

      return `
        <div class="dc-card">
          <div class="inspector-badges">
            <span class="badge bwv">${escapeHtml(dc.bwv)}</span>
            <span class="badge cross">Area ${dc.area_ratio_L_over_S}× · Time ${dc.time_ratio_L_over_S}×</span>
            ${dc.best_bar_phi_dist <= 0.025 ? `<span class="badge phi">Performed Φ Δ ${(dc.best_bar_phi_dist * 100).toFixed(2)}%</span>` : ""}
          </div>
          <h3>${escapeHtml(dc.title)} (Repeat-Deduplicated Pair #${idx + 1})</h3>
          <p class="dc-detail"><strong>Larger Cross:</strong> <span class="mono">${dc.large_notes}</span> at notated bars ${dc.large_notated_bars}/${dc.notated_total_bars} (${(dc.large_notated_ratio * 100).toFixed(1)}% · performed ${(dc.large_bar_ratio * 100).toFixed(1)}%)</p>
          <p class="dc-detail"><strong>Smaller Cross:</strong> <span class="mono">${dc.small_notes}</span> at notated bars ${dc.small_notated_bars}/${dc.notated_total_bars} (${(dc.small_notated_ratio * 100).toFixed(1)}% · performed ${(dc.small_bar_ratio * 100).toFixed(1)}%)</p>
          <div class="dc-actions">
            ${lMotif ? `<button class="btn btn-secondary" data-jump="${lMotif.id}">Inspect Larger Cross</button>` : ""}
            ${sMotif ? `<button class="btn btn-primary" data-jump="${sMotif.id}">Inspect Smaller Cross</button>` : ""}
          </div>
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll("button[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectMotif(Number(btn.getAttribute("data-jump")), true);
    });
  });
}

function renderTable() {
  const q = document.getElementById("search-input").value.trim().toLowerCase();
  const basis = getBasis();
  const source = document.getElementById("source-filter").value;
  const mode = document.getElementById("mode-filter").value;
  const sortBy = document.getElementById("sort-select").value;
  const crossOnly = document.getElementById("chk-cross").checked;
  const phiOnly = document.getElementById("chk-phi").checked;

  const thBars = document.getElementById("th-bars");
  if (thBars) thBars.textContent = basis === "notated_bars" ? "Notated Bars" : "Performed Bars";

  let rows = DATA.motifs.filter((m) => {
    if (source !== "all" && m.source_format !== source) return false;
    if (mode !== "all" && m.detection_mode !== mode) return false;
    if (crossOnly && !m.is_cross) return false;
    if (phiOnly && m.phi[basis].min_phi_dist > 0.05 && m.best_phi_dist > 0.05) return false;
    if (q) {
      const hay = `${m.bwv} ${m.title} ${m.file} ${m.note_names.join(" ")}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    if (sortBy === "phi_bars") return a.phi[basis].min_phi_dist - b.phi[basis].min_phi_dist;
    if (sortBy === "phi_any") return a.best_phi_dist - b.best_phi_dist;
    if (sortBy === "angle") return b.cross_angle_deg - a.cross_angle_deg;
    return a.title.localeCompare(b.title);
  });

  document.getElementById("shown-count").textContent = rows.length;
  const tbody = document.getElementById("motif-tbody");
  tbody.innerHTML = rows
    .map((m) => {
      const pb = m.phi[basis];
      const isSelected = m.id === SELECTED_ID;
      const barPhiClass = pb.min_phi_dist <= 0.025 || pb.straddles_phi_major || pb.straddles_phi_minor ? "phi-hit" : "";
      const bestPhiClass = m.best_phi_dist <= 0.015 ? "phi-hit" : "";
      const barRange =
        basis === "notated_bars"
          ? `${m.notated_start_bar.toFixed(1)}–${m.notated_end_bar.toFixed(1)} / ${m.notated_total_bars.toFixed(0)}`
          : `${m.start_bar.toFixed(1)}–${m.end_bar.toFixed(1)} / ${m.total_bars.toFixed(0)}`;
      return `
        <tr data-id="${m.id}" class="${isSelected ? "selected" : ""}">
          <td class="mono"><strong>${escapeHtml(m.bwv)}</strong></td>
          <td>${sourceBadgeHtml(m)}</td>
          <td>${escapeHtml(m.title)}</td>
          <td>${MODE_LABELS[m.detection_mode] || m.detection_mode}</td>
          <td class="mono">${m.note_names.join("–")}</td>
          <td>${m.is_cross ? `${m.cross_angle_deg}°` : "No"}</td>
          <td class="mono">${barRange}</td>
          <td class="mono">${(pb.center_ratio * 100).toFixed(2)}%</td>
          <td class="mono ${barPhiClass}">${(pb.min_phi_dist * 100).toFixed(2)}%${pb.straddles_phi_major || pb.straddles_phi_minor ? " ★" : ""}</td>
          <td class="mono ${bestPhiClass}">${(m.best_phi_dist * 100).toFixed(2)}%</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("tr").forEach((tr) => {
    tr.addEventListener("click", () => {
      selectMotif(Number(tr.getAttribute("data-id")), true);
    });
  });

  renderCorpusStrip(DATA.motifs);
}

function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function init() {
  const resp = await fetch("data/bach_explorer_data.json");
  DATA = await resp.json();

  const c = DATA.summary.corpus;
  const cnt = DATA.summary.counts;
  const st = DATA.summary.phi_statistics_direct_BACH_crosses;

  document.getElementById("kpi-works").textContent = `${c.total_works_analyzed.toLocaleString()} (${c.kern_score_works_analyzed} **kern)`;
  document.getElementById("kpi-crosses").textContent = `${cnt.total_direct_BACH_crosses} (${cnt.works_with_direct_BACH_cross} works)`;
  document.getElementById("kpi-phi").textContent = cnt.works_with_direct_BACH_cross_exact_on_notated_phi;
  document.getElementById("kpi-double").textContent = cnt.total_double_cross_pairs;

  document.getElementById("corpus-stat-note").textContent =
    `Corpus Φ test (notated / repeat-folded bars, ${c.total_repeated_bars_folded.toLocaleString()} repeated MIDI bars folded): ${st["within_5pct_notated_bars"]}/${st.n} (${((100 * st["within_5pct_notated_bars"]) / st.n).toFixed(1)}%) fall within ±5% of 38.2% or 61.8% (uniform chance = 20.0%). Green dots = Humdrum **kern scores; red dots = MIDI.`;

  renderDoubleCrosses();
  renderTable();

  // Bind controls
  ["search-input", "basis-select", "source-filter", "mode-filter", "sort-select", "chk-cross", "chk-phi"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderTable);
    document.getElementById(id).addEventListener("change", renderTable);
  });

  document.getElementById("btn-play").addEventListener("click", () => {
    const m = DATA.motifs.find((x) => x.id === SELECTED_ID);
    if (m) playNotes(m.excerpt.notes, 96);
  });

  document.getElementById("btn-play-motif").addEventListener("click", () => {
    const m = DATA.motifs.find((x) => x.id === SELECTED_ID);
    if (m) {
      const only = m.excerpt.notes.filter((n) => n.is_motif);
      playNotes(only.length ? only : m.excerpt.notes, 80);
    }
  });

  // Select the top direct cross nearest to Phi initially
  if (DATA.motifs.length) {
    selectMotif(DATA.motifs[0].id, false);
  }
}

init().catch((err) => {
  console.error(err);
  document.getElementById("insp-title").textContent = "Failed to load analysis data.";
});
