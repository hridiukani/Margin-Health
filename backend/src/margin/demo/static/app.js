// Margin demo page. Plain JS, no build step. Talks to /api/demo/*.
"use strict";

const $ = (id) => document.getElementById(id);
const state = {
  charts: [],
  filter: "all",
  noteId: null,
  chart: null,
  review: null,   // prepared review shown on the page
  raw: null,      // raw review from a live run (sent to the answer key for scoring)
  selected: null, // selected finding index
};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch { /* not json */ }
  if (!res.ok) {
    const err = new Error((body && body.detail) || `${res.status} ${res.statusText}`);
    err.status = res.status;
    throw err;
  }
  return body;
}

// --- header ------------------------------------------------------------------

async function loadInfo() {
  const info = await api("/api/demo/info");
  $("disclaimer").textContent = info.disclaimer;
  const run = info.run;
  $("run-badge").innerHTML = run
    ? `Model <strong>${esc(run.model)}</strong> · prompt <strong>${esc(run.prompt_version)}</strong>`
    : "No saved eval run";
}

// --- chart picker ------------------------------------------------------------

function visibleCharts() {
  return state.charts.filter((c) =>
    state.filter === "all" || (state.filter === "clean" ? !c.has_issue : c.has_issue));
}

function renderPicker() {
  const list = visibleCharts();
  $("chart-select").innerHTML = list.map((c) =>
    `<option value="${esc(c.note_id)}">${esc(c.note_id)} · ${esc(c.chief_complaint)} (${c.age} ${esc(c.sex[0].toUpperCase())})</option>`
  ).join("");
  if (!list.some((c) => c.note_id === state.noteId)) {
    if (list.length) selectChart(list[0].note_id);
  } else {
    $("chart-select").value = state.noteId;
  }
}

function step(delta) {
  const list = visibleCharts();
  const i = list.findIndex((c) => c.note_id === state.noteId);
  const next = list[(i + delta + list.length) % list.length];
  if (next) selectChart(next.note_id);
}

async function selectChart(noteId) {
  state.noteId = noteId;
  state.review = state.raw = state.selected = null;
  $("chart-select").value = noteId;
  hideAlert();
  $("answer-card").classList.add("hidden");
  $("reveal").textContent = "Reveal answer key";
  $("review").innerHTML = `<div class="empty">Loading…</div>`;

  const [chart, saved] = await Promise.all([
    api(`/api/demo/charts/${noteId}`),
    api(`/api/demo/charts/${noteId}/review`),
  ]);
  if (state.noteId !== noteId) return; // user moved on
  state.chart = chart;
  renderNote();
  renderClaim();
  if (saved.available) {
    state.review = saved.review;
    renderReview();
  } else {
    renderNoReview(saved.reason);
  }
}

// --- note and claim ----------------------------------------------------------

function renderNote() {
  const { note_text, patient } = state.chart;
  $("patient").textContent = `${patient.id} · ${patient.age}-year-old ${patient.sex}`;
  const f = state.review && state.selected != null ? state.review.findings[state.selected] : null;
  if (f && f.span) {
    const [a, b] = f.span;
    $("note").innerHTML = esc(note_text.slice(0, a)) + `<mark id="hl">${esc(note_text.slice(a, b))}</mark>` + esc(note_text.slice(b));
    $("hl").scrollIntoView({ behavior: "smooth", block: "center" });
  } else {
    $("note").textContent = note_text;
  }
}

function codeList(codes) {
  return `<ul class="codes">${codes.map((c) =>
    `<li><span class="code">${esc(c.code)}</span><span>${esc(c.description || "description not in catalog")}</span></li>`
  ).join("")}</ul>`;
}

function renderClaim() {
  const { claim } = state.chart;
  $("claim").innerHTML = `
    <div class="claim-em"><span class="muted">E/M office visit</span><span class="code-pill">${esc(claim.em_level)}</span></div>
    <div class="section-title">ICD-10 diagnoses</div>
    ${codeList(claim.icd10)}`;
}

// --- review ------------------------------------------------------------------

function renderNoReview(reason) {
  $("source-tag").textContent = "";
  $("review").innerHTML = `<div class="empty">${esc(reason)}<br>Use <strong>Run review live</strong> to review this chart now.</div>`;
}

function groundingLine(f) {
  if (f.grounding === "not_applicable") return `<div class="ground na">No quote needed (finding is about something missing from the note)</div>`;
  if (!f.span) return `<div class="ground bad">⚠ Quote not found word for word in the note${f.counted ? "" : " · not counted"}</div>`;
  return `<div class="ground ok">✓ Quote found in the note · click to highlight</div>`;
}

function renderReview() {
  const r = state.review;
  const live = r.source === "live";
  $("source-tag").textContent = live ? "Live review (just now)" : "Saved eval run";
  $("source-tag").className = "source-tag" + (live ? " live" : "");

  const flag = r.verdict === "flag";
  const conf = r.confidence != null ? `<span class="conf">confidence ${Math.round(r.confidence * 100)}%</span>` : "";
  const em = r.em;
  const delta = em.direction === "same" ? "matches billed" : em.direction;

  const mdm = r.mdm.map((m) =>
    `<span class="el">${esc(m.element)}</span><span class="rating">${esc(m.rating)}</span><span class="why">${esc(m.meaning)}</span>`
  ).join("");

  const findings = r.findings.length ? r.findings.map((f) => `
    <div class="finding${f.counted ? "" : " uncounted"}${state.selected === f.index ? " selected" : ""}" data-i="${f.index}">
      <div class="row">
        <span class="sev ${esc(f.severity)}">${esc(f.severity)}</span>
        <span class="title">${esc(f.type_label)}${f.code ? ` · ${esc(f.code)}` : ""}</span>
        <span class="tag neutral hidden" data-score="${f.index}"></span>
      </div>
      ${f.code_description ? `<div class="muted">${esc(f.code_description)}</div>` : ""}
      <div class="expl">${esc(f.explanation)}</div>
      ${f.evidence ? `<div class="quote">“${esc(f.evidence)}”</div>` : ""}
      ${groundingLine(f)}
    </div>`).join("") : `<div class="empty">No findings.</div>`;

  const ft = r.footer;
  const footer = [
    `model ${esc(ft.model)}`,
    `prompt ${esc(ft.prompt_version)}`,
    `${(ft.tokens_in + ft.tokens_out).toLocaleString()} tokens (${ft.tokens_in.toLocaleString()} in / ${ft.tokens_out.toLocaleString()} out)`,
    ft.latency_s != null ? `${ft.latency_s.toFixed(1)} s` : "latency n/a",
    ft.cost_usd != null ? `$${ft.cost_usd.toFixed(4)}` : "cost n/a",
  ].join(" · ");

  $("review").innerHTML = `
    <div class="verdict ${flag ? "flag" : "pass"}">${flag ? "⚑" : "✓"} ${esc(r.verdict_text)}${conf}</div>
    <div class="levels">
      <div class="lv"><span class="lv-label">Agent E/M</span><span class="lv-code">${esc(em.agent)}</span></div>
      <div class="lv"><span class="lv-label">Billed E/M</span><span class="lv-code">${esc(em.billed)}</span></div>
      <span class="delta${em.direction === "same" ? "" : " differs"}">${esc(delta)}</span>
    </div>
    <div class="section-title">Medical decision making (2021 AMA)</div>
    <div class="mdm">${mdm}</div>
    <div class="caption">Ratings are the agent's; the text is what each rating means under the AMA table.</div>
    <div class="section-title">Findings</div>
    <div class="findings">${findings}</div>
    <div class="footer-line">${footer}</div>`;

  $("review").querySelectorAll(".finding").forEach((el) =>
    el.addEventListener("click", () => selectFinding(Number(el.dataset.i))));
}

function selectFinding(i) {
  state.selected = state.selected === i ? null : i;
  $("review").querySelectorAll(".finding").forEach((el) =>
    el.classList.toggle("selected", Number(el.dataset.i) === state.selected));
  renderNote();
}

// --- live review -------------------------------------------------------------

function showAlert(msg, kind = "") {
  $("alert").textContent = msg;
  $("alert").className = "alert" + (kind ? ` ${kind}` : "");
}
function hideAlert() { $("alert").className = "alert hidden"; }

async function runLive() {
  const noteId = state.noteId;
  const btn = $("live");
  btn.disabled = true;
  btn.textContent = "Reviewing…";
  showAlert("Sending the note to the model. The claim and note go in; the answer key never does.", "info");
  try {
    const res = await api(`/api/demo/charts/${noteId}/review/live`, { method: "POST" });
    if (state.noteId !== noteId) return;
    hideAlert();
    state.review = res.review;
    state.raw = res.raw;
    state.selected = null;
    $("answer-card").classList.add("hidden");
    $("reveal").textContent = "Reveal answer key";
    renderReview();
    renderNote();
  } catch (e) {
    if (state.noteId !== noteId) return;
    showAlert(e.status === 429 ? e.message : `Live review failed: ${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "Run review live";
  }
}

// --- answer key --------------------------------------------------------------

async function toggleAnswer() {
  const card = $("answer-card");
  if (!card.classList.contains("hidden")) {
    card.classList.add("hidden");
    $("reveal").textContent = "Reveal answer key";
    clearScores();
    return;
  }
  const body = state.raw ? { review: state.raw } : {};
  const key = await api(`/api/demo/charts/${state.noteId}/answer-key`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  renderAnswer(key);
  card.classList.remove("hidden");
  $("reveal").textContent = "Hide answer key";
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function check(ok) {
  return ok ? `<span class="check yes">✓ right</span>` : `<span class="check no">✗ wrong</span>`;
}

function renderAnswer(key) {
  const s = state.review ? key.scoring : null;
  const issues = key.clean
    ? `<div class="issue none">No injected error: this chart is coded correctly.</div>`
    : key.issues.map((i) => `<div class="issue"><strong>${esc(i.type_label)}</strong>${i.code ? ` · ${esc(i.code)}${i.code_description ? ` (${esc(i.code_description)})` : ""}` : ""}${i.billed && i.expected ? ` · billed ${esc(i.billed)}, should be ${esc(i.expected)}` : ""}<div class="muted">${esc(i.description)}</div></div>`).join("");

  const gm = key.gold_mdm;
  let rows = `
    <span class="k">Gold E/M level</span><span><span class="code-pill">${esc(key.gold_em_level)}</span>${s ? ` &nbsp;agent said ${esc(state.review.em.agent)} ${check(s.level_correct)}` : ""}</span>
    <span class="k">Gold MDM</span><span>problems ${esc(gm.problems)} · data ${esc(gm.data)} · risk ${esc(gm.risk)}</span>`;
  if (s) {
    rows += `<span class="k">Verdict</span><span>${esc(state.review.verdict_text)} ${check(s.verdict_correct)}</span>`;
    if (s.missed.length) rows += `<span class="k">Missed</span><span>${s.missed.map(esc).join("; ")}</span>`;
  }
  $("answer").innerHTML = `
    <div class="section-title">Injected error</div>${issues}
    <div class="section-title">Gold label</div><div class="grid">${rows}</div>
    ${s ? "" : `<div class="caption">No review to score for this chart.</div>`}`;

  if (s) applyScores(s.findings);
}

const SCORE_TAG = {
  correct: ["good", "matches answer key"],
  false_positive: ["bad", "false positive"],
  ungrounded: ["neutral", "not counted"],
};

function applyScores(scores) {
  scores.forEach((sc, i) => {
    const el = document.querySelector(`[data-score="${i}"]`);
    if (!el) return;
    const [cls, text] = SCORE_TAG[sc] || ["neutral", sc];
    el.className = `tag ${cls}`;
    el.textContent = text;
  });
}

function clearScores() {
  document.querySelectorAll("[data-score]").forEach((el) => { el.className = "tag neutral hidden"; });
}

// --- eval tab ----------------------------------------------------------------

const pct = (x) => (x == null ? "–" : `${(x * 100).toFixed(0)}%`);
const EVAL_ROWS = [
  ["Flag precision", (m) => pct(m.flag_precision), "Of charts flagged, share that had a real error"],
  ["Flag recall", (m) => pct(m.flag_recall), "Of charts with an error, share flagged"],
  ["Flag F1", (m) => pct(m.flag_f1), ""],
  ["Clean charts flagged", (m) => `${m.clean_flagged} of ${m.clean_charts}`, "False alarms on correctly coded charts"],
  ["E/M level accuracy", (m) => `${pct(m.level_accuracy)} (${m.level_correct}/${m.level_total})`, "Agent's level equals the gold level"],
  ["ICD-10 precision", (m) => pct(m.icd_precision), ""],
  ["ICD-10 recall", (m) => pct(m.icd_recall), ""],
  ["Quotes grounded", (m) => pct(m.grounding_rate), "Evidence quotes found word for word in the note"],
  ["Tokens per chart", (m) => (m.tokens_per_chart == null ? "–" : Math.round(m.tokens_per_chart).toLocaleString()), ""],
  ["Latency p50", (m) => (m.latency_p50_s == null ? "–" : `${m.latency_p50_s.toFixed(1)} s`), ""],
  ["Cost per chart", (m) => (m.cost_per_chart_usd == null ? "–" : `$${m.cost_per_chart_usd.toFixed(4)}`), ""],
];

async function loadEvals() {
  const ev = await api("/api/demo/evals");
  const cols = ev.columns;
  if (!cols.length) {
    $("evals").innerHTML = `<div class="empty">No saved eval reports yet. Run an eval, e.g. <code>uv run python -m margin.evals.run --dataset stress --split dev</code>.</div>`;
    return;
  }
  const head = cols.map((c) => `<th>${esc(c.title)}<span class="sub">${esc(c.model)} · ${esc(c.prompt_version)}</span><span class="sub">${c.charts.scored} charts scored${c.charts.stale ? `, ${c.charts.stale} stale` : ""}</span></th>`).join("")
    + (ev.test_pending ? `<th>Held-out test<span class="sub">not run yet</span></th>` : "");
  const body = EVAL_ROWS.map(([name, fmt, hint], ri) => `<tr>
      <td class="metric">${esc(name)}${hint ? `<div class="muted">${esc(hint)}</div>` : ""}</td>
      ${cols.map((c) => `<td>${fmt(c.metrics)}</td>`).join("")}
      ${ev.test_pending ? (ri === 0 ? `<td class="pending" rowspan="${EVAL_ROWS.length}">Pending: scored once the prompt is final</td>` : "") : ""}
    </tr>`).join("");
  $("evals").innerHTML = `<table><thead><tr><th>Metric</th>${head}</tr></thead><tbody>${body}</tbody></table>
    <div class="evals-note">${esc(ev.note)} Stress dataset: synthetic notes with injected coding errors; gold labels follow the 2021 AMA E/M rules.</div>`;
}

// --- tabs and wiring ---------------------------------------------------------

function showTab(name) {
  document.querySelectorAll(".tab").forEach((t) => {
    const on = t.dataset.tab === name;
    t.classList.toggle("active", on);
    t.setAttribute("aria-selected", on);
  });
  $("tab-review").classList.toggle("hidden", name !== "review");
  $("tab-evals").classList.toggle("hidden", name !== "evals");
  if (name === "evals") loadEvals().catch((e) => { $("evals").innerHTML = `<div class="alert">${esc(e.message)}</div>`; });
}

function wire() {
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  $("filter").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    state.filter = b.dataset.filter;
    $("filter").querySelectorAll("button").forEach((x) => x.classList.toggle("active", x === b));
    renderPicker();
  }));
  $("chart-select").addEventListener("change", (e) => selectChart(e.target.value));
  $("prev").addEventListener("click", () => step(-1));
  $("next").addEventListener("click", () => step(1));
  $("live").addEventListener("click", runLive);
  $("reveal").addEventListener("click", () => toggleAnswer().catch((e) => showAlert(e.message)));
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "SELECT" || $("tab-review").classList.contains("hidden")) return;
    if (e.key === "ArrowLeft") step(-1);
    if (e.key === "ArrowRight") step(1);
  });
}

async function init() {
  wire();
  try {
    await loadInfo();
    state.charts = await api("/api/demo/charts");
    // Deep links for recording: #chart=syn-0030&finding=0&answer  or  #evals
    const h = new URLSearchParams(location.hash.slice(1));
    const start = h.get("chart");
    if (start && state.charts.some((c) => c.note_id === start)) {
      state.noteId = start;
      renderPicker();
      await selectChart(start);
      if (h.has("finding") && state.review) selectFinding(Number(h.get("finding")));
      if (h.has("answer")) await toggleAnswer();
    } else {
      renderPicker();
    }
    if (h.has("evals")) showTab("evals");
  } catch (e) {
    showAlert(`Couldn't load the demo: ${e.message}`);
  }
}

init();
