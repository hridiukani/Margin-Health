import { describe, expect, it } from 'vitest';
import { charts, demo, filterCharts, highlightIn, noteSections, quoteExists, toChart, type RawEntry } from '../lib/demo-data';

describe('Exported demo data', () => {
  it('holds the 30 stress dev charts from a saved run, without prompt text', () => {
    expect(demo.split).toBe('dev');
    expect(charts).toHaveLength(30);
    expect(charts.every((c) => c.id.startsWith('syn-'))).toBe(true);
    expect(JSON.stringify(demo)).not.toContain('system_prompt');
  });

  it('filters flagged and clean charts by the agent verdict', () => {
    const flagged = filterCharts('', 'flagged');
    const clean = filterCharts('', 'clean');
    expect(flagged.length).toBeGreaterThan(0);
    expect(flagged.every((c) => c.flagged)).toBe(true);
    expect(clean.every((c) => c.hasReview && !c.flagged)).toBe(true);
    expect(flagged.length + clean.length).toBe(charts.filter((c) => c.hasReview).length);
  });

  it('searches chart IDs and visit names case-insensitively', () => {
    expect(filterCharts('SYN-0030', 'all').map((c) => c.id)).toEqual(['syn-0030']);
    expect(filterCharts('cough', 'all').some((c) => c.id === 'syn-0030')).toBe(true);
  });

  it('highlights a grounded quote at its exact place in the note', () => {
    const chart = charts.find((c) => c.findings.some((f) => f.span))!;
    const f = chart.findings.find((x) => x.span)!;
    expect(quoteExists(chart, f.quote)).toBe(true);
    const parts = chart.sections.map((s) => highlightIn(s, f.span)).filter((p) => p !== null);
    expect(parts).toHaveLength(1); // a quote sits inside one section
    expect(parts[0]![1]).toBe(chart.noteText.slice(f.span![0], f.span![1]));
  });

  it('charts without a current saved review say why', () => {
    const missing = charts.filter((c) => !c.hasReview);
    expect(missing.every((c) => c.reviewNote.length > 0)).toBe(true);
  });
});

describe('Adapter', () => {
  const note = 'SYNTHETIC NOTE - NOT REAL PATIENT DATA\nPatient ID: SYN-9999\n\nSUBJECTIVE\nChief complaint: Cough.\n\nASSESSMENT AND PLAN\n1. Cough, stable.\n';

  it('splits a note into sections that keep their offsets', () => {
    const sections = noteSections(note);
    expect(sections.map((s) => s.title)).toEqual(['Visit', 'Subjective', 'Assessment and plan']);
    for (const s of sections) expect(note.slice(s.start, s.start + s.text.length)).toBe(s.text);
  });

  it('marks a quote that is not in the note and does not count it', () => {
    const entry: RawEntry = {
      note_id: 'syn-9999', chief_complaint: 'Cough', age: 40, sex: 'female',
      chart: { note_id: 'syn-9999', patient: { id: 'SYN-9999', age: 40, sex: 'female' }, note_text: note, claim: { em_level: '99213', icd10: [{ code: 'R05.9', description: 'Cough, unspecified' }] } },
      review: { available: true, review: {
        source: 'saved', verdict: 'pass', verdict_text: 'Looks correct', confidence: 0.9,
        em: { billed: '99213', agent: '99213', direction: 'same' },
        mdm: [{ element: 'problems', rating: 'low', meaning: 'x' }, { element: 'data', rating: 'straightforward', meaning: 'y' }, { element: 'risk', rating: 'low', meaning: 'z' }],
        findings: [{ index: 0, type: 'unsupported_diagnosis', type_label: 'Diagnosis not supported by the note', code: 'R05.9', code_description: null, severity: 'medium', explanation: 'why', evidence: 'Outside records were reviewed.', grounding: 'ungrounded', span: null, counted: false }],
        footer: { model: 'qwen/qwen3.8-27b', prompt_version: 'agent-v3a', tokens_in: 1000, tokens_out: 200, latency_s: 1.2, cost_usd: 0.0016 },
      } },
    };
    const chart = toChart(entry);
    expect(quoteExists(chart, 'Outside records were reviewed.')).toBe(false);
    expect(chart.findingCount).toBe(0);
    expect(chart.flagged).toBe(false);
    expect(chart.basedOn).toBe(2);
    expect(chart.footer?.tokens).toBe(1200);
  });
});
