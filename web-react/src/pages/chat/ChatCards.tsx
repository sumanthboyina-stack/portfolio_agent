import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Icon } from '@/components/Icon';
import { Alert, Metric } from '@/components/ui';
import { money, pct } from '@/lib/format';
import type { PlanView, PredictionData } from './stream';

type TickerContext = components['schemas']['TickerContextOut'];

const DASH = '—';
const asNum = (v: unknown): number | null => {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v))) return Number(v);
  return null;
};
/** Model output is untrusted: any value shown as text goes through String(); React escapes it. Missing -> the same "--" the Streamlit card showed. */
const show = (v: unknown, fallback = '--'): string =>
  v === null || v === undefined || v === '' || v === 0 ? fallback : String(v);
const asList = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const asRec = (v: unknown): Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {};

// ── Plan card ────────────────────────────────────────────────────────────────
const BASE_WEIGHTS: Record<string, number> = { fundamentals: 0.4, research: 0.3, macro: 0.2, news: 0.1 };
const WEIGHT_LABELS: [string, string, string][] = [
  ['Fundamentals', 'fundamentals', 'assignment'],
  ['Research', 'research', 'biotech'],
  ['Macro', 'macro', 'public'],
  ['News', 'news', 'newspaper'],
];
export const REGIME_COLORS: Record<string, [string, string]> = {
  EARNINGS_RELEASE: ['#DC2626', '#FEF2F2'],
  LEADERSHIP_CHANGE: ['#DC2626', '#FEF2F2'],
  MA_EVENT: ['#D97706', '#FFFBEB'],
  EXTREME_VOLATILITY: ['#DC2626', '#FEF2F2'],
  HIGH_VOLATILITY: ['#D97706', '#FFFBEB'],
  RISK_OFF: ['#D97706', '#FFFBEB'],
  RISK_ON: ['#059669', '#F0FDF4'],
  SECTOR_ROTATION: ['#7C3AED', '#F5F3FF'],
  RESEARCH_BOOST: ['#2563EB', '#EFF6FF'],
  QUIET_DAY: ['#64748B', '#F8FAFC'],
};
const DELIBERATION_STEPS = [
  'Load all stored context + live macro snapshot',
  'Panel opening: each analyst states score & verdict',
  'Cross-examination: analysts challenge divergent views',
  'History check: compare with prior recommendations',
  'Weighted synthesis using the dynamic weights above → final recommendation',
];

export function PlanCard({ plan }: { plan: PlanView }) {
  const w = plan.weights;
  const regime = plan.regime ?? 'QUIET_DAY';
  const [rc, rb] = REGIME_COLORS[regime] ?? ['#64748B', '#F8FAFC'];
  return (
    <section className="plan-card" aria-label={`Execution plan for ${plan.ticker}`}>
      <h4>
        <Icon name="map" size={16} /> Execution Plan — <code>{plan.ticker}</code>
      </h4>
      {w && Object.keys(w).length > 0 ? (
        <div className="plan-regime" style={{ background: rb, borderColor: `${rc}44` }}>
          <div className="plan-regime-head">
            <span className="plan-regime-tag" style={{ background: rc }}>
              {regime.replace(/_/g, ' ')}
            </span>
            <span style={{ color: rc, fontWeight: 600, fontSize: '0.78rem' }}>Dynamic weight regime</span>
          </div>
          <div className="plan-weights">
            {WEIGHT_LABELS.map(([label, key, icon]) => {
              const cur = w[key] ?? 0;
              const diff = (cur - (BASE_WEIGHTS[key] ?? 0)) * 100;
              return (
                <span key={key}>
                  <strong>
                    <Icon name={icon} size={13} /> {label}
                  </strong>{' '}
                  {pct(cur * 100, 2)}
                  {diff !== 0 && (
                    <span className={diff > 0 ? 'pos' : 'neg'} style={{ fontSize: '0.7rem' }}>
                      {' '}
                      {pct(diff, 2, true)}
                    </span>
                  )}
                </span>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="plan-default muted">
          Fundamentals 40% · Research 30% · Macro 20% · News 10% <em>(default weights -- macro fetch pending)</em>
        </div>
      )}
      {plan.gaps.length > 0 && (
        <div className="plan-gaps">
          <Icon name="bolt" size={14} /> <strong>{plan.gaps.length} live agent(s)</strong> will run to fill data gaps:{' '}
          {plan.gaps.join(', ')}. Results stored for future use.
        </div>
      )}
      <ul className="plan-sources">
        {plan.sources.map((s) => (
          <li key={s.label}>
            <span className="plan-src-icon">
              <Icon name={s.icon} size={17} />
            </span>
            <div className="plan-src-body">
              <span className="plan-src-label">{s.label}</span>
              <br />
              <span className="muted plan-src-detail">{s.detail}</span>
            </div>
            <span
              className="plan-dot"
              title={s.live ? 'Live agent will run' : 'Stored'}
              style={{ background: s.live ? 'var(--danger)' : 'var(--success)' }}
            />
          </li>
        ))}
      </ul>
      <details>
        <summary>Deliberation steps</summary>
        <ol className="plan-steps">
          {DELIBERATION_STEPS.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ol>
      </details>
    </section>
  );
}

// ── Prediction card ──────────────────────────────────────────────────────────
const REC_VAR: Record<string, [string, string, string]> = {
  STRONG_BUY: ['var(--rec-strong-buy)', 'var(--rec-strong-buy-bg)', 'STRONG BUY'],
  BUY: ['var(--rec-buy)', 'var(--rec-buy-bg)', 'BUY'],
  HOLD: ['var(--rec-hold)', 'var(--rec-hold-bg)', 'HOLD'],
  SELL: ['var(--rec-sell)', 'var(--rec-sell-bg)', 'SELL'],
  STRONG_SELL: ['var(--rec-strong-sell)', 'var(--rec-strong-sell-bg)', 'STRONG SELL'],
};
const DIR_COLOR: Record<string, string> = { UP: '#059669', DOWN: '#DC2626', FLAT: '#64748B' };
const DIR_ICON: Record<string, string> = { UP: '↑', DOWN: '↓', FLAT: '→' };
const HZ_LABEL: Record<number, string> = { 5: '5d · Week', 21: '21d · Month', 63: '63d · Quarter' };

function ScoreBar({ score, color }: { score: unknown; color: string }) {
  const n = asNum(score);
  if (n === null)
    return (
      <span className="muted" style={{ fontSize: '0.8rem' }}>
        N/A
      </span>
    );
  const p = Math.max(0, Math.min(100, (n / 10) * 100));
  return (
    <div className="score-bar">
      <div className="score-track">
        <div className="score-fill" style={{ width: `${p}%`, background: color }} />
      </div>
      <span className="score-val">{n}/10</span>
    </div>
  );
}

export function PredictionCard({ data, elapsed }: { data: PredictionData; elapsed?: number | null }) {
  const recKey = typeof data['recommendation'] === 'string' ? data['recommendation'] : 'HOLD';
  const [col, bg, label] = REC_VAR[recKey] ?? ['var(--neutral)', 'var(--neutral-light)', recKey];
  const wu = asRec(data['weights_used']);
  const wpct = (key: string, fallback: number) => {
    const v = asNum(wu[key]);
    return pct(v !== null ? v * 100 : fallback * 100, 2);
  };
  const panel = asRec(data['panel_summary']);
  const hasPanel = Object.keys(panel).length > 0;
  const cur = asNum(data['pt_current_price']);
  const ptRows: [string, number | null][] = [
    ['Mean', asNum(data['pt_mean'])],
    ['Median', asNum(data['pt_median'])],
    ['High', asNum(data['pt_high'])],
    ['Low', asNum(data['pt_low'])],
  ];
  const nAn = asNum(data['pt_num_analysts']);
  const horizons = asList(data['horizons'])
    .map(asRec)
    .sort((a, b) => (asNum(a['horizon_days']) ?? 99) - (asNum(b['horizon_days']) ?? 99));
  const target = asNum(data['target_price']);
  const sources = asList(data['data_sources']).map(String);
  const reasoning = typeof data['reasoning'] === 'string' ? data['reasoning'] : '';
  const ticker = typeof data['ticker'] === 'string' ? data['ticker'] : '';
  const secs = elapsed ?? asNum(data['elapsed']) ?? 0;

  const scores: [string, string, string, number, string][] = [
    ['Fundamentals', 'fundamental_score', 'fundamentals', 0.4, '#059669'],
    ['Research', 'research_score', 'research', 0.3, '#2563EB'],
    ['Macro', 'macro_score', 'macro', 0.2, '#D97706'],
    ['News', 'news_score', 'news', 0.1, '#7C3AED'],
  ];
  return (
    <article className="pred-card" aria-label={`Prediction for ${ticker}`}>
      <header
        className="pred-header"
        style={{ background: `color-mix(in srgb, ${bg} 60%, white)`, borderBottom: `2px solid ${col}` }}
      >
        <div>
          <span className="pred-rec" style={{ color: col }}>
            {label}
          </span>
          <span className="pred-sub">
            {show(data['prediction'], 'NEUTRAL')} · {ticker}
          </span>
          <div className="pred-chips">
            {target ? (
              <span className="chip chip-target">
                <Icon name="target" size={13} /> Target {money(target)}
              </span>
            ) : null}
            <span className="chip chip-horizon">
              <Icon name="schedule" size={13} /> {show(data['horizon'], '1m')}
            </span>
          </div>
        </div>
        <div className="pred-comp">
          <div className="pred-comp-label">Composite</div>
          <div className="pred-comp-val">
            {show(data['composite_score'])}
            <span>/10</span>
          </div>
          <div className="muted" style={{ fontSize: '0.78rem' }}>
            Confidence: {show(data['confidence'])}/10
          </div>
        </div>
      </header>
      <div className="pred-body">
        <div className="pred-scores">
          {scores.map(([lbl, key, wkey, fb, color]) => (
            <div key={key}>
              <div className="pred-score-label">
                {lbl} ({wpct(wkey, fb)})
              </div>
              <ScoreBar score={data[key]} color={color} />
            </div>
          ))}
        </div>

        {ptRows.some(([, v]) => v !== null) && (
          <div className="pred-section">
            <div className="pred-section-title">
              Analyst Price Targets
              {nAn ? <span className="pred-light"> · {`${nAn} analyst${nAn !== 1 ? 's' : ''}`}</span> : null}
              {cur ? <span className="pred-light muted"> · Current {money(cur)}</span> : null}
            </div>
            <div className="pt-grid">
              {ptRows.map(([lbl, v]) => {
                const d = v !== null && cur ? ((v - cur) / cur) * 100 : null;
                return (
                  <div className="pt-cell" key={lbl}>
                    <div className="pt-label">{lbl}</div>
                    <div className="pt-val">
                      {v === null ? <span className="muted">--</span> : money(v)}
                      {d !== null && (
                        <span className={d >= 0 ? 'pos' : 'neg'} style={{ fontSize: '0.75rem' }}>
                          {' '}
                          ({pct(d, 2, true)})
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {horizons.length > 0 && (
          <div className="pred-section">
            <div className="pred-section-title">Horizon Forecasts</div>
            <div className="table-wrap">
              <table className="table pred-hz">
                <thead>
                  <tr>
                    <th>Horizon</th>
                    <th>Return Range</th>
                    <th className="c">Conviction</th>
                    <th>Rationale</th>
                  </tr>
                </thead>
                <tbody>
                  {horizons.map((h, i) => {
                    const hd = asNum(h['horizon_days']);
                    const dir =
                      typeof h['predicted_direction'] === 'string' ? h['predicted_direction'].toUpperCase() : '';
                    const lo = asNum(h['predicted_return_low']);
                    const hi = asNum(h['predicted_return_high']);
                    const conv = h['conviction_score'];
                    const color = DIR_COLOR[dir] ?? '#64748B';
                    const ico = DIR_ICON[dir] ?? '?';
                    return (
                      <tr key={`${hd ?? 'x'}-${i}`}>
                        <td className="nowrap">
                          <strong>{hd === null ? '?' : (HZ_LABEL[hd] ?? `${hd}d`)}</strong>
                        </td>
                        <td>
                          {lo !== null && hi !== null ? (
                            <span style={{ color, fontWeight: 700 }}>
                              {ico} {pct(lo, 2, true)} to {pct(hi, 2, true)}
                            </span>
                          ) : dir ? (
                            <span style={{ color, fontWeight: 700 }}>
                              {ico} {dir}
                            </span>
                          ) : (
                            <span className="muted">--</span>
                          )}
                        </td>
                        <td className="c">
                          {conv === null || conv === undefined ? (
                            <span className="muted">--</span>
                          ) : (
                            `${String(conv)}/10`
                          )}
                        </td>
                        <td className="muted" style={{ fontSize: '0.78rem' }}>
                          {typeof h['reasoning_text'] === 'string' ? h['reasoning_text'].slice(0, 120) : ''}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {hasPanel && (
          <div className="pred-section">
            <div className="pred-section-title">Panel Verdicts</div>
            {(
              [
                ['Fundamentals Analyst', 'chen_verdict', 'Fundamentals'],
                ['Research Analyst', 'webb_verdict', 'Research'],
                ['Macro Analyst', 'varga_verdict', 'Macro'],
                ['News Analyst', 'park_verdict', 'News'],
              ] as const
            ).map(([name, key, role]) => (
              <div className="verdict-row" key={key}>
                <span className="verdict-name">{name}</span>
                <span className="muted">{role} ·</span>
                <span>{panel[key] === undefined ? '--' : String(panel[key])}</span>
              </div>
            ))}
            {panel['key_debate'] ? (
              <div className="key-debate">
                <Icon name="chat_bubble" size={13} /> <strong>Key debate:</strong> {String(panel['key_debate'])}
              </div>
            ) : null}
          </div>
        )}

        {data['changed_from_previous'] ? (
          <div className="changed-banner">
            <Icon name="autorenew" size={13} /> Recommendation changed from{' '}
            <strong>{show(data['previous_recommendation'], '?')}</strong> → <strong>{recKey.replace('_', ' ')}</strong>
          </div>
        ) : null}

        {reasoning && <div className="pred-reasoning">{reasoning}</div>}
        <div className="pred-foot">
          Generated in {secs.toFixed(2)}s{sources.length > 0 ? ` · ${sources.join(' · ')}` : ''}
        </div>
      </div>
    </article>
  );
}

// ── Policy / fit / position panel (deterministic; never model text) ──────────
const PERMISSION_KIND: Record<string, 'success' | 'error' | 'warning'> = {
  ALLOWED_BY_RULES: 'success',
  BLOCKED: 'error',
  PENDING_APPROVAL: 'warning',
};

function fourG(v: number): string {
  return Number(v.toPrecision(4)).toLocaleString('en-US', { maximumFractionDigits: 10 });
}

export function TickerPanel({ ticker }: { ticker: string }) {
  const q = useQuery({
    queryKey: ['chat', 'ticker-context', ticker],
    queryFn: () => api.get<TickerContext>(`/chat/ticker-context/${encodeURIComponent(ticker)}`),
    staleTime: 0, // policy / blackout / approval state may have changed since the card was made: re-checked on every view
    retry: false,
  });
  if (q.isLoading || !q.data) return null;
  const c = q.data;
  const pos = c.position;
  const over = (pos?.limits ?? []).filter(
    (l) => l.status === 'over' && typeof l.actual_pct === 'number' && typeof l.limit_pct === 'number',
  );
  let permission: ReactNode = null;
  if (c.permission_error) {
    permission = (
      <Alert kind="warning">
        Action permission could not be evaluated — treat this recommendation as NOT actionable until it can be.
      </Alert>
    );
  } else if (c.permission) {
    const kind = PERMISSION_KIND[c.permission.decision] ?? 'warning';
    permission = (
      <Alert kind={kind}>
        <strong>Action permission: {c.permission.decision}</strong> — {c.permission.memo}
      </Alert>
    );
  }
  return (
    <div className="ticker-panel" data-testid="ticker-panel">
      {permission}
      {c.fit && (
        <p className="muted caption">
          Portfolio fit — current weight{' '}
          {c.fit.current_weight_pct == null ? DASH : `${c.fit.current_weight_pct.toFixed(1)}%`} · sector concentration{' '}
          {c.fit.sector_concentration_pct == null ? DASH : `${c.fit.sector_concentration_pct.toFixed(1)}%`} (as of{' '}
          {c.fit.as_of ?? DASH})
        </p>
      )}
      {pos && (
        <div>
          <strong>Your position vs the shared forecast</strong>
          <p>{pos.summary}</p>
          <div className="chat-metrics">
            <Metric label="Shares" value={pos.shares == null ? DASH : fourG(pos.shares)} />
            <Metric label="Weight" value={pos.weight_pct == null ? 'n/a' : `${pos.weight_pct.toFixed(1)}%`} />
            <Metric
              label="Cost basis"
              value={pos.cost_basis_total ? money(pos.cost_basis_total, { decimals: 0 }) : 'unknown'}
            />
            <Metric
              label="Unrealized"
              value={pos.unrealized_gain_pct == null ? 'unknown' : pct(pos.unrealized_gain_pct, 1, true)}
            />
          </div>
          {over.length > 0 && (
            <Alert kind="warning">
              Over your own limit:{' '}
              {over
                .map(
                  (l) =>
                    `${l.name.replace(/_/g, ' ')} (${(l.actual_pct ?? 0).toFixed(1)}% vs ${(l.limit_pct ?? 0).toFixed(1)}%)`,
                )
                .join(', ')}
            </Alert>
          )}
          <p className="muted caption">
            Information only, not investment advice. The forecast is market-only and never sees your holdings; your
            position, cost and limits are shown beside it. Forecast direction: {pos.forecast_direction}.
          </p>
        </div>
      )}
    </div>
  );
}
