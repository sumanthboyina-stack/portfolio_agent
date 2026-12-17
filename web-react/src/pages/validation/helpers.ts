/** Validation-page helpers: verdict colours and plan/history formatting (web/components/validation_grid.py, validation_charts.py, 6_Validation.py). */
export const VERDICT_COLORS: Record<string, string> = {
  Working: '#059669',
  Unproven: '#D97706',
  'Not working': '#DC2626',
  'Too early': '#64748B',
  'Info only': '#2563EB',
};
export const GROUP_COLORS: Record<string, string> = {
  Portfolio: '#2563EB',
  Watchlist: '#7C3AED',
  Opportunities: '#F59E0B',
};
export const H_LABELS: Record<number, string> = { 5: '5-Day', 21: '21-Day', 63: '63-Day', 250: '250-Day' };
export const hLabel = (h: number | null | undefined) =>
  h === null || h === undefined ? '—' : (H_LABELS[h] ?? `${h}-Day`);
export const REC_ORDER = ['STRONG_BUY', 'BUY', 'HOLD', 'SELL', 'STRONG_SELL'];

/** fmt_pct(v, signed=True): two decimals with a leading + / -. Unknown stays a dash. */
export function spct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return `${v < 0 ? '-' : '+'}${Math.abs(v).toFixed(2)}%`;
}

export function dist(d: Record<string, number | null | undefined>): string {
  const parts: [string, string][] = [
    ['p_strong_down', '▼▼'],
    ['p_moderate_down', '▼'],
    ['p_flat', '→'],
    ['p_moderate_up', '▲'],
    ['p_strong_up', '▲▲'],
  ];
  const out = parts
    .filter(([k]) => d[k] !== null && d[k] !== undefined)
    .map(([k, l]) => `${l}${Math.trunc(d[k] as number)}%`);
  return out.length ? out.join(' ') : '—';
}

export function outcomeLabel(o: string | null | undefined): string {
  if (!o) return '—';
  return o.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function rollingMean(values: number[], window = 5): number[] {
  return values.map((_, i) => {
    const s = values.slice(Math.max(0, i - window + 1), i + 1);
    return s.reduce((a, b) => a + b, 0) / s.length;
  });
}

/** "15 forecast dates scored". A forecast date is a day APEX made predictions that has since been scored: not calendar days
 *  (forecasts run weekly plus on news, so 15 dates can span 15 weeks). */
export function forecastDates(n: number | null | undefined): string {
  n = n ?? 0;
  return `${n} forecast date${n === 1 ? '' : 's'} scored`;
}
export const FORECAST_DATE_HELP =
  'A forecast date is a day on which APEX made predictions that have since matured and been scored. It is not a count of calendar days: forecasts run weekly and on news, so the dates can be weeks apart.';
