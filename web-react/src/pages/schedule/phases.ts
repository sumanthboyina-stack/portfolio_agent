/** Pure schedule helpers: ports of the progress / summary / status logic of web/pages/2_Schedule.py (DB-backed runs only). */
import type { components } from '@/api/schema';

export type Run = components['schemas']['PipelineRunOut'];
export type Phase = components['schemas']['PhaseOut'];

export type PhaseStatus = 'pending' | 'running' | 'done' | 'exhausted' | 'skipped';

export const PHASE_META: Record<string, { icon: string; label: string; num: string }> = {
  news: { icon: 'newspaper', label: 'News', num: '1 ·' },
  short_interest: { icon: 'trending_down', label: 'Short Interest', num: '1.5 ·' },
  research: { icon: 'science', label: 'Research', num: '2 ·' },
  fundamentals: { icon: 'description', label: 'Fundamentals', num: '3 ·' },
  apex: { icon: 'smart_toy', label: 'APEX', num: '4 ·' },
  risk_technical: { icon: 'shield', label: 'Risk & Technical', num: '4.5 ·' },
  universe_screen: { icon: 'travel_explore', label: 'Universe Screen', num: '5 ·' },
  price_backfill: { icon: 'calculate', label: 'Price Backfill', num: '6 ·' },
  l1_outcome: { icon: 'check_circle', label: 'Outcome Scoring', num: '1 ·' },
  l2_metrics: { icon: 'trending_up', label: 'Rolling Metrics', num: '2 ·' },
  calibration_outcome: { icon: 'calculate', label: 'Score Calibration', num: '2.5 ·' },
  l3_snapshot: { icon: 'photo_camera', label: 'Portfolio Snapshot', num: '3 ·' },
  l4_screener_outcomes: { icon: 'query_stats', label: 'Screener Outcomes', num: '4 ·' },
  l5_health: { icon: 'monitor_heart', label: 'Portfolio Health', num: '5 ·' },
};
/** Phases that run once per invocation: a done / pending indicator, not an X/Y bar. */
export const BINARY_PHASES = new Set([
  'short_interest',
  'universe_screen',
  'price_backfill',
  'l1_outcome',
  'l2_metrics',
  'calibration_outcome',
  'l3_snapshot',
  'l4_screener_outcomes',
  'l5_health',
]);
export const STATUS_COLOR: Record<PhaseStatus, string> = {
  pending: '#475569',
  running: '#3B82F6',
  done: '#10B981',
  exhausted: '#F59E0B',
  skipped: '#6B7280',
};

const DAILY = [
  'news',
  'short_interest',
  'research',
  'fundamentals',
  'apex',
  'risk_technical',
  'universe_screen',
  'price_backfill',
];
const PHASE_KEYS: Record<string, string[]> = {
  daily: DAILY,
  morning: DAILY,
  intraday: ['news', 'research', 'fundamentals', 'apex', 'price_backfill'],
  evening: ['l1_outcome', 'l2_metrics', 'calibration_outcome', 'l3_snapshot', 'l4_screener_outcomes', 'l5_health'],
  validation: ['l1_outcome', 'l2_metrics', 'calibration_outcome'],
  weekly: [],
};
export const phaseKeys = (jobType: string): string[] => PHASE_KEYS[jobType] ?? DAILY;

export const BATCH_LABEL: Record<string, string> = {
  morning: 'Morning',
  intraday: 'Intraday',
  evening: 'Evening',
  validation: 'Validation',
  daily: 'Full Daily',
  news: 'News',
  research: 'Research',
  fundamentals: 'Fundamentals',
  weekly: 'Weekly Analysis',
};
const BANNER_LABEL: Record<string, string> = {
  morning: 'MORNING BATCH',
  intraday: 'INTRADAY BATCH',
  daily: 'FULL DAILY',
  weekly: 'WEEKLY ANALYSIS',
};
export const batchBanner = (jobType: string, total: number): string =>
  `${BANNER_LABEL[jobType] ?? jobType.toUpperCase()} ${total ? `· ${total} tickers` : ''}`.trim();
export const batchLabel = (jt: string): string => BATCH_LABEL[jt] ?? jt.charAt(0).toUpperCase() + jt.slice(1);

export interface PhaseRow {
  key: string;
  status: PhaseStatus;
  pct: number;
  text: string;
}
export interface Progress {
  empty: 'finished' | 'starting' | null;
  rows: PhaseRow[];
}
const norm = (s: string): PhaseStatus =>
  s === 'error' || s === 'exhausted' ? 'exhausted' : s === 'running' || s === 'done' || s === 'skipped' ? s : 'pending';

/** Streamlit `_render_progress_parsed`: milestone dots + a bar per phase. */
export function buildProgress(run: Run): Progress {
  const byName = new Map(run.phases.map((p) => [p.phase, p]));
  const keys = phaseKeys(run.job_type);
  const finished = ['completed', 'degraded', 'error'].includes(run.status);
  const st = (k: string): PhaseStatus => norm(byName.get(k)?.status ?? 'pending');
  if (run.total_tickers === 0 && keys.every((k) => st(k) === 'pending'))
    return { empty: finished ? 'finished' : 'starting', rows: [] };
  const rows = keys.map((k): PhaseRow => {
    const p = byName.get(k);
    let status = st(k);
    if (finished && status === 'pending') status = 'skipped'; // the pipeline decided there was nothing to do
    const done = p?.completed ?? 0;
    const total = p?.total ?? 0;
    const binary = BINARY_PHASES.has(k);
    if (status === 'pending') return { key: k, status, pct: 0, text: 'Waiting…' };
    if (status === 'skipped') return { key: k, status, pct: 100, text: 'Skipped — not needed this run' };
    if (status === 'running') {
      if (binary) return { key: k, status, pct: 0, text: p?.note || 'Running…' };
      return {
        key: k,
        status,
        pct: Math.trunc((done / Math.max(total, 1)) * 100),
        text: `${done} / ${total} complete${p?.ticker ? ` · ${p.ticker} in progress` : ''}${k === 'news' && p?.note ? ` · ${p.note}` : ''}`,
      };
    }
    if (status === 'done') {
      if (binary) return { key: k, status, pct: 100, text: p?.note || 'Done' };
      return { key: k, status, pct: 100, text: `${done} saved${p?.failed ? `, ${p.failed} failed` : ''}` };
    }
    return {
      key: k,
      status,
      pct: Math.trunc((done / Math.max(total, 1)) * 100),
      text: `${done} / ${total} · ${p?.note || 'models exhausted'}`,
    };
  });
  return { empty: null, rows };
}

const HZ: Record<number, string> = { 5: '5d', 21: '21d', 63: '63d', 250: '1y' };

/** Streamlit `_run_summary` for DB runs. */
export function runSummary(run: Run): string {
  const jt = run.job_type.toLowerCase();
  const byName = new Map(run.phases.map((p) => [p.phase, p]));
  const frac = (key: string): string | null => {
    const p = byName.get(key);
    const done = p?.completed ?? 0;
    const tot = p?.total ?? 0;
    const fail = p?.failed ?? 0;
    if (done === 0 && tot === 0) return null;
    return (tot ? `${done}/${tot}` : String(done)) + (fail ? ` (${fail} failed)` : '');
  };
  if (jt === 'morning' || jt === 'daily') {
    const parts = (
      [
        ['news', 'News'],
        ['research', 'Res'],
        ['fundamentals', 'Fund'],
        ['apex', 'APEX'],
      ] as const
    ).flatMap(([k, l]) => {
      const v = frac(k);
      return v ? [`${l} ${v}`] : [];
    });
    return parts.length ? parts.join('  ·  ') : 'Phases recorded';
  }
  if (jt === 'intraday') {
    const a = frac('apex');
    return a ? `APEX triggered — ${a} predictions` : 'Event check — no triggers';
  }
  if (jt === 'evening' || jt === 'validation') {
    const parts = run.scored.filter((s) => s.n > 0).map((s) => `${HZ[s.horizon_days] ?? `${s.horizon_days}d`}: ${s.n}`);
    return parts.length ? `Scored — ${parts.join('  ·  ')}` : 'Scored matured predictions';
  }
  if (jt === 'news') return frac('news') ? `News scored — ${frac('news')} tickers` : 'News phase';
  if (jt === 'research') return frac('research') ? `Research updated — ${frac('research')} tickers` : 'Research phase';
  if (jt === 'fundamentals')
    return frac('fundamentals') ? `Fundamentals updated — ${frac('fundamentals')} tickers` : 'Fundamentals phase';
  if (jt === 'weekly') return 'LLM post-mortem on wrong predictions';
  return '—';
}

export function runDuration(started: string | null | undefined, finished: string | null | undefined): string {
  if (!started || !finished) return '—';
  const s = Date.parse(started.slice(0, 19));
  const f = Date.parse(finished.slice(0, 19));
  if (Number.isNaN(s) || Number.isNaN(f)) return '—';
  const secs = Math.trunc((f - s) / 1000);
  if (secs < 0) return '—';
  if (secs < 60) return `${secs}s`;
  return `${Math.trunc(secs / 60)}m ${String(secs % 60).padStart(2, '0')}s`;
}

export function runStatusLabel(status: string): string {
  return (
    (
      { completed: 'Completed', degraded: 'Finished with failures', error: 'Errored', running: 'Running' } as Record<
        string,
        string
      >
    )[status] ?? (status ? status.charAt(0).toUpperCase() + status.slice(1) : '—')
  );
}

/** "Mon DD, YYYY HH:MM:SS"-style local display for a UTC / local ISO string (Streamlit `_to_local`). */
export function toLocal(iso: string | null | undefined, seconds = false): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 19).replace('T', ' ');
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}${seconds ? `:${p(d.getSeconds())}` : ''}`;
}

/** The phase badge above the live log (Streamlit `_phase_badge`). */
export function phaseBadge(text: string): { icon: string; label: string } {
  const lower = text.toLowerCase();
  if (lower.includes('phase 4') || lower.includes('apex phase')) return { icon: 'smart_toy', label: 'Phase 4 – APEX' };
  if (lower.includes('phase 3') || lower.includes('fundamentals phase'))
    return { icon: 'description', label: 'Phase 3 – Fundamentals' };
  if (lower.includes('phase 2') || lower.includes('research phase'))
    return { icon: 'science', label: 'Phase 2 – Research' };
  if (lower.includes('phase 1') || lower.includes('news phase')) return { icon: 'newspaper', label: 'Phase 1 – News' };
  return { icon: 'autorenew', label: 'Starting…' };
}

export const SCHEDULE_DEF: { job: string; kind: string; icon: string; name: string; timing: string; desc: string }[] = [
  {
    job: 'morning',
    kind: 'morning',
    icon: 'light_mode',
    name: 'Morning',
    timing: 'Mon–Fri  06:30 CST',
    desc: 'News + Research + Fundamentals + APEX predictions · horizons — ',
  },
  {
    job: 'intraday',
    kind: 'intraday',
    icon: 'bolt',
    name: 'Intraday',
    timing: 'Mon–Fri  11:00 / 13:00 / 15:00 CST',
    desc: 'Event check + full pipeline (News/Research/Fundamentals/APEX 5d) for trending tickers · auto-runs Morning first if needed',
  },
  {
    job: 'evening',
    kind: 'evening',
    icon: 'nights_stay',
    name: 'Evening',
    timing: 'Mon–Fri  17:30 CST',
    desc: 'Validate matured predictions + recompute metrics + calibration outcome-fill + portfolio snapshot · auto-runs Morning first if needed',
  },
  {
    job: 'daily',
    kind: 'daily_force_all',
    icon: 'play_arrow',
    name: 'Full Daily',
    timing: 'Manual trigger only',
    desc: 'Force-all: all phases for all tickers',
  },
  {
    job: 'weekly',
    kind: 'weekly',
    icon: 'science',
    name: 'Weekly Analysis',
    timing: 'Manual trigger only',
    desc: 'LLM post-mortem analysis of wrong predictions (Layer 3)',
  },
];
export const KIND_ICON: Record<string, string> = {
  morning: 'light_mode',
  intraday: 'bolt',
  evening: 'nights_stay',
  daily: 'today',
  daily_force_all: 'play_arrow',
  fundamentals: 'description',
  research: 'science',
  news: 'newspaper',
  weekly: 'science',
  refresh_prices: 'refresh',
  repair_history: 'build',
  backfill_price_history: 'history',
};
