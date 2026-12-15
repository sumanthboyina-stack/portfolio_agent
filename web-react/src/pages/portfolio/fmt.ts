import { money, NOT_AVAILABLE } from '@/lib/format';

/** Formatters with the exact output of web/styles.py (fmt_money / fmt_pct) and portfolio_cards._fmt_shares. Unknown is always "—". */
export const DASH = NOT_AVAILABLE;

export function fmtMoney(v: number | null | undefined, signed = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  return `${signed && v > 0 ? '+' : ''}${money(v)}`;
}

export function fmtPct(v: number | null | undefined, decimals = 2, signed = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  return signed && v >= 0 ? `+${v.toFixed(decimals)}%` : `${v.toFixed(decimals)}%`;
}

/** 3 decimals, as the Streamlit table column ("%.3f"). */
export function fmtShares3(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  return v.toLocaleString('en-US', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
}

/** Trailing zeros trimmed ("12.50" -> "12.5"), as _fmt_shares. */
export function fmtSharesTrim(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  return v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
}

export function fmtQty6(v: number | null | undefined): string {
  if (v === null || v === undefined) return '';
  return v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 6 });
}

const BROKERS: Record<string, string> = {
  fidelity: 'Fidelity',
  vanguard: 'Vanguard',
  schwab: 'Charles Schwab',
  other: 'Other broker',
  manual: 'Manual',
};
export function brokerLabel(b: string | null | undefined): string {
  const k = b ?? '';
  if (BROKERS[k]) return BROKERS[k];
  // A broker the person named themselves is stored as a slug ("e-trade"): turn it back into words.
  const words = k.split(/[-_\s]+/).filter(Boolean);
  return words.length ? words.map((w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ') : 'Manual';
}

export function titleCase(s: string): string {
  return s
    .replace(/_/g, ' ')
    .toLowerCase()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

const TAX: Record<string, string> = {
  TAXABLE: 'taxable',
  CASH: 'taxable',
  TRADITIONAL_IRA: 'tax deferred',
  ROLLOVER_IRA: 'tax deferred',
  SEP_IRA: 'tax deferred',
  '401K': 'tax deferred',
  '403B': 'tax deferred',
  '457B': 'tax deferred',
  ROTH_IRA: 'tax free',
  ROTH_401K: 'tax free',
  HSA: 'tax free',
  '529': 'tax free',
};
/** "Roth Ira · tax free" exactly as accounts_panel._type_label. */
export function accountTypeLabel(t: string | null | undefined): string {
  if (!t) return 'Type not set';
  const tax = TAX[t];
  return titleCase(t) + (tax ? ` · ${tax}` : '');
}

export const ACCOUNT_TYPES = [
  'TAXABLE',
  'TRADITIONAL_IRA',
  'ROTH_IRA',
  'ROLLOVER_IRA',
  'SEP_IRA',
  '401K',
  'ROTH_401K',
  '403B',
  '457B',
  'HSA',
  '529',
  'CASH',
  'OTHER',
] as const;
export const RETIREMENT_TYPES = ['401K', 'ROTH_401K', '403B', '457B'];

/** The label for an account in a selector: broker · name (masked) — never a raw account number. */
export function accountLabel(a: { broker: string; display_name?: string | null; account_masked: string }): string {
  const name = a.display_name || a.account_masked || 'Unnamed account';
  const suffix = a.account_masked && a.account_masked !== name ? ` (${a.account_masked})` : '';
  return `${brokerLabel(a.broker)} · ${name}${suffix}`;
}

export function isSyntheticTicker(t: string): boolean {
  return t.toUpperCase().startsWith('CIT:');
}
