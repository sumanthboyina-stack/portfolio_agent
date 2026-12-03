import { useQuery } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import {
  Alert,
  Card,
  DataTable,
  EmptyState,
  ErrorNotice,
  Metric,
  PageHeader,
  Spinner,
  Tabs,
  type Column,
} from '@/components/ui';
import { PlotlyChart } from '@/components/PlotlyChart';
import { Markdown } from '@/lib/markdown';
import { pct } from '@/lib/format';
import {
  brierFig,
  convictionFig,
  directionalFig,
  histogramFig,
  hLabel,
  logLossFig,
  outcomesFig,
  reliabilityFig,
  returnsFig,
  scatterFig,
  volumeFig,
  type Fig,
} from './charts';
import './validationqa.css';

type Meta = components['schemas']['QaMeta'];
type Trends = components['schemas']['TrendsOut'];
type Calibration = components['schemas']['CalibrationOut'];
type Postmortems = components['schemas']['PostmortemsOut'];
type Version = components['schemas']['VersionRow'];
type Roles = components['schemas']['RolesOut'];
type InstrumentTypes = components['schemas']['InstrumentTypesOut'];
type Outcomes = components['schemas']['OutcomesResponse'];

const DASH = '—';
export const SEGMENTS = ['All', 'Portfolio', 'Watchlist', 'New Opportunities'] as const;
export const ROLES = [
  { value: 'champion', label: 'Champion + fallback' },
  { value: 'legacy', label: '+ Legacy (random model)' },
] as const;
const LOOKBACKS = [30, 90, 365];

export const fmtAcc = (v: number | null | undefined) => (v == null ? DASH : `${(v * 100).toFixed(1)}%`);
export const fmtSkill = (v: number | null | undefined) =>
  v == null ? DASH : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(1)}%`;
const fmt3 = (v: number | null | undefined) => (v == null ? DASH : v.toFixed(3));
const nOr = (v: number | string | null | undefined) => (v == null ? DASH : String(v));

/** The n-banner of the Confidence Calibration tab: thresholds 30 / 100 / 300. */
export function sampleBanner(n: number): { kind: 'warning' | 'info' | 'success'; text: string } {
  if (n < 30) return { kind: 'warning', text: `Only ${n} evaluated predictions — metrics completely unreliable.` };
  if (n < 100) return { kind: 'warning', text: `${n} predictions — rough direction visible only.` };
  if (n < 300)
    return { kind: 'info', text: `${n} predictions — overall Brier/log-loss meaningful; calibration bins sparse.` };
  return { kind: 'success', text: `${n} predictions — calibration is interpretable.` };
}

const BANDS = [
  { range: '< 0.15', name: 'Exceptional', bg: '#D1FAE5', fg: '#065F46', sub: '#047857' },
  { range: '0.15–0.18', name: 'Genuine skill', bg: '#DCFCE7', fg: '#166534', sub: '#15803D' },
  { range: '0.18–0.20', name: 'Mild edge', bg: '#FEF3C7', fg: '#92400E', sub: '#B45309' },
  { range: '0.20–0.25', name: 'Barely beats coin flip', bg: '#FEE2E2', fg: '#991B1B', sub: '#DC2626' },
  { range: '> 0.25', name: 'Actively bad', bg: '#FCA5A5', fg: '#7F1D1D', sub: '#991B1B' },
];

interface Filters {
  lookback: number;
  tier: string;
  segment: string;
  roles: string;
}

function Chart({ fig, label }: { fig: Fig; label: string }) {
  return <PlotlyChart data={fig.data} layout={fig.layout} height={fig.height} label={label} />;
}

/** One query with loading / error states; `children` only runs on data. */
function Load<T>({
  q,
  children,
}: {
  q: { isPending: boolean; isError: boolean; error: unknown; data: T | undefined };
  children: (d: T) => ReactNode;
}) {
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  return <>{children(q.data as T)}</>;
}

const NO_DATA_TRENDS =
  'No evaluated predictions with Brier/log-loss values yet. Predictions become evaluable once their horizon has elapsed (e.g., a 5-day prediction from Monday is scored the following Monday). Run Evening on the Schedule page to score any matured predictions.';

function TrendsTab({ f }: { f: Filters }) {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'trends', f.segment, f.roles, f.lookback],
    queryFn: () =>
      api.get<Trends>('/admin/validation-qa/trends', {
        query: { segment: f.segment, roles: f.roles, lookback_days: f.lookback },
      }),
  });
  const [sel, setSel] = useState<number[] | null>(null);
  const [win, setWin] = useState(10);
  const [showPoints, setShowPoints] = useState(false);
  const [showAgg, setShowAgg] = useState(false);
  return (
    <Load q={q}>
      {(d) => {
        const scored = d.points.filter((p) => p.brier_score != null || p.log_loss != null);
        if (scored.length === 0) return <Alert kind="info">{NO_DATA_TRENDS}</Alert>;
        const present = [...new Set(scored.map((p) => p.horizon_days).filter((h): h is number => h != null))].sort(
          (a, b) => a - b,
        );
        const horizons = sel ?? present;
        const rows = scored.filter((p) => p.horizon_days != null && horizons.includes(p.horizon_days));
        const o = { points: rows, rolling: d.rolling, horizons, window: win, showPoints, showAggregate: showAgg };
        const scatter = scatterFig(rows);
        return (
          <div className="vqa-stack">
            <p className="muted caption">
              Each data point is one evaluated prediction. Rolling average smooths the trend. Populates after Evening
              (Schedule page) scores matured predictions.
            </p>
            {d.rolling.length > 0 && (
              <p className="muted caption">
                The nightly aggregate (dashed lines) excludes challenger rows but keeps legacy random-model rows; it is
                not filtered by the Prediction roles selector.
              </p>
            )}
            <div className="vqa-controls">
              <fieldset>
                <legend>Horizon filter</legend>
                {present.map((h) => (
                  <label key={h}>
                    <input
                      type="checkbox"
                      checked={horizons.includes(h)}
                      onChange={(e) => setSel(e.target.checked ? [...horizons, h] : horizons.filter((x) => x !== h))}
                    />
                    {hLabel(h)}
                  </label>
                ))}
              </fieldset>
              <label>
                Rolling average window
                <select value={win} onChange={(e) => setWin(Number(e.target.value))}>
                  {[5, 10, 20].map((w) => (
                    <option key={w}>{w}</option>
                  ))}
                </select>
              </label>
              <label title="Raw per-prediction dots behind the rolling average — adds one layer of detail, and clutter.">
                <input type="checkbox" checked={showPoints} onChange={(e) => setShowPoints(e.target.checked)} />
                Show individual predictions
              </label>
              <label title="A second line from the nightly metrics_rolling table, computed across ALL models.">
                <input type="checkbox" checked={showAgg} onChange={(e) => setShowAgg(e.target.checked)} />
                Show unfiltered aggregate overlay
              </label>
            </div>
            <p className="muted caption">{`Showing ${rows.length} of ${scored.length} evaluated predictions`}</p>
            <h3>Brier Score — Rolling Average</h3>
            <p className="muted caption">
              Lower is better. Baseline (uniform guesser) ≈ 0.32. Below 0.20 = mild edge. Below 0.18 = genuine skill.
            </p>
            <Chart fig={brierFig(o)} label="Brier score rolling average by horizon" />
            <h3>Log-Loss — Rolling Average</h3>
            <p className="muted caption">
              Lower is better. Baseline (coin flip / uniform) ≈ 0.693. Below 0.5 = model provides useful probability
              estimates.
            </p>
            <Chart fig={logLossFig(o)} label="Log-loss rolling average by horizon" />
            <h3>Directional Accuracy — Rolling Average</h3>
            <p className="muted caption">
              Rolling % of predictions where predicted direction matched actual direction (3 classes: UP / DOWN / FLAT).
              There is no fixed random line.
            </p>
            <Chart fig={directionalFig(o)} label="Directional accuracy rolling average by horizon" />
            <h3>Predicted Return Midpoint vs Actual Return</h3>
            <p className="muted caption">
              X = midpoint of predicted return range. Y = actual return. Points on the diagonal = perfect predictions.
              Color = prediction outcome.
            </p>
            {scatter ? (
              <>
                <Chart fig={scatter} label="Predicted return midpoint against actual return" />
                <p className="muted caption">Marker size = conviction score (larger = higher conviction).</p>
              </>
            ) : (
              <Alert kind="info">No predictions with both predicted range and actual return yet.</Alert>
            )}
            <h3>Prediction Volume by Horizon</h3>
            {d.volume.length ? (
              <Chart fig={volumeFig(d.volume)} label="Prediction volume by horizon" />
            ) : (
              <Alert kind="info">No volume data yet.</Alert>
            )}
          </div>
        );
      }}
    </Load>
  );
}

function CalibrationTab({ f }: { f: Filters }) {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'calibration', f.tier, f.roles, f.lookback],
    queryFn: () =>
      api.get<Calibration>('/admin/validation-qa/calibration', {
        query: { tier: f.tier, roles: f.roles, lookback_days: f.lookback },
      }),
  });
  return (
    <Load q={q}>
      {(c) => {
        const banner = c.n === 0 ? null : sampleBanner(c.n);
        const bucketCols: Column<Calibration['buckets'][number]>[] = [
          { key: 'label', header: 'Stated confidence', render: (r) => r.label },
          { key: 'n', header: '# predictions', render: (r) => r.n, align: 'right' },
          { key: 'correct', header: '# correct', render: (r) => r.correct, align: 'right' },
          { key: 'hit', header: 'Actual hit rate', render: (r) => r.hit_rate },
        ];
        return (
          <div className="vqa-stack">
            {banner ? (
              <Alert kind={banner.kind}>{banner.text}</Alert>
            ) : (
              <Alert kind="info">
                No probability-distribution predictions evaluated yet. Once predictions with the 5-bucket distribution
                are scored, this tab will populate with the full reliability diagram.
              </Alert>
            )}
            <div className="vqa-bands">
              <strong>Binary Brier score — p_up vs actual up/not-up</strong>
              <div className="vqa-band-row">
                {BANDS.map((b) => (
                  <div key={b.range} style={{ background: b.bg }}>
                    <div style={{ color: b.fg, fontWeight: 700 }}>{b.range}</div>
                    <div style={{ color: b.sub, fontSize: '0.72rem' }}>{b.name}</div>
                  </div>
                ))}
              </div>
              <p className="muted caption">perfect = 0.0 · coin flip = 0.25 · worst = 1.0</p>
            </div>
            {c.n > 0 && (
              <div className="vqa-metrics">
                <Metric label="Evaluated predictions" value={c.n} />
                <Metric label="Brier" value={fmt3(c.brier)} />
                <Metric label="Log-loss" value={fmt3(c.log_loss)} />
              </div>
            )}
            <h3>Reliability Diagram</h3>
            <p className="muted caption">
              Stated p_up confidence (x-axis) vs actual &apos;up&apos; hit rate (y-axis). Points on the diagonal =
              perfectly calibrated. Below diagonal = overconfident. Above = underconfident.
            </p>
            {c.reliability.length ? (
              <Chart fig={reliabilityFig(c.reliability)} label="Reliability diagram" />
            ) : (
              <Alert kind="info">No reliability data yet — needs evaluated predictions with distribution.</Alert>
            )}
            <h3>Prediction Count per Confidence Bucket</h3>
            <p className="muted caption">Sample size per bin is critical — thin bins (&lt; 30) are unreliable.</p>
            <DataTable rows={c.buckets} columns={bucketCols} rowKey={(r) => r.label} empty="No buckets yet." />
            <h3>Conviction Score vs Directional Accuracy</h3>
            <p className="muted caption">Conviction (1–10) vs whether the predicted direction was correct.</p>
            {c.conviction.length < 2 ? (
              <Alert kind="info">Insufficient data — needs predictions across at least 2 conviction buckets.</Alert>
            ) : (
              <Chart fig={convictionFig(c.conviction)} label="Conviction against directional accuracy" />
            )}
            {(c.brier_values.length > 0 || c.log_loss_values.length > 0) && (
              <>
                <h3>Distribution of Brier Score &amp; Log-Loss (evaluated set)</h3>
                <div className="vqa-two">
                  {c.brier_values.length > 0 && (
                    <Chart
                      fig={histogramFig(c.brier_values, '#2563EB', 'Brier Score Distribution', 'Brier Score', [
                        [0.2, '#D97706', '0.20 threshold'],
                        [0.18, '#16A34A', '0.18 skill'],
                      ])}
                      label="Brier score distribution"
                    />
                  )}
                  {c.log_loss_values.length > 0 && (
                    <Chart
                      fig={histogramFig(c.log_loss_values, '#7C3AED', 'Log-Loss Distribution', 'Log-Loss', [
                        [Math.log(2), '#94A3B8', 'Coin-flip baseline'],
                        [0.5, '#16A34A', '0.50 useful signal'],
                      ])}
                      label="Log-loss distribution"
                    />
                  )}
                </div>
              </>
            )}
          </div>
        );
      }}
    </Load>
  );
}

function PostmortemsTab() {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'postmortems'],
    queryFn: () => api.get<Postmortems>('/admin/validation-qa/postmortems'),
  });
  return (
    <Load q={q}>
      {(d) => (
        <div className="vqa-stack">
          <h3>Active Failure Patterns (feeding every APEX prompt)</h3>
          {d.active_patterns.length === 0 ? (
            <Alert kind="info">
              No recurring failure pattern has cleared the bar yet (needs &gt;=20 shared evaluated predictions in a
              segment, recurring across 2+ weekly reports). The hand-coded conviction guardrails in apex.py are the only
              protection against known bad patterns until one does.
            </Alert>
          ) : (
            <>
              <p className="muted caption">{`${d.active_patterns.length} pattern(s) currently injected into every APEX/chat prompt as a known recurring failure mode.`}</p>
              <ul>
                {d.active_patterns.map((p) => (
                  <li key={p.description}>
                    <strong>{p.description}</strong> — seen in {nOr(p.weeks_seen)} of the last weekly reports
                  </li>
                ))}
              </ul>
            </>
          )}
          {d.reports.length === 0 ? (
            <Alert kind="info">No post-mortem reports yet. Run Weekly Analysis on the Schedule page.</Alert>
          ) : (
            d.reports.map((r) => (
              <Card
                key={`${r.period}-${r.report_date}`}
                title={`${r.period.charAt(0).toUpperCase()}${r.period.slice(1)} — ${r.report_date}`}
              >
                {r.summary && <Markdown text={r.summary} />}
                {r.patterns.length > 0 && (
                  <>
                    <p>
                      <strong>Patterns detected:</strong>
                    </p>
                    <ul>
                      {r.patterns.map((t, i) => (
                        <li key={i}>{t}</li>
                      ))}
                    </ul>
                  </>
                )}
                {r.suggestions.length > 0 && (
                  <>
                    <p>
                      <strong>Suggested improvements:</strong>
                    </p>
                    <ul>
                      {r.suggestions.map((t, i) => (
                        <li key={i}>{t}</li>
                      ))}
                    </ul>
                  </>
                )}
                {r.segment_flags.length > 0 && (
                  <>
                    <p>
                      <strong>Statistically confirmed failure segments this week:</strong>
                    </p>
                    <ul>
                      {r.segment_flags.map((s, i) => (
                        <li key={i}>
                          {s.description}: {pct(s.accuracy == null ? null : s.accuracy * 100)} accuracy vs{' '}
                          {pct(s.baseline_accuracy == null ? null : s.baseline_accuracy * 100)} baseline (n={nOr(s.n)},
                          p={nOr(s.p_value)})
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                {r.candidate_guardrails.length > 0 && (
                  <>
                    <p>
                      <strong>Recurring across multiple weekly reports (candidate guardrails):</strong>
                    </p>
                    <ul>
                      {r.candidate_guardrails.map((c, i) => (
                        <li key={i}>
                          {c.description} — seen in {nOr(c.weeks_seen)} reports
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                {r.wrong_count ? <p className="muted caption">Analyzed {r.wrong_count} wrong predictions.</p> : null}
              </Card>
            ))
          )}
        </div>
      )}
    </Load>
  );
}

function VersionsTab({ f }: { f: Filters }) {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'versions', f.tier, f.roles, f.lookback],
    queryFn: () =>
      api.get<Version[]>('/admin/validation-qa/versions', {
        query: { tier: f.tier, roles: f.roles, lookback_days: f.lookback },
      }),
  });
  const cols: Column<Version>[] = [
    { key: 'v', header: 'Version', render: (r) => r.version || 'v1.0', sortValue: (r) => r.version },
    {
      key: 'h',
      header: 'Horizon',
      render: (r) => (r.horizon_days ? `${r.horizon_days}d` : DASH),
      sortValue: (r) => r.horizon_days ?? null,
    },
    { key: 'n', header: 'N', render: (r) => r.n, align: 'right', sortValue: (r) => r.n },
    {
      key: 'a',
      header: 'Directional Acc.',
      render: (r) => pct(r.dir_acc == null ? null : r.dir_acc * 100),
      align: 'right',
      sortValue: (r) => r.dir_acc ?? null,
    },
    {
      key: 'e',
      header: 'Mean Excess Return',
      render: (r) => pct(r.mean_excess == null ? null : r.mean_excess * 100, 1, true),
      align: 'right',
      sortValue: (r) => r.mean_excess ?? null,
    },
  ];
  return (
    <Load q={q}>
      {(rows) => {
        if (rows.length === 0)
          return <Alert kind="info">No version comparison data yet — needs evaluated predictions.</Alert>;
        const one = new Set(rows.map((r) => r.version)).size <= 1;
        return (
          <div className="vqa-stack">
            {one && (
              <Alert kind="info">
                Only one system version in history. Comparison becomes available after prompt or model changes are
                tagged.
              </Alert>
            )}
            <DataTable rows={rows} columns={cols} rowKey={(r) => `${r.version}-${r.horizon_days}`} />
          </div>
        );
      }}
    </Load>
  );
}

function RolesTab({ f }: { f: Filters }) {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'roles', f.tier, f.segment, f.lookback],
    queryFn: () =>
      api.get<Roles>('/admin/validation-qa/roles', {
        query: { tier: f.tier, segment: f.segment, lookback_days: f.lookback },
      }),
  });
  type R = Roles['by_role'][number];
  type H = Roles['head_to_head'][number];
  const roleCols: Column<R>[] = [
    { key: 'h', header: 'Horizon', render: (r) => hLabel(r.horizon_days) },
    { key: 'l', header: 'Role', render: (r) => r.label },
    { key: 'n', header: 'n', render: (r) => r.n, align: 'right' },
    { key: 'a', header: 'Accuracy', render: (r) => fmtAcc(r.accuracy), align: 'right' },
    { key: 'b', header: 'Best naive baseline', render: (r) => r.best_baseline || DASH },
    { key: 'ba', header: 'Baseline accuracy', render: (r) => fmtAcc(r.best_baseline_accuracy), align: 'right' },
    { key: 'sb', header: 'Brier skill (UP vs not)', render: (r) => fmtSkill(r.brier_skill_binary), align: 'right' },
    { key: 'sf', header: 'Brier skill (5-bucket)', render: (r) => fmtSkill(r.brier_skill_five), align: 'right' },
  ];
  const h2h: Column<H>[] = [
    { key: 'h', header: 'Horizon', render: (r) => hLabel(r.horizon_days) },
    { key: 'p', header: 'Pairs', render: (r) => r.pairs, align: 'right' },
    { key: 'd', header: 'Dates', render: (r) => r.dates, align: 'right' },
    { key: 'pm', header: 'Production model(s)', render: (r) => r.production_models.join(', ') || DASH },
    { key: 'cm', header: 'Challenger model(s)', render: (r) => r.challenger_models.join(', ') || DASH },
    { key: 'pa', header: 'Production accuracy', render: (r) => fmtAcc(r.production_accuracy), align: 'right' },
    { key: 'ca', header: 'Challenger accuracy', render: (r) => fmtAcc(r.challenger_accuracy), align: 'right' },
    {
      key: 'ps',
      header: 'Production Brier skill (5-bucket)',
      render: (r) => fmtSkill(r.production_brier_skill_five),
      align: 'right',
    },
    {
      key: 'cs',
      header: 'Challenger Brier skill (5-bucket)',
      render: (r) => fmtSkill(r.challenger_brier_skill_five),
      align: 'right',
    },
    { key: 'br', header: 'Both right', render: (r) => r.both_right, align: 'right' },
    { key: 'po', header: 'Only production right', render: (r) => r.production_only, align: 'right' },
    { key: 'co', header: 'Only challenger right', render: (r) => r.challenger_only, align: 'right' },
    { key: 'bw', header: 'Both wrong', render: (r) => r.both_wrong, align: 'right' },
  ];
  return (
    <Load q={q}>
      {(d) => (
        <div className="vqa-stack">
          <p className="muted caption">
            Every evaluated row split by how its model was chosen. Lookback, model and segment filters apply; the
            Prediction roles selector does not (every role is shown here). Baselines here use no price history, so
            momentum / SPY-prior-window comparisons are left out.
          </p>
          {d.by_role.length === 0 ? (
            <Alert kind="info">No evaluated predictions in this scope yet.</Alert>
          ) : (
            <>
              <h3>By prediction role</h3>
              <DataTable rows={d.by_role} columns={roleCols} rowKey={(r) => `${r.horizon_days}-${r.label}`} />
              <p className="muted caption">
                Legacy (random model) rows mix four models and are shown for reference only.
              </p>
              <h3>Champion vs challenger — same tickers, same dates</h3>
              {d.head_to_head.length === 0 ? (
                <Alert kind="info">
                  No challenger rows have matured yet. A challenger runs only when engine_settings has
                  apex_challenger_model set and apex_challenger_sample_pct above 0 (off by default).
                </Alert>
              ) : (
                <>
                  <DataTable rows={d.head_to_head} columns={h2h} rowKey={(r) => r.horizon_days} />
                  <p className="muted caption">
                    Production = the champion row, or the fallback row on runs where the champion failed. Only (ticker,
                    date) pairs with BOTH a production and a challenger row count. A handful of pairs or dates cannot
                    separate two models — treat small samples as anecdotes.
                  </p>
                </>
              )}
            </>
          )}
        </div>
      )}
    </Load>
  );
}

function InstrumentTab({ f }: { f: Filters }) {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'instrument', f.tier, f.segment, f.roles, f.lookback],
    queryFn: () =>
      api.get<InstrumentTypes>('/admin/validation-qa/instrument-types', {
        query: { tier: f.tier, segment: f.segment, roles: f.roles, lookback_days: f.lookback },
      }),
  });
  type T = InstrumentTypes['by_type'][number];
  type B = InstrumentTypes['baselines'][number];
  const typeCols: Column<T>[] = [
    { key: 'h', header: 'Horizon', render: (r) => hLabel(r.horizon_days) },
    { key: 't', header: 'Type', render: (r) => r.instrument_type },
    { key: 'n', header: 'n', render: (r) => r.n, align: 'right' },
    { key: 'a', header: 'Directional accuracy', render: (r) => fmtAcc(r.dir_acc), align: 'right' },
    {
      key: 'e',
      header: 'Mean excess vs SPY',
      render: (r) => pct(r.mean_excess == null ? null : r.mean_excess * 100, 1, true),
      align: 'right',
    },
    { key: 'b', header: 'Brier (UP vs not)', render: (r) => fmt3(r.brier), align: 'right' },
    { key: 'l', header: 'Leveraged / inverse', render: (r) => r.n_leveraged, align: 'right' },
  ];
  const baseCols: Column<B>[] = [
    { key: 'h', header: 'Horizon', render: (r) => hLabel(r.horizon_days) },
    { key: 't', header: 'Type', render: (r) => r.instrument_type },
    { key: 'n', header: 'n', render: (r) => r.n, align: 'right' },
    { key: 'a', header: 'Accuracy', render: (r) => fmtAcc(r.accuracy), align: 'right' },
    { key: 'b', header: 'Best naive baseline', render: (r) => r.best_baseline || DASH },
    { key: 'ba', header: 'Baseline accuracy', render: (r) => fmtAcc(r.best_baseline_accuracy), align: 'right' },
    { key: 's', header: 'Brier skill (5-bucket)', render: (r) => fmtSkill(r.brier_skill_five), align: 'right' },
  ];
  return (
    <Load q={q}>
      {(d) => (
        <div className="vqa-stack">
          <p className="muted caption">
            Evaluated predictions split by what the security was when the forecast was made. Funds are predicted without
            company fundamentals or valuation, so their record is judged on its own. UNCLASSIFIED = made before the type
            was recorded.
          </p>
          {d.by_type.length === 0 ? (
            <Alert kind="info">No evaluated predictions yet.</Alert>
          ) : (
            <>
              <h3>By instrument type</h3>
              <DataTable rows={d.by_type} columns={typeCols} rowKey={(r) => `${r.horizon_days}-${r.instrument_type}`} />
              {d.baselines.length > 0 && (
                <>
                  <h3>Against naive baselines</h3>
                  <p className="muted caption">No price history, so momentum / SPY-prior-window are left out.</p>
                  <DataTable
                    rows={d.baselines}
                    columns={baseCols}
                    rowKey={(r) => `${r.horizon_days}-${r.instrument_type}`}
                  />
                </>
              )}
            </>
          )}
        </div>
      )}
    </Load>
  );
}

function OutcomesTab({ f }: { f: Filters }) {
  const q = useQuery({
    queryKey: ['admin', 'qa', 'outcomes', f.lookback],
    queryFn: () => api.get<Outcomes>('/admin/validation-qa/outcomes', { query: { lookback_days: f.lookback } }),
  });
  return (
    <Load q={q}>
      {(d) => {
        const total = d.outcomes.reduce((a, o) => a + o.count, 0);
        const anyReturns = d.returns_by_recommendation.some((r) => r.n > 0);
        return (
          <div className="vqa-stack">
            <p className="muted caption">All segments and roles; only the lookback filter applies to this tab.</p>
            <div className="vqa-two">
              <div>
                <p className="muted caption">Outcome breakdown</p>
                {total ? (
                  <Chart fig={outcomesFig(d.outcomes)} label="Outcome breakdown" />
                ) : (
                  <Alert kind="info">No evaluated predictions yet.</Alert>
                )}
              </div>
              <div>
                <p className="muted caption">
                  Avg realized return by recommendation (all horizons pooled — the user page splits by horizon)
                </p>
                {anyReturns ? (
                  <Chart
                    fig={returnsFig(d.returns_by_recommendation)}
                    label="Average realized return by recommendation"
                  />
                ) : (
                  <EmptyState>No evaluated predictions yet.</EmptyState>
                )}
              </div>
            </div>
          </div>
        );
      }}
    </Load>
  );
}

const DEFERRED = [
  'Baselines',
  'Ranking detail',
  'Calibration (probability table)',
  'Models',
  'FLAT diagnostic',
  'Legacy scorecard tiles',
  'Equity curve',
  'Scoring snapshots',
];

export default function ValidationQA() {
  const [f, setF] = useState<Filters>({ lookback: 90, tier: 'All models', segment: 'All', roles: 'champion' });
  const set = (p: Partial<Filters>) => setF((x) => ({ ...x, ...p }));
  const meta = useQuery({
    queryKey: ['admin', 'qa', 'meta'],
    queryFn: () => api.get<Meta>('/admin/validation-qa/meta'),
  });
  return (
    <div className="vqa">
      <PageHeader
        title="Validation QA"
        subtitle={
          meta.data
            ? `System version: ${meta.data.system_version} · Engineering diagnostics for tuning the prediction engine — not intended for end users.`
            : 'Engineering diagnostics for tuning the prediction engine — not intended for end users.'
        }
      />
      {meta.isError && <ErrorNotice error={meta.error} />}
      <Card title="Filters">
        <div className="vqa-filters">
          <label>
            Lookback period
            <select value={f.lookback} onChange={(e) => set({ lookback: Number(e.target.value) })}>
              {LOOKBACKS.map((d) => (
                <option key={d} value={d}>{`${d} days`}</option>
              ))}
            </select>
          </label>
          <label>
            Model filter
            <select value={f.tier} onChange={(e) => set({ tier: e.target.value })}>
              {(meta.data?.model_tiers ?? ['All models']).map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <label>
            Prediction segment
            <select
              value={f.segment}
              onChange={(e) => set({ segment: e.target.value })}
              title="All: every prediction · Portfolio: holdings only · Watchlist: tracked but not held · New Opportunities: trending tickers discovered by the scanner"
            >
              {SEGMENTS.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Prediction roles
            <select
              value={f.roles}
              onChange={(e) => set({ roles: e.target.value })}
              title="Champion + fallback: rows from the configured champion model plan (default) · + Legacy: also rows from the random-model era. Challenger shadow rows only appear on the Roles tab."
            >
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="muted caption">
          Operator-only diagnostics.
          {f.tier === 'All models' ? ' All predictions — no model filter applied.' : ` ${f.tier}.`}
        </p>
      </Card>
      <Tabs
        tabs={[
          { label: 'Metric Trends', content: <TrendsTab f={f} /> },
          { label: 'Confidence Calibration', content: <CalibrationTab f={f} /> },
          { label: 'Post-mortems', content: <PostmortemsTab /> },
          { label: 'Versions', content: <VersionsTab f={f} /> },
          { label: 'Outcomes', content: <OutcomesTab f={f} /> },
          { label: 'Roles', content: <RolesTab f={f} /> },
          { label: 'Instrument types', content: <InstrumentTab f={f} /> },
        ]}
      />
      <p className="muted caption">{`Not yet on this page (they need price history or heavy report building): ${DEFERRED.join(', ')}.`}</p>
    </div>
  );
}
