/** Shared number / currency / percent / date formatting. Page-specific formatters live next to their page; ask before changing these. */
const NA = '—';

export function money(v: number | null | undefined, opts: { decimals?: number; compact?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return NA; // unknown stays unknown, never 0
  const d = opts.decimals ?? 2;
  const abs = Math.abs(v);
  if (opts.compact && abs >= 1e6) return `${v < 0 ? '-' : ''}$${(abs / 1e6).toFixed(2)}M`;
  if (opts.compact && abs >= 1e3) return `${v < 0 ? '-' : ''}$${(abs / 1e3).toFixed(1)}K`;
  return `${v < 0 ? '-' : ''}$${abs.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`;
}

export function pct(v: number | null | undefined, decimals = 1, signed = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return NA;
  return `${signed && v > 0 ? '+' : ''}${v.toFixed(decimals)}%`;
}

export function num(v: number | null | undefined, decimals = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return NA;
  return v.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

export function shares(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return NA;
  return v.toLocaleString('en-US', { maximumFractionDigits: 4 });
}

/** "2026-12-01" or an ISO timestamp -> "Dec 1, 2026" (date part only; never shifts by time zone). */
export function dateLabel(iso: string | null | undefined): string {
  if (!iso) return NA;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
}

/** Colour class for a signed number: gains green, losses red, unknown / zero neutral (same meaning as the Streamlit pages). */
export function signClass(v: number | null | undefined): 'pos' | 'neg' | 'flat' {
  if (v === null || v === undefined || v === 0 || Number.isNaN(v)) return 'flat';
  return v > 0 ? 'pos' : 'neg';
}

export const NOT_AVAILABLE = NA;
