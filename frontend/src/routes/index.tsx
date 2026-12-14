import { createFileRoute } from '@tanstack/react-router';
import { useEffect, useState } from 'react';
import { z } from 'zod';
import { Search, ChevronDown, ChevronRight, ArrowRight, FileText, CircleCheck, CircleAlert, Sparkles, ShieldCheck, Braces, Layers, Activity, RotateCcw, Quote, X, Clock3 } from 'lucide-react';
import { charts, filterCharts, quoteExists, type Chart, type Finding } from '../lib/demo-data';

export const Route = createFileRoute('/')({
  validateSearch: z.object({ q: z.string().optional(), status: z.string().optional(), chart: z.string().optional() }),
  head: () => ({ meta: [{ title: 'Review · Margin' }, { name: 'description', content: 'Evidence-led chart review with synthetic medical billing data.' }, { property: 'og:title', content: 'Review · Margin' }, { property: 'og:description', content: 'Evidence-led chart review with synthetic medical billing data.' }, { property: 'og:type', content: 'website' }, { name: 'twitter:card', content: 'summary' }] }),
  component: Index,
});

function Index() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const [finding, setFinding] = useState<string | null>('level');
  const [revealed, setRevealed] = useState(false);
  const [panelState, setPanelState] = useState('ready');
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);
  const chart = charts.find((item) => item.id === search.chart) ?? charts[0];
  if (!chart) return null;
  const filtered = filterCharts(search.q ?? '', search.status ?? 'all');
  const selected = chart.findings.find((item) => item.id === finding);
  function choose(item: Chart) { void navigate({ search: (prev) => ({ ...prev, chart: item.id }) }); setFinding(item.findings[0]?.id ?? null); setRevealed(false); setPanelState('ready'); }
  return <main>
    <div className="page-heading"><div><div className="eyebrow">THE REVIEW WORKSPACE</div><h1>Every claim. Backed by evidence.</h1><p>A second look at the note, before the claim goes out.</p></div><div className="dataset-pill"><span className="status-dot ok" />Demo dataset<span className="pill-divider" />8 charts</div></div>
    <div className="workspace">
      <aside className="chart-sidebar" aria-label="Chart list">
        <div className="sidebar-title"><h2>Charts <span>08</span></h2><span className="tiny-label">DEV SET</span></div>
        <div className="search-field"><Search size={15} /><input aria-label="Search charts" placeholder="Search charts…" value={search.q ?? ''} onChange={(e) => void navigate({ search: (prev) => ({ ...prev, q: e.target.value || undefined }) })} /><span>⌘ K</span></div>
        <div className="filter-tabs" aria-label="Filter charts">{['all', 'flagged', 'clean'].map((status) => <button key={status} className={(search.status ?? 'all') === status ? 'selected' : ''} onClick={() => void navigate({ search: (prev) => ({ ...prev, status }) })}>{status === 'all' ? 'All charts' : status === 'flagged' ? 'Flagged' : 'Clean'}</button>)}</div>
        <div className="chart-items">{filtered.map((item) => <button aria-label={`${item.id} ${item.visit}`} key={item.id} className={`chart-item ${item.id === chart.id ? 'selected' : ''}`} onClick={() => choose(item)}><div><span className="chart-id">{item.id}</span><span className={`status-dot ${item.findings.length ? 'flag' : 'ok'}`} /></div><span className="chart-visit">{item.visit}</span><span className="chart-detail">Established patient <span>·</span> Office visit</span></button>)}{filtered.length === 0 && <div className="no-charts"><Search size={22} /><h3>No charts found</h3><p>Try another ID or visit type.</p><button onClick={() => void navigate({ search: {} })}>Clear filters</button></div>}</div>
        <div className="sidebar-bottom"><ShieldCheck size={16} /><div>Built for a closer look.<span>All patient records are synthetic.</span></div></div>
      </aside>
      <section className="note-column" aria-label="Encounter note">
        <div className="column-bar"><div><FileText size={16} /><h2>Encounter note</h2></div><span className="tiny-label">SOURCE DOCUMENT</span></div>
        <div className="note-scroll"><article className="note-document"><div className="note-kicker">OUTPATIENT · ESTABLISHED PATIENT</div><h2>{chart.visit}</h2><div className="patient-meta"><span>{chart.patient} <span className="meta-separator">/</span> {chart.age} y/o</span><span>{chart.date}</span></div><div className="note-rule" />{chart.sections.map((section) => <section className="note-section" key={section.title}><h3>{section.title}</h3><p>{selected && section.text.includes(selected.quote) ? <>{section.text.split(selected.quote)[0]}<mark data-testid="evidence-highlight">{selected.quote}</mark>{section.text.split(selected.quote)[1]}</> : section.text}</p></section>)}<div className="note-signature"><span>Electronically signed</span><p>Demo clinician, MD <span>·</span> {chart.date}</p></div></article></div>
        <div className="note-footer"><span><span className="status-dot ok" />Original note · Read only</span><span>{selected ? <><span className="highlight-swatch" />Evidence highlighted</> : 'Select a finding to locate its evidence'}</span></div>
      </section>
      <section className="review-column" aria-label="Review panel">
        <div className="column-bar"><div><Sparkles size={16} /><h2>Agent review</h2></div><span className="complete-badge"><span className={`status-dot ${panelState === 'ready' ? 'ok' : 'flag'}`} />{panelState === 'ready' ? 'Complete' : 'Preview state'}</span></div>
        <div className="review-scroll">{panelState !== 'ready' ? <div className="panel-state">{panelState === 'loading' ? <><div className="loading-ring" /><h3>Reviewing the encounter</h3><p>Reading the note and checking claim support.</p><div className="skeleton" /><div className="skeleton short" /></> : panelState === 'error' ? <><CircleAlert size={30} /><h3>Review couldn’t be completed</h3><p>The demo review is unavailable. No claim has been changed.</p></> : <><FileText size={30} /><h3>Ready when you are</h3><p>Select a chart to explore its review and supporting evidence.</p></>}<button className="outline-button" onClick={() => setPanelState('ready')}><RotateCcw size={14} />{panelState === 'error' ? 'Try again' : 'Return to review'}</button></div> : <>
          <div className="claim-section"><div className="section-label">BILLED CLAIM <span>{chart.id}</span></div><div className="billed-code"><span>{chart.billed}</span><div>Office / outpatient visit<small>Established patient · Level {chart.billed.slice(-1)}</small></div></div><div className="diagnoses">{chart.diagnoses.map((diagnosis) => <div key={diagnosis.code}><code>{diagnosis.code}</code><span>{diagnosis.description}</span></div>)}</div></div>
          <div className={`verdict ${chart.findings.length ? 'flagged' : 'clean'}`}>{chart.findings.length ? <CircleAlert size={19} /> : <CircleCheck size={19} />}<div><strong>{chart.findings.length ? 'Flagged for review' : 'Looks correct'}</strong><span>{chart.findings.length ? `${chart.findings.length} findings need your attention` : 'The claim is supported by the note'}</span></div>{chart.findings.length > 0 && <span className="count-badge">{chart.findings.length}</span>}</div>
          <div className="level-section"><div className="section-label">E/M LEVEL COMPARISON <span className={chart.billed === chart.supported ? 'match-label' : 'mismatch-label'}>{chart.billed === chart.supported ? 'Match' : 'Mismatch'}</span></div><div className="level-comparison"><div><span>Billed level</span><strong>{chart.billed}<small>Level {chart.billed.slice(-1)}</small></strong></div><ArrowRight size={18} /><div><span>Supported level</span><strong className="supported-code">{chart.supported}<small>Level {chart.supported.slice(-1)}</small></strong></div></div><p>Based on 2 of 3 medical decision-making elements.</p></div>
          <div className="mdm-section"><div className="section-label">MEDICAL DECISION-MAKING <span>MDM</span></div><div className="mdm-cards">{chart.mdm.map((item, index) => <div className="mdm-card" key={item.title}><div className="mdm-top">{index === 0 ? <Layers size={14} /> : index === 1 ? <Braces size={14} /> : <Activity size={14} />}<strong>{item.title}</strong><span className={`rating ${item.rating.toLowerCase()}`}>{item.rating}</span></div><p>{item.reason}</p></div>)}</div></div>
          <div className="findings-section"><div className="section-label">FINDINGS <span className="finding-total">{chart.findings.length.toString().padStart(2, '0')}</span></div><p className="findings-hint">Select a finding to see the evidence in the note.</p>{chart.findings.map((item, index) => <FindingCard key={item.id} finding={item} index={index} chart={chart} selected={finding === item.id} onSelect={() => setFinding(finding === item.id ? null : item.id)} />)}{chart.findings.length === 0 && <div className="clean-findings"><CircleCheck size={17} /><span>No unsupported elements found.</span></div>}</div>
          <div className="answer-section"><button className="answer-button" aria-expanded={revealed} onClick={() => setRevealed(!revealed)}><span><ShieldCheck size={15} />{revealed ? 'Hide answer key' : 'Reveal answer key'}</span>{revealed ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button>{revealed && <div className="answer-key"><span className="tiny-label">SYNTHETIC GROUND TRUTH</span><p>{chart.answer}</p><strong>Correct level: {chart.supported}</strong></div>}<p>Compare the agent’s review with the ground truth.</p></div>
          <div className="model-footer"><span>GPT-4.1 <span>·</span> prompt v0.3</span><span>1,284 tokens <span>·</span> 1.8s <span>·</span> $0.004</span></div>
        </>}</div>
        <div className="state-picker"><Clock3 size={12} /><label htmlFor="demo-state">Preview state</label><select id="demo-state" value={panelState} onChange={(e) => setPanelState(e.target.value)}>{['ready', 'empty', 'loading', 'error'].map((state) => <option key={state} value={state}>{state.charAt(0).toUpperCase() + state.slice(1)}</option>)}</select>{hydrated && <span data-testid="interactive-ready" className="interactive-indicator" />}</div>
      </section>
    </div>
  </main>;
}

function FindingCard({ finding, chart, selected, onSelect, index }: { finding: Finding; chart: Chart; selected: boolean; onSelect: () => void; index: number }) {
  return <button className={`finding-card ${selected ? 'selected' : ''}`} aria-label={`Finding ${index + 1}: ${finding.type}`} aria-pressed={selected} onClick={onSelect}><div className="finding-top"><span className="finding-type">{finding.type}</span><span className={`severity ${finding.severity.toLowerCase()}`}><span className="status-dot" />{finding.severity}</span></div><p>{finding.message}</p><blockquote><Quote size={12} /><span>“{finding.quote}”</span></blockquote>{!quoteExists(chart, finding.quote) && <span className="quote-missing"><X size={11} />Quote not found</span>}<div className="finding-bottom"><span>{selected ? 'Evidence shown in note' : 'Locate evidence'}</span><ArrowRight size={12} /></div></button>;
}
