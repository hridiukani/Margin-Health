import { createFileRoute } from '@tanstack/react-router';
import { useEffect, useState } from 'react';
import { z } from 'zod';
import { Search, ChevronDown, ChevronRight, ArrowRight, FileText, CircleCheck, CircleAlert, Sparkles, ShieldCheck, Braces, Layers, Activity, RotateCcw, Quote, X, Clock3, Database } from 'lucide-react';
import { filterCharts, highlightIn, quoteExists, type Chart, type Finding } from '../../lib/demo-data';
import { setSource, useChart, useCharts, useSource, type Source } from '../../lib/data-source';

export const Route = createFileRoute('/demo/')({
  validateSearch: z.object({ q: z.string().optional(), status: z.string().optional(), chart: z.string().optional() }),
  head: () => ({ meta: [{ title: 'Review · Margin' }, { name: 'description', content: 'Evidence-led chart review with synthetic medical billing data.' }, { property: 'og:title', content: 'Review · Margin' }, { property: 'og:description', content: 'Evidence-led chart review with synthetic medical billing data.' }, { property: 'og:type', content: 'website' }, { name: 'twitter:card', content: 'summary' }] }),
  component: Index,
});

const firstFinding = (chart: Chart | undefined) => (chart?.findings.find((f) => f.span) ?? chart?.findings[0])?.id ?? null;

function Index() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const source = useSource();
  const { charts, error: listError } = useCharts();
  const item = charts.find((c) => c.id === search.chart) ?? charts[0];
  const [revealed, setRevealed] = useState(false);
  const { chart, error } = useChart(item, revealed);
  const [finding, setFinding] = useState<string | null>(() => firstFinding(item));
  const [panelState, setPanelState] = useState('ready');
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);
  // A chart loaded from the API arrives after the first render: select its first finding then.
  useEffect(() => { if (chart?.loaded && finding === null) setFinding(firstFinding(chart)); }, [chart?.id, chart?.loaded]);
  // Bring the highlighted quote into view inside the note pane (not the page).
  useEffect(() => {
    const mark = document.querySelector('[data-testid="evidence-highlight"]');
    const box = mark?.closest('.note-scroll');
    if (!mark || !box) return;
    const m = mark.getBoundingClientRect(), b = box.getBoundingClientRect();
    box.scrollBy({ top: m.top - b.top - (b.height - m.height) / 2, behavior: 'smooth' });
  }, [finding, chart?.id, chart?.loaded]);
  // Keep the selected chart visible in the sidebar list (e.g. after opening ?chart=syn-0030).
  useEffect(() => {
    const el = document.querySelector('.chart-item.selected');
    const box = el?.closest('.chart-items');
    if (!el || !box) return;
    const e = el.getBoundingClientRect(), b = box.getBoundingClientRect();
    if (e.top < b.top || e.bottom > b.bottom) box.scrollBy({ top: e.top - b.top - 8 });
  }, [item?.id, charts.length]);
  const filtered = filterCharts(search.q ?? '', search.status ?? 'all', charts);
  const selected = chart?.findings.find((f) => f.id === finding);
  function choose(next: Chart) { void navigate({ search: (prev) => ({ ...prev, chart: next.id }) }); setFinding(firstFinding(next)); setRevealed(false); setPanelState('ready'); }
  const state = !chart ? (listError ? 'error' : 'loading') : error ? 'error' : !chart.loaded ? 'loading' : panelState;
  const count = charts.length.toString().padStart(2, '0');
  return <main>
    <div className="page-heading"><div><div className="eyebrow">THE REVIEW WORKSPACE</div><h1>Every claim. Backed by evidence.</h1><p>A second look at the note, before the claim goes out.</p></div><div className="dataset-pill"><span className="status-dot ok" />Stress dataset<span className="pill-divider" />{charts.length} charts</div></div>
    <div className="workspace">
      <aside className="chart-sidebar" aria-label="Chart list">
        <div className="sidebar-title"><h2>Charts <span>{count}</span></h2><span className="tiny-label">DEV SET</span></div>
        <div className="search-field"><Search size={15} /><input aria-label="Search charts" placeholder="Search charts…" value={search.q ?? ''} onChange={(e) => void navigate({ search: (prev) => ({ ...prev, q: e.target.value || undefined }) })} /><span>⌘ K</span></div>
        <div className="filter-tabs" aria-label="Filter charts">{['all', 'flagged', 'clean'].map((status) => <button key={status} className={(search.status ?? 'all') === status ? 'selected' : ''} onClick={() => void navigate({ search: (prev) => ({ ...prev, status }) })}>{status === 'all' ? 'All charts' : status === 'flagged' ? 'Flagged' : 'Clean'}</button>)}</div>
        <div className="chart-items">{filtered.map((c) => <button aria-label={`${c.id} ${c.visit}`} key={c.id} className={`chart-item ${c.id === item?.id ? 'selected' : ''}`} onClick={() => choose(c)}><div><span className="chart-id">{c.id}</span>{c.hasReview && <span className={`status-dot ${c.flagged ? 'flag' : 'ok'}`} />}</div><span className="chart-visit">{c.visit}</span><span className="chart-detail">Established patient <span>·</span> Office visit</span></button>)}{filtered.length === 0 && <div className="no-charts"><Search size={22} /><h3>No charts found</h3><p>Try another ID or visit type.</p><button onClick={() => void navigate({ search: {} })}>Clear filters</button></div>}</div>
        <div className="sidebar-bottom"><ShieldCheck size={16} /><div>Built for a closer look.<span>All patient records are synthetic.</span></div></div>
      </aside>
      <section className="note-column" aria-label="Encounter note">
        <div className="column-bar"><div><FileText size={16} /><h2>Encounter note</h2></div><span className="tiny-label">SOURCE DOCUMENT</span></div>
        <div className="note-scroll">{chart && <article className="note-document"><div className="note-kicker">OUTPATIENT · ESTABLISHED PATIENT</div><h2>{chart.visit}</h2><div className="patient-meta"><span>{chart.patient} <span className="meta-separator">/</span> {chart.age} y/o {chart.sex}</span><span>{chart.date}</span></div><div className="note-rule" />{chart.sections.map((section) => { const hl = highlightIn(section, selected?.span ?? null); return <section className="note-section" key={section.start}><h3>{section.title}</h3><p>{hl ? <>{hl[0]}<mark data-testid="evidence-highlight">{hl[1]}</mark>{hl[2]}</> : section.text}</p></section>; })}<div className="note-signature"><span>Synthetic note</span><p>Demo clinician, MD <span>·</span> {chart.date}</p></div></article>}</div>
        <div className="note-footer"><span><span className="status-dot ok" />Original note · Read only</span><span>{selected?.span ? <><span className="highlight-swatch" />Evidence highlighted</> : selected && selected.quote ? 'Quote not found in the note' : 'Select a finding to locate its evidence'}</span></div>
      </section>
      <section className="review-column" aria-label="Review panel">
        <div className="column-bar"><div><Sparkles size={16} /><h2>Agent review</h2></div><span className="complete-badge"><span className={`status-dot ${state === 'ready' && chart?.hasReview ? 'ok' : 'flag'}`} />{state !== 'ready' ? 'Preview state' : chart?.hasReview ? 'Complete' : 'No saved review'}</span></div>
        <div className="review-scroll">{state !== 'ready' || !chart ? <div className="panel-state">{state === 'loading' ? <><div className="loading-ring" /><h3>Reviewing the encounter</h3><p>Reading the note and checking claim support.</p><div className="skeleton" /><div className="skeleton short" /></> : state === 'error' ? <><CircleAlert size={30} /><h3>Review couldn’t be completed</h3><p>{error ?? listError ?? 'The demo review is unavailable. No claim has been changed.'}</p></> : <><FileText size={30} /><h3>Ready when you are</h3><p>Select a chart to explore its review and supporting evidence.</p></>}<button className="outline-button" onClick={() => { setPanelState('ready'); if (state === 'error' && source === 'api') setSource('static'); }}><RotateCcw size={14} />{state === 'error' ? (source === 'api' ? 'Use saved export' : 'Try again') : 'Return to review'}</button></div> : <>
          <div className="claim-section"><div className="section-label">BILLED CLAIM <span>{chart.id}</span></div><div className="billed-code"><span>{chart.billed}</span><div>Office / outpatient visit<small>Established patient · Level {chart.billed.slice(-1)}</small></div></div><div className="diagnoses">{chart.diagnoses.map((diagnosis) => <div key={diagnosis.code}><code>{diagnosis.code}</code><span>{diagnosis.description}</span></div>)}</div></div>
          {chart.hasReview ? <>
          <div className={`verdict ${chart.flagged ? 'flagged' : 'clean'}`}>{chart.flagged ? <CircleAlert size={19} /> : <CircleCheck size={19} />}<div><strong>{chart.flagged ? 'Flagged for review' : 'Looks correct'}</strong><span>{chart.flagged ? `${chart.findingCount} ${chart.findingCount === 1 ? 'finding needs' : 'findings need'} your attention` : 'The claim is supported by the note'}</span></div>{chart.flagged && <span className="count-badge">{chart.findingCount}</span>}</div>
          <div className="level-section"><div className="section-label">E/M LEVEL COMPARISON <span className={chart.billed === chart.supported ? 'match-label' : 'mismatch-label'}>{chart.billed === chart.supported ? 'Match' : 'Mismatch'}</span></div><div className="level-comparison"><div><span>Billed level</span><strong>{chart.billed}<small>Level {chart.billed.slice(-1)}</small></strong></div><ArrowRight size={18} /><div><span>Supported level</span><strong className="supported-code">{chart.supported}<small>Level {chart.supported.slice(-1)}</small></strong></div></div><p>Based on {chart.basedOn} of 3 medical decision-making elements.</p></div>
          <div className="mdm-section"><div className="section-label">MEDICAL DECISION-MAKING <span>MDM</span></div><div className="mdm-cards">{chart.mdm.map((m, index) => <div className="mdm-card" key={m.title}><div className="mdm-top">{index === 0 ? <Layers size={14} /> : index === 1 ? <Braces size={14} /> : <Activity size={14} />}<strong>{m.title}</strong><span className={`rating ${m.rating.toLowerCase()}`}>{m.rating}</span></div><p>{m.reason}</p></div>)}</div></div>
          <div className="findings-section"><div className="section-label">FINDINGS <span className="finding-total">{chart.findings.length.toString().padStart(2, '0')}</span></div><p className="findings-hint">Select a finding to see the evidence in the note.</p>{chart.findings.map((f, index) => <FindingCard key={f.id} finding={f} index={index} chart={chart} selected={finding === f.id} onSelect={() => setFinding(finding === f.id ? null : f.id)} />)}{chart.findings.length === 0 && <div className="clean-findings"><CircleCheck size={17} /><span>No unsupported elements found.</span></div>}</div>
          </> : <div className="panel-state"><FileText size={30} /><h3>No saved review for this chart</h3><p>{chart.reviewNote}</p></div>}
          <div className="answer-section"><button className="answer-button" aria-expanded={revealed} onClick={() => setRevealed(!revealed)}><span><ShieldCheck size={15} />{revealed ? 'Hide answer key' : 'Reveal answer key'}</span>{revealed ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button>{revealed && <div className="answer-key"><span className="tiny-label">SYNTHETIC GROUND TRUTH</span>{chart.answerLoaded ? <><p>{chart.answer}</p><strong>Correct level: {chart.goldLevel}</strong></> : <p>Loading the answer key…</p>}</div>}<p>Compare the agent’s review with the ground truth.</p></div>
          {chart.footer && <div className="model-footer"><span>{chart.footer.model} <span>·</span> prompt {chart.footer.prompt}</span><span>{chart.footer.tokens.toLocaleString('en-US')} tokens <span>·</span> {chart.footer.latency != null ? `${chart.footer.latency.toFixed(1)}s` : 'latency n/a'} <span>·</span> {chart.footer.cost != null ? `$${chart.footer.cost.toFixed(4)}` : 'cost n/a'}</span></div>}
        </>}</div>
        <div className="state-picker"><Database size={12} /><label htmlFor="data-source">Data</label><select id="data-source" style={{ marginLeft: 0 }} value={source} onChange={(e) => { setSource(e.target.value as Source); setPanelState('ready'); }}><option value="static">Saved export</option><option value="api">FastAPI</option></select><Clock3 size={12} style={{ marginLeft: 'auto' }} /><label htmlFor="demo-state">Preview state</label><select id="demo-state" value={panelState} onChange={(e) => setPanelState(e.target.value)}>{['ready', 'empty', 'loading', 'error'].map((s) => <option key={s} value={s}>{s.charAt(0).toUpperCase() + s.slice(1)}</option>)}</select>{hydrated && <span data-testid="interactive-ready" className="interactive-indicator" />}</div>
      </section>
    </div>
  </main>;
}

function FindingCard({ finding, chart, selected, onSelect, index }: { finding: Finding; chart: Chart; selected: boolean; onSelect: () => void; index: number }) {
  const found = finding.quote ? quoteExists(chart, finding.quote) : false;
  return <button className={`finding-card ${selected ? 'selected' : ''}`} aria-label={`Finding ${index + 1}: ${finding.type}`} aria-pressed={selected} onClick={onSelect}><div className="finding-top"><span className="finding-type">{finding.type}</span><span className={`severity ${finding.severity.toLowerCase()}`}><span className="status-dot" />{finding.severity}</span></div><p>{finding.message}</p>{finding.quote && <blockquote><Quote size={12} /><span>“{finding.quote}”</span></blockquote>}{finding.quote && !found && <span className="quote-missing"><X size={11} />Quote not found{finding.counted ? '' : ' · not counted'}</span>}<div className="finding-bottom"><span>{!finding.quote ? 'No quote needed: the finding is about what the note lacks' : !found ? 'Not in the note word for word' : selected ? 'Evidence shown in note' : 'Locate evidence'}</span><ArrowRight size={12} /></div></button>;
}
