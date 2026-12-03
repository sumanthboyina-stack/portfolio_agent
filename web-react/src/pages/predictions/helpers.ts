/** Predictions-page helpers, ported 1:1 from web/components/predictions_cards.py and predictions_charts.py. */
import type { components } from '@/api/schema';

export type BoardRow = components['schemas']['BoardRow'];
export type Tone = 'success' | 'warning' | 'danger' | 'neutral';

export function convictionMeter(conv: number | null | undefined): string {
  if (conv === null || conv === undefined) return '░'.repeat(10);
  const n = Math.max(0, Math.min(10, Math.round(conv)));
  return '█'.repeat(n) + '░'.repeat(10 - n);
}

export function scoreArrow(score: number | null | undefined): string {
  if (score === null || score === undefined) return '';
  if (score >= 8) return '▲▲';
  if (score >= 7) return '▲';
  if (score <= 4) return '▼';
  return '';
}

export function predIcon(p: string | null | undefined): string {
  return p === 'BULLISH' ? '▲' : p === 'BEARISH' ? '▼' : '◐';
}

export function scoreTone(score: number | null | undefined): Tone {
  if (score === null || score === undefined) return 'neutral';
  return score >= 7 ? 'success' : score >= 5 ? 'warning' : 'danger';
}

export function predTone(p: string | null | undefined): Tone {
  return p === 'BULLISH' ? 'success' : p === 'BEARISH' ? 'danger' : p === 'NEUTRAL' ? 'warning' : 'neutral';
}

/** "+1.50% to +4.00%" (or "—" unless both ends are known). */
export function retRange(lo: number | null | undefined, hi: number | null | undefined, sep = ' to '): string {
  if (lo === null || lo === undefined || hi === null || hi === undefined) return '—';
  const f = (v: number) => `${v >= 0 ? '+' : '-'}${Math.abs(v).toFixed(2)}%`;
  return `${f(lo)}${sep}${f(hi)}`;
}

export function multiHorizonPattern(rows: { prediction?: string | null }[]): string {
  const p = rows.map((r) => r.prediction ?? '');
  if (p.every((x) => x === 'BULLISH')) return 'Consistent bullish across horizons';
  if (p.every((x) => x === 'BEARISH')) return 'Consistent bearish across horizons';
  if (p[0] === 'BULLISH' && p.slice(1).every((x) => x === 'NEUTRAL' || x === 'BEARISH'))
    return 'Near-term bullish, long-term uncertain';
  if (new Set(p).size > 1) return 'Mixed signals across horizons';
  return 'Consistent outlook across horizons';
}

export function edgeIndicator(row: Pick<BoardRow, 'horizon_days' | 'edge'>): { text: string; tone: Tone | 'muted' } {
  const h = row.horizon_days;
  if (h === null || h === undefined) return { text: 'ⓘ no horizon data', tone: 'muted' };
  const e = row.edge;
  if (!e || e.accuracy === null || e.accuracy === undefined)
    return { text: 'ⓘ insufficient validation data', tone: 'muted' };
  if (e.n < 10) return { text: `⚠ insufficient data (n=${e.n})`, tone: 'muted' };
  if (e.accuracy < 0.52)
    return { text: `⚠ no edge (${h}d segment ${(e.accuracy * 100).toFixed(2)}%)`, tone: 'warning' };
  return { text: `✓ ${h}d segment ${(e.accuracy * 100).toFixed(2)}% (n=${e.n})`, tone: 'success' };
}

export const PROB_BUCKETS = [
  { key: 'p_strong_down', color: '#EF4444', label: 'Significant Drop', range: '< −5%' },
  { key: 'p_moderate_down', color: '#F97316', label: 'Mild Decline', range: '−5% to −1%' },
  { key: 'p_flat', color: '#94A3B8', label: 'Flat / Sideways', range: '−1% to +1%' },
  { key: 'p_moderate_up', color: '#22C55E', label: 'Moderate Gain', range: '+1% to +5%' },
  { key: 'p_strong_up', color: '#059669', label: 'Strong Rally', range: '> +5%' },
] as const;

export function probValues(row: BoardRow): number[] {
  return PROB_BUCKETS.map((b) => (row[b.key] as number | null | undefined) ?? 0);
}

export function hasProb(row: BoardRow): boolean {
  return PROB_BUCKETS.some((b) => row[b.key] !== null && row[b.key] !== undefined);
}

export const REC_ORDER = ['STRONG_BUY', 'BUY', 'HOLD', 'SELL', 'STRONG_SELL'] as const;
export const REC_LABEL: Record<string, string> = {
  STRONG_BUY: 'STRONG BUY',
  BUY: 'BUY',
  HOLD: 'HOLD',
  SELL: 'SELL',
  STRONG_SELL: 'STRONG SELL',
};
export const REC_CLASS: Record<string, string> = {
  STRONG_BUY: 'rec-strong-buy',
  BUY: 'rec-buy',
  HOLD: 'rec-hold',
  SELL: 'rec-sell',
  STRONG_SELL: 'rec-strong-sell',
};

/** The agent panel's "(8/10) — text" verdict -> its score and the text without the prefix. */
export function parseVerdict(v: string): { score: string | null; text: string } {
  const m = /\((\d+(?:\.\d+)?)\/10\)/.exec(v);
  return { score: m ? (m[1] as string) : null, text: v.replace(/\(\d+(?:\.\d+)?\/10\)\s*[—-]?\s*/, '').trim() };
}
