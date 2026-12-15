// Real demo data: stress dev charts and saved reviews exported from Margin's eval runs
// (backend: `uv run python -m margin.demo.export`). Shapes match the /api/demo endpoints,
// so the static file and the FastAPI toggle go through the same adapter. No model calls.
import demoExport from '../../demo/demo.json';

// --- raw shapes (as exported / served by /api/demo) ----------------------------------

type Code = { code: string; description: string | null };
export type RawFinding = {
  index: number; type: string; type_label: string; code: string | null; code_description: string | null;
  severity: string; explanation: string; evidence: string; grounding: 'grounded' | 'ungrounded' | 'not_applicable';
  span: [number, number] | null; counted: boolean;
};
export type RawReview = {
  source: string; verdict: 'pass' | 'flag'; verdict_text: string;
  em: { billed: string; agent: string; direction: string };
  mdm: { element: string; rating: string; meaning: string }[];
  findings: RawFinding[]; confidence: number | null;
  footer: { model: string; prompt_version: string; tokens_in: number; tokens_out: number; latency_s: number | null; cost_usd: number | null };
};
export type RawReviewResult = { available: true; review: RawReview } | { available: false; reason: string };
export type RawChart = {
  note_id: string; patient: { id: string; age: number; sex: string }; note_text: string;
  claim: { em_level: string; icd10: Code[] };
};
export type RawAnswerKey = {
  gold_em_level: string; gold_mdm: Record<string, string>; supported_icd10: Code[];
  issues: { type: string; type_label: string; code: string | null; code_description: string | null; billed: string | null; expected: string | null; description: string }[];
  clean: boolean;
  scoring?: { level_correct: boolean; verdict_correct: boolean; findings: string[]; missed: string[] };
};
export type RawListItem = { note_id: string; chief_complaint: string; age: number; sex: string };
export type RawEntry = RawListItem & { chart?: RawChart; review?: RawReviewResult; answer_key?: RawAnswerKey };

export type EvalColumn = {
  title: string; split: string; model: string; prompt_version: string; generated_at: string; complete: boolean;
  charts: { scored: number; selected: number; stale: number };
  by_issue_type: Record<string, { label: string; recall: number | null; gold: number; tp: number }>;
  metrics: {
    flag_precision: number | null; flag_recall: number | null; flag_f1: number | null; clean_flagged: number; clean_charts: number;
    level_accuracy: number | null; level_correct: number; level_total: number; icd_precision: number | null; icd_recall: number | null;
    grounding_rate: number | null; tokens_per_chart: number | null; latency_p50_s: number | null; cost_per_chart_usd: number | null;
  };
};
export type EvalSummary = {
  columns: EvalColumn[]; history: (EvalColumn & { change: { title?: string; detail?: string } })[];
  test_pending: boolean; note: string;
};
export type DemoExport = {
  dataset: string; split: string; disclaimer: string;
  run: { run_key: string; model: string; provider: string; prompt_version: string; prompt_fingerprint: string } | null;
  charts: RawEntry[]; evals: EvalSummary;
};

export const demo = demoExport as unknown as DemoExport;

// --- view model used by the review page ------------------------------------------------

export type Finding = {
  id: string; type: string; severity: 'High' | 'Medium' | 'Low'; message: string; quote: string;
  span: [number, number] | null; grounding: RawFinding['grounding']; counted: boolean;
};
export type NoteSection = { title: string; text: string; start: number };
export type Chart = {
  id: string; visit: string; patient: string; age: number; sex: string; date: string;
  billed: string; supported: string; diagnoses: { code: string; description: string }[];
  noteText: string; sections: NoteSection[];
  hasReview: boolean; reviewNote: string; loaded: boolean;
  flagged: boolean; findingCount: number; basedOn: number;
  mdm: { title: string; rating: string; reason: string }[];
  findings: Finding[];
  answer: string; goldLevel: string; answerLoaded: boolean;
  footer: { model: string; prompt: string; tokens: number; latency: number | null; cost: number | null } | null;
};

const RATING_ORDER = ['straightforward', 'low', 'moderate', 'high'];
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Split a note into its all-caps sections (SUBJECTIVE, OBJECTIVE, ...), keeping each text's offset. */
export function noteSections(note: string): NoteSection[] {
  const sections: NoteSection[] = [];
  const header = /^([A-Z][A-Z &]+)$/gm;
  const marks: { title: string; at: number; body: number }[] = [];
  let m: RegExpExecArray | null;
  while ((m = header.exec(note))) {
    const title = m[1] ?? '';
    if (title.startsWith('SYNTHETIC NOTE')) continue;
    marks.push({ title, at: m.index, body: m.index + title.length + 1 });
  }
  const push = (title: string, start: number, end: number) => {
    const raw = note.slice(start, end);
    const lead = raw.length - raw.trimStart().length;
    const text = raw.trim();
    if (text) sections.push({ title, text, start: start + lead });
  };
  push('Visit', 0, marks[0]?.at ?? note.length);
  marks.forEach((mk, i) => push(cap(mk.title.toLowerCase()), mk.body, marks[i + 1]?.at ?? note.length));
  return sections;
}

/** How many of the three MDM elements meet or exceed the level they set (the median). */
function elementsSupporting(ratings: string[]): number {
  const ranks = ratings.map((r) => RATING_ORDER.indexOf(r));
  const median = [...ranks].sort((a, b) => a - b)[1] ?? 0;
  return ranks.filter((r) => r >= median).length;
}

function answerText(key: RawAnswerKey, review: RawReview | null): string {
  const parts: string[] = [];
  if (key.clean) parts.push('No error injected. The billed claim is supported by the note.');
  else parts.push(...key.issues.map((i) => `Injected error: ${i.type_label}${i.code ? ` (${i.code}${i.code_description ? `, ${i.code_description}` : ''})` : ''}${i.billed && i.expected ? `: billed ${i.billed}, documentation supports ${i.expected}` : ''}.`));
  const s = key.scoring;
  if (!s || !review) {
    parts.push('There is no saved review of this chart to score.');
  } else {
    if (key.clean) parts.push(s.verdict_correct ? 'The agent correctly classified this chart as clean.' : 'The agent flagged it anyway.');
    else parts.push(s.missed.length ? `The agent missed: ${s.missed.join('; ')}.` : 'The agent caught it.');
    const fp = s.findings.filter((f) => f === 'false_positive').length;
    if (fp) parts.push(`${plural(fp, 'finding')} ${fp === 1 ? 'was a false positive' : 'were false positives'}.`);
    parts.push(`Agent's level ${review.em.agent}: ${s.level_correct ? 'correct' : 'wrong'}.`);
  }
  const g = key.gold_mdm;
  parts.push(`Gold MDM: problems ${g['problems']}, data ${g['data']}, risk ${g['risk']}.`);
  return parts.join(' ');
}

export function toChart(e: RawEntry): Chart {
  const review = e.review?.available ? e.review.review : null;
  const counted = review ? review.findings.filter((f) => f.counted).length : 0;
  const chart = e.chart;
  return {
    id: e.note_id,
    visit: e.chief_complaint,
    patient: `Patient ${chart?.patient.id ?? e.note_id.toUpperCase()}`,
    age: e.age,
    sex: e.sex,
    date: 'Synthetic record',
    billed: chart?.claim.em_level ?? review?.em.billed ?? '',
    supported: review?.em.agent ?? '',
    diagnoses: (chart?.claim.icd10 ?? []).map((c) => ({ code: c.code, description: c.description ?? 'Description not in catalog' })),
    noteText: chart?.note_text ?? '',
    sections: chart ? noteSections(chart.note_text) : [],
    loaded: Boolean(chart && e.review),
    hasReview: Boolean(review),
    reviewNote: e.review && !e.review.available ? e.review.reason : '',
    flagged: review?.verdict === 'flag',
    findingCount: counted,
    basedOn: review ? elementsSupporting(review.mdm.map((x) => x.rating)) : 0,
    mdm: (review?.mdm ?? []).map((x) => ({ title: cap(x.element), rating: cap(x.rating), reason: cap(x.meaning) + '.' })),
    findings: (review?.findings ?? []).map((f) => ({
      id: String(f.index),
      type: f.code ? `${f.type_label} · ${f.code}` : f.type_label,
      severity: cap(f.severity) as Finding['severity'],
      message: f.explanation,
      quote: f.evidence,
      span: f.span,
      grounding: f.grounding,
      counted: f.counted,
    })),
    answer: e.answer_key ? answerText(e.answer_key, review) : '',
    goldLevel: e.answer_key?.gold_em_level ?? '',
    answerLoaded: Boolean(e.answer_key),
    footer: review ? {
      model: review.footer.model, prompt: review.footer.prompt_version,
      tokens: review.footer.tokens_in + review.footer.tokens_out, latency: review.footer.latency_s, cost: review.footer.cost_usd,
    } : null,
  };
}

export const charts: Chart[] = demo.charts.map(toChart);

export function filterCharts(query: string, status: string, list: Chart[] = charts) {
  return list.filter((chart) => `${chart.id} ${chart.visit}`.toLowerCase().includes(query.toLowerCase()) && (status === 'flagged' ? chart.flagged : status === 'clean' ? chart.hasReview && !chart.flagged : true));
}

/** Whether a finding's quote was found in the note (the backend matches it word for word, ignoring spacing and typographic quotes). */
export function quoteExists(chart: Chart, quote: string) {
  const f = chart.findings.find((x) => x.quote === quote);
  return f ? f.span !== null : chart.noteText.includes(quote);
}

/** The part of a section covered by a finding's quote, as [before, highlighted, after], or null. */
export function highlightIn(section: NoteSection, span: [number, number] | null): [string, string, string] | null {
  if (!span) return null;
  const a = Math.max(span[0], section.start) - section.start;
  const b = Math.min(span[1], section.start + section.text.length) - section.start;
  if (a >= b) return null;
  return [section.text.slice(0, a), section.text.slice(a, b), section.text.slice(b)];
}
