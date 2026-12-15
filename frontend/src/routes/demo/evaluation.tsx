import { createFileRoute } from '@tanstack/react-router';
import { ArrowUpRight, ArrowDownRight, FlaskConical, CircleCheck, GitCompareArrows, ArrowRight, Info } from 'lucide-react';
import type { EvalColumn } from '../../lib/demo-data';
import { useEvals } from '../../lib/data-source';

export const Route = createFileRoute('/demo/evaluation')({
  head: () => ({ meta: [{ title: 'Evaluation · Margin' }, { name: 'description', content: 'Synthetic benchmark results and version comparisons for Margin.' }, { property: 'og:title', content: 'Evaluation · Margin' }, { property: 'og:description', content: 'Synthetic benchmark results and version comparisons for Margin.' }, { property: 'og:type', content: 'website' }, { name: 'twitter:card', content: 'summary' }] }),
  component: Evaluation,
});

type M = EvalColumn['metrics'];
const pct = (x: number | null) => (x == null ? '–' : `${(x * 100).toFixed(1)}%`);
const usd = (x: number | null) => (x == null ? '–' : `$${x.toFixed(4)}`);
const secs = (x: number | null) => (x == null ? '–' : `${x.toFixed(1)}s`);
const pp = (a: number | null, b: number | null) => (a == null || b == null ? null : (a - b) * 100);
const short = (v: string) => v.replace(/^agent-/, '');
const signed = (x: number, unit: string) => `${x > 0 ? '+' : x < 0 ? '−' : '±'}${Math.abs(x).toFixed(1)}${unit}`;

const ROWS: [string, (m: M) => string][] = [
  ['Flag precision', (m) => pct(m.flag_precision)],
  ['Flag recall', (m) => pct(m.flag_recall)],
  ['E/M level accuracy', (m) => pct(m.level_accuracy)],
  ['Clean charts flagged', (m) => `${m.clean_flagged} of ${m.clean_charts}`],
  ['Cost per chart', (m) => usd(m.cost_per_chart_usd)],
  ['Median latency', (m) => secs(m.latency_p50_s)],
];

function Evaluation() {
  const { evals, error } = useEvals();
  if (!evals) return <main className="evaluation-page"><div className="evaluation-content"><div className="table-note"><Info size={13} />{error ?? 'Loading eval results…'}</div></div></main>;
  const baseline = evals.columns.find((c) => c.title.startsWith('Baseline'));
  const best = evals.columns.find((c) => c.title === 'Current best (dev)');
  const test = evals.columns.find((c) => c.split === 'test');
  const lead = best ?? baseline;
  const b = baseline?.metrics, c = lead?.metrics;
  const change = (key: 'flag_precision' | 'flag_recall' | 'level_accuracy') => { const d = best && b && c ? pp(c[key], b[key]) : null; return d == null ? null : signed(d, ' pp'); };
  const costChange = best && b?.cost_per_chart_usd && c?.cost_per_chart_usd ? signed(((c.cost_per_chart_usd - b.cost_per_chart_usd) / b.cost_per_chart_usd) * 100, '%') : null;
  const metrics = c ? [
    { label: 'Flag precision', value: c.flag_precision == null ? '–' : (c.flag_precision * 100).toFixed(1), unit: '%', change: change('flag_precision'), detail: 'Flagged charts that contain an error' },
    { label: 'Flag recall', value: c.flag_recall == null ? '–' : (c.flag_recall * 100).toFixed(1), unit: '%', change: change('flag_recall'), detail: 'Charts with an injected error that were flagged' },
    { label: 'E/M level accuracy', value: c.level_accuracy == null ? '–' : (c.level_accuracy * 100).toFixed(1), unit: '%', change: change('level_accuracy'), detail: `Exact match with the correct level (${c.level_correct} of ${c.level_total})` },
    { label: 'Cost per chart', value: usd(c.cost_per_chart_usd), unit: '', change: costChange, detail: 'Mean model cost per encounter' },
  ] : [];
  const cols: { col: EvalColumn | undefined; name: string; best?: boolean; pending?: boolean }[] = [
    { col: baseline, name: 'Baseline' }, { col: best, name: 'Current best', best: true }, { col: test, name: 'Held-out test', pending: !test },
  ];
  const types = Object.entries(lead?.by_issue_type ?? {});
  const stale = Math.max(0, ...evals.columns.map((x) => x.charts.stale));
  return <main className="evaluation-page"><div className="page-heading"><div><div className="eyebrow">MEASURED, NOT ASSUMED</div><h1>A clearer picture of performance.</h1><p>Version-by-version results against a labeled, synthetic benchmark.</p></div><div className="dataset-pill"><FlaskConical size={15} />{test ? 'Held-out test' : 'Dev set'}<span className="pill-divider" />{(test ?? lead)?.charts.selected ?? 0} charts</div></div>
    <div className="evaluation-content"><div className="eval-context"><span><span className="status-dot ok" />CURRENT BEST <strong>{lead ? `${lead.model} · prompt ${short(lead.prompt_version)}` : 'No saved run'}</strong></span><span>{test ? 'Held-out test results' : 'Dev set results'} · Synthetic data</span></div>
    <div className="metric-grid">{metrics.map((metric) => <section className="metric-card" key={metric.label}><h2>{metric.label}<Info size={13} /></h2><div className="metric-value">{metric.value}<span>{metric.unit}</span></div><div className="metric-change">{metric.change?.startsWith('−') ? <ArrowDownRight size={13} /> : <ArrowUpRight size={13} />}{metric.change ?? '–'}<span>vs. baseline</span></div><p>{metric.detail}</p></section>)}</div>
    <section className="evaluation-card comparison-card"><div className="eval-card-heading"><div><h2><GitCompareArrows size={18} />Small changes. Measurable progress.</h2><p>Development comparisons and one untouched test set.</p></div><span className="quiet-badge">EXACT-MATCH SCORING</span></div><div className="table-scroll"><table><thead><tr><th>METRIC</th>{cols.map(({ col, name, best: isBest, pending }) => <th key={name} className={isBest ? 'best-column' : ''}><span>{name}{isBest && <> <i>BEST</i></>}</span><small>{col ? `${col.model} · prompt ${short(col.prompt_version)}` : pending && lead ? `${lead.model} · prompt ${short(lead.prompt_version)}` : '–'}</small><em>{col ? `${col.split === 'test' ? 'Test' : 'Dev'} set · n = ${col.charts.scored}` : pending ? 'Test set · not run yet' : '–'}</em></th>)}</tr></thead><tbody>{ROWS.map(([label, fmt]) => <tr key={label}><th scope="row">{label}</th>{cols.map(({ col, name, best: isBest, pending }) => <td key={name} className={isBest ? 'best-column' : ''}>{col ? fmt(col.metrics) : pending ? 'Pending' : '–'}</td>)}</tr>)}</tbody></table></div><div className="table-note"><Info size={13} />Scored from saved eval runs against the frozen labels.{stale ? ` ${stale} dev charts per run predate a label fix and are not scored.` : ''} {evals.test_pending ? 'The held-out test set is scored once a prompt is final.' : ''}</div></section>
    <div className="eval-bottom-grid"><section className="evaluation-card recall-card"><div className="eval-card-heading"><div><h2>Where the agent catches errors</h2><p>Recall by error type on the dev set (n = charts with that error).</p></div></div><div className="chart-legend"><span className="legend-dot baseline" />Baseline<span className="legend-dot current" />Current best</div>{types.map(([type, t]) => { const base = baseline?.by_issue_type[type]?.recall ?? 0; const cur = t.recall ?? 0; return <div className="recall-row" key={type}><div className="recall-label">{t.label} · n = {t.gold}<strong>{Math.round(cur * 100)}%</strong></div><div className="recall-bars"><div className="recall-bar baseline" style={{ width: `${base * 100}%` }} /><div className="recall-bar current" style={{ width: `${cur * 100}%` }} /></div></div>; })}<div className="chart-axis"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div></section>
    <section className="evaluation-card changes-card"><div className="eval-card-heading"><div><h2>What changed along the way</h2><p>Same model. More precise instructions.</p></div></div>{evals.history.map((h, i) => { const prev = evals.history[i - 1]; const lvl = prev ? pp(h.metrics.level_accuracy, prev.metrics.level_accuracy) : null; const prec = prev ? pp(h.metrics.flag_precision, prev.metrics.flag_precision) : null; return <div className="version-change" key={h.prompt_version}><span className="version-number">{String(i + 1).padStart(2, '0')}</span><div><div className="version-heading">{h.change.title ?? h.prompt_version}<span>{prev ? <>{short(prev.prompt_version)} <ArrowRight size={11} /> {short(h.prompt_version)}</> : short(h.prompt_version)}</span></div><p>{h.change.detail}</p><span className="effect"><CircleCheck size={12} />{!h.complete ? `Dev run in progress: ${h.charts.scored} of ${h.charts.selected} charts scored` : !prev ? `Baseline: flag precision ${pct(h.metrics.flag_precision)}, level accuracy ${pct(h.metrics.level_accuracy)}` : `E/M accuracy ${signed(lvl ?? 0, ' pp')}, flag precision ${signed(prec ?? 0, ' pp')}`}</span></div></div>; })}</section></div>
    <div className="test-set-note"><FlaskConical size={19} /><div><strong>One test run. No tuning on the answers.</strong><p>{evals.test_pending ? 'The held-out test set stays untouched during prompt work. It is run once, after the best prompt is chosen on the development set.' : 'The held-out test set was run once after selecting the best prompt on the development set.'}</p></div><span>REPRODUCIBILITY FIRST</span></div><footer className="evaluation-footer">Synthetic charts. Metrics from saved eval runs. A demonstration of the evaluation workflow, not a claim of clinical performance.</footer></div>
  </main>;
}
