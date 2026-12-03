/** Today-page formatting: same rules as web/app.py + web/styles.py (fmt_money / fmt_pct / freshness_color / accuracy_color / brier_color). */
import { money } from '@/lib/format';

export type Tone = 'success' | 'warning' | 'danger' | 'neutral' | 'purple';

/** `_fmt_val`: $1.23M from one million up, otherwise dollars and cents; unknown stays a dash. */
export function fmtVal(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  if (v >= 1_000_000) return `$${(v / 1_000_000).toFixed(2)}M`;
  return money(v);
}

/** `fmt_pct`: two decimals, optional sign. */
export function pct2(v: number | null | undefined, signed = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return `${signed && v > 0 ? '+' : ''}${v.toFixed(2)}%`;
}

export function accuracyTone(p: number): Tone {
  return p > 55 ? 'success' : p > 45 ? 'warning' : 'danger';
}

export function brierTone(score: number): Tone {
  return score < 0.22 ? 'success' : score < 0.25 ? 'warning' : 'danger';
}

/** (text, tone) for a data-freshness date; `now` is injectable for tests. */
export function freshness(
  dateStr: string | null | undefined,
  warnDays: number,
  now: Date = new Date(),
): { text: string; tone: Tone } {
  if (!dateStr) return { text: 'missing', tone: 'danger' };
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(dateStr);
  if (!m) return { text: dateStr, tone: 'neutral' };
  const then = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const n = Math.floor((today - then) / 86_400_000);
  if (n <= 0) return { text: 'today', tone: 'success' };
  if (n <= warnDays) return { text: `${n}d ago`, tone: 'warning' };
  return { text: `${n}d ago`, tone: 'danger' };
}

export const PAGE_LINK: Record<string, { to: string; label: string }> = {
  chat: { to: '/chat', label: 'Chat' },
  predictions: { to: '/predictions', label: 'Predictions' },
  portfolio: { to: '/portfolio', label: 'Portfolio' },
  validation: { to: '/validation', label: 'Validation' },
  opportunity_engine: { to: '/opportunities', label: 'Opportunity Engine' },
};
