import { describe, expect, it } from 'vitest';
import { charts, filterCharts, quoteExists } from '../lib/demo-data';

describe('Synthetic review rules', () => {
  it('filters flagged charts by presence of findings', () => { const result = filterCharts('', 'flagged'); expect(result).toHaveLength(4); expect(result.every((chart) => chart.findings.length > 0)).toBe(true); });
  it('filters clean charts without findings', () => { expect(filterCharts('', 'clean')).toHaveLength(4); });
  it('searches chart IDs and visit names case-insensitively', () => { expect(filterCharts('ch-1042', 'all').map((chart) => chart.id)).toEqual(['CH-1042']); expect(filterCharts('SINUSITIS', 'all').map((chart) => chart.id)).toEqual(['CH-1043']); });
  it('requires a word-for-word evidence match', () => { const chart = charts[0]!; expect(quoteExists(chart, 'Hypertension is stable and well controlled on the current regimen.')).toBe(true); expect(quoteExists(chart, 'Outside records were reviewed in detail.')).toBe(false); });
});