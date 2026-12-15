// Where the review page gets its data: the exported demo.json (default) or the FastAPI
// demo endpoints (/api/demo, proxied to the backend by vite.config.ts). Both read saved
// results only; neither path calls a model.
import { useQueries, useQuery } from '@tanstack/react-query';
import { useSyncExternalStore } from 'react';
import { charts as staticCharts, demo, toChart, type Chart, type EvalSummary, type RawAnswerKey, type RawChart, type RawListItem, type RawReviewResult } from './demo-data';

export type Source = 'static' | 'api';
const KEY = 'margin.dataSource';
const listeners = new Set<() => void>();

function read(): Source {
  try { return localStorage.getItem(KEY) === 'api' ? 'api' : 'static'; } catch { return 'static'; }
}
export function setSource(source: Source) {
  try { localStorage.setItem(KEY, source); } catch { /* private mode */ }
  listeners.forEach((l) => l());
}
export function useSource(): Source {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, read, () => 'static');
}

async function get<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/demo${path}`, init);
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try { detail = ((await res.json()) as { detail?: string }).detail ?? detail; } catch { /* not json */ }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

/** Charts for the sidebar. In API mode each chart's saved review is read too, for its flag status. */
export function useCharts(): { charts: Chart[]; error: string | null; loading: boolean } {
  const source = useSource();
  const list = useQuery({ queryKey: ['charts'], queryFn: () => get<RawListItem[]>('/charts'), enabled: source === 'api' });
  const reviews = useQueries({
    queries: (source === 'api' ? list.data ?? [] : []).map((c) => ({
      queryKey: ['review', c.note_id], queryFn: () => get<RawReviewResult>(`/charts/${c.note_id}/review`),
    })),
  });
  if (source === 'static') return { charts: staticCharts, error: null, loading: false };
  const items = (list.data ?? []).map((c, i) => {
    const review = reviews[i]?.data;
    return toChart(review ? { ...c, review } : c);
  });
  return { charts: items, error: list.error ? String(list.error.message) : null, loading: list.isLoading };
}

/** One chart with its note, claim and review; the answer key is fetched only once it's revealed. */
export function useChart(item: Chart | undefined, revealed: boolean): { chart: Chart | undefined; error: string | null } {
  const source = useSource();
  const id = item?.id ?? '';
  const api = source === 'api' && Boolean(item);
  const chart = useQuery({ queryKey: ['chart', id], queryFn: () => get<RawChart>(`/charts/${id}`), enabled: api });
  const review = useQuery({ queryKey: ['review', id], queryFn: () => get<RawReviewResult>(`/charts/${id}/review`), enabled: api });
  const answer = useQuery({
    queryKey: ['answer', id],
    queryFn: () => get<RawAnswerKey>(`/charts/${id}/answer-key`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }),
    enabled: api && revealed,
  });
  if (!item || source === 'static') return { chart: item, error: null };
  const error = chart.error ?? review.error ?? answer.error;
  const entry = { note_id: item.id, chief_complaint: item.visit, age: item.age, sex: item.sex,
    ...(chart.data ? { chart: chart.data } : {}), ...(review.data ? { review: review.data } : {}), ...(answer.data ? { answer_key: answer.data } : {}) };
  return { chart: toChart(entry), error: error ? error.message : null };
}

export function useEvals(): { evals: EvalSummary | undefined; error: string | null } {
  const source = useSource();
  const q = useQuery({ queryKey: ['evals'], queryFn: () => get<EvalSummary>('/evals'), enabled: source === 'api' });
  if (source === 'static') return { evals: demo.evals, error: null };
  return { evals: q.data, error: q.error ? q.error.message : null };
}
