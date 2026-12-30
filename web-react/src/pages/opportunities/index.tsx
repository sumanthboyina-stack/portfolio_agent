import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Alert, Card, ErrorNotice, PageHeader, Spinner } from '@/components/ui';
import { num } from '@/lib/format';
import './opportunities.css';

type Opps = components['schemas']['OpportunitiesResponse'];
type Opp = components['schemas']['OpportunityOut'];
type Ctx = components['schemas']['OppContextResponse'];
type CtxItem = components['schemas']['OppContextItem'];
type Screen = components['schemas']['ScreenerResponse'];
type Added = components['schemas']['WatchlistAddResult'];

const WATCHLIST_CAP = 70;
const DISCOVERED_CAP = 20;
// Colours are the Streamlit tokens: SUCCESS / WARNING / NEUTRAL (+ their light fills).
const CALL_STYLE: Record<string, { color: string; bg: string }> = {
  BUY: { color: '#059669', bg: '#F0FDF4' },
  WATCH: { color: '#D97706', bg: '#FFFBEB' },
};
const NEUTRAL_CALL = { color: '#6B7280', bg: '#F9FAFB' };

const TIER_DEFS: Record<string, string> = {
  extended: 'extended tier — S&P 1500 constituent (500+400+600). Standard screener thresholds.',
  broad:
    'broad tier — Nasdaq/NYSE listed, outside the S&P 1500. Stricter thresholds (fewer false positives on noisier names).',
};
const SIGNAL_DEFS: Record<string, Record<string, string>> = {
  extended: {
    vol_spike: "Volume spike (+2 pts): today's volume ÷ 20-day avg volume. Fires at ≥2.5x — unusual trading interest.",
    momentum: 'Momentum (+1 pt): price ÷ 200-day SMA. Fires at ≥1.08 (8%+ above its long-term trend).',
    gap: "Overnight gap (+2 pts): |today's close vs prior close| ÷ prior close. Fires at ≥3% — a material single-day move.",
    near_52w_high: 'Near 52-week high (+1 pt): price ÷ 52-week high. Fires at ≥98% — breakout proximity.',
  },
  broad: {
    vol_spike:
      "Volume spike (+2 pts): today's volume ÷ 20-day avg volume. Fires at ≥3.0x (higher bar than extended — noisier universe).",
    momentum: 'Momentum (+1 pt): price ÷ 200-day SMA. Fires at ≥1.15 (15%+ above trend, higher bar than extended).',
    gap: "Overnight gap (+2 pts): |today's close vs prior close| ÷ prior close. Fires at ≥5% (higher bar than extended).",
    near_52w_high: 'Near 52-week high (+1 pt): price ÷ 52-week high. Fires at ≥99% (tighter than extended).',
  },
};
const SCORE_TIP =
  "Score: sum of points from today's tripped conditions (0-6).\nHigher = more conditions fired at once.\nHover a signal below for what it means.";

/** score_color(score / 10) of web/styles.py: >=7 green, >=5 amber, else red. */
export function opportunityScoreColor(score: number | null | undefined): string {
  if (score === null || score === undefined) return '#6B7280';
  const v = score / 10;
  return v >= 7 ? '#059669' : v >= 5 ? '#D97706' : '#DC2626';
}

function signed(v: number): string {
  return `${v >= 0 ? '+' : ''}${v.toFixed(2)}`;
}

function Fit({ c, ticker }: { c: CtxItem | undefined; ticker: string }) {
  const parts: React.ReactNode[] = [];
  if (c?.correlation !== null && c?.correlation !== undefined) {
    parts.push(
      <span key="c" title="Weighted-average correlation of daily returns vs. your current holdings.">
        corr {c.correlation.toFixed(2)}
      </span>,
    );
  }
  if (c?.top_sector && c.top_sector_before_pct != null && c.top_sector_after_pct != null) {
    parts.push(
      <span
        key="s"
        title={`Your most concentrated sector today, and its share after adding a ~2% position in ${ticker}.`}
      >
        {c.top_sector} {c.top_sector_before_pct.toFixed(2)}%→{c.top_sector_after_pct.toFixed(2)}%
      </span>,
    );
  }
  if (c?.beta_vs_spy !== null && c?.beta_vs_spy !== undefined) {
    parts.push(
      <span key="b" title="Beta vs. SPY over the trailing 6 months.">
        β {c.beta_vs_spy.toFixed(2)}
      </span>,
    );
  }
  if (parts.length === 0) return <span style={{ color: '#94A3B8' }}>portfolio-fit unavailable</span>;
  return <>{parts.flatMap((p, i) => (i === 0 ? [p] : [' · ', p]))}</>;
}

function History({ c }: { c: CtxItem | undefined }) {
  if (!c || c.times_identified <= 0) return null;
  const today = new Date().toISOString().slice(0, 10);
  const first = c.first_identified_date;
  const parts: React.ReactNode[] = [
    <span
      key="n"
      title="Distinct days in the trailing 30 this ticker qualified as a BUY/WATCH opportunity (including today)."
    >
      {c.times_identified}x in 30d
    </span>,
  ];
  if (
    first &&
    first !== today &&
    c.score_change != null &&
    c.first_composite_score != null &&
    c.current_composite_score != null
  ) {
    parts.push(
      <span
        key="sc"
        className={c.score_change >= 0 ? 'pos' : 'neg'}
        title={`APEX composite score (${c.first_composite_score.toFixed(2)} on ${first} → ${c.current_composite_score.toFixed(2)} today).`}
      >
        score {signed(c.score_change)}
      </span>,
    );
  }
  return <div className="oe-hist">{parts.flatMap((p, i) => (i === 0 ? [p] : [' · ', p]))}</div>;
}

const STANCE_COLOR: Record<string, string> = { BULLISH: '#059669', NEUTRAL: '#D97706', BEARISH: '#DC2626' };
const VAL_STYLE: Record<string, { text: string; color: string; bg: string }> = {
  UNDERVALUED: { text: 'Undervalued', color: '#047857', bg: '#d1fae5' },
  FAIRLY_VALUED: { text: 'Fairly valued', color: '#b45309', bg: '#fef3c7' },
  OVERVALUED: { text: 'Overvalued', color: '#b91c1c', bg: '#fee2e2' },
};
const GAP_TEXT: Record<string, string> = {
  fundamentals: 'filings and fundamentals',
  research: 'analyst coverage',
  valuation: 'a DCF valuation',
  news: 'recent news',
};

function pct(v: number | null | undefined, digits = 0): string {
  return v == null ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(digits)}%`;
}

/** What the pick rests on: the five analysts, the DCF, sell-side consensus and the technical read (stored data only). */
function Backing({ o }: { o: Opp }) {
  const v = o.valuation;
  const a = o.analyst;
  const panel = o.panel ?? [];
  const flags = o.flags ?? [];
  const tech = flags.find((f) => f.source === 'technical');
  const risk = flags.find((f) => f.source === 'risk');
  const vs = v ? VAL_STYLE[v.label] : undefined;
  return (
    <div className="oe-backing" data-testid={`backing-${o.ticker}`}>
      {panel.length > 0 && (
        <div className="oe-panel" aria-label="Analyst panel scores">
          {panel.map((p) => (
            <span
              key={p.key}
              className="oe-pscore"
              style={{ borderColor: (p.stance && STANCE_COLOR[p.stance]) || '#CBD5E1' }}
              title={`${p.label}${p.stance ? ` — ${p.stance}` : ''}${p.score != null ? ` (${p.score}/10)` : ''}: ${p.text}`}
            >
              {p.label.replace('Analyst research', 'Research')} <b>{p.score ?? '—'}</b>
            </span>
          ))}
        </div>
      )}
      <div className="oe-facts">
        {v && vs ? (
          <span
            className="oe-chip"
            style={{ color: vs.color, background: vs.bg }}
            title={`DCF value ${v.intrinsic_value != null ? `$${v.intrinsic_value.toFixed(2)}` : '—'} vs price ${v.current_price != null ? `$${v.current_price.toFixed(2)}` : '—'} (as of ${v.as_of ?? '—'}).`}
          >
            {vs.text}
            {v.margin_of_safety_pct != null ? ` · ${pct(v.margin_of_safety_pct)} margin of safety` : ''}
          </span>
        ) : (
          <span
            className="oe-chip flat"
            title="The DCF runs after the predictions, so a first-time candidate has none yet."
          >
            no DCF yet
          </span>
        )}
        {a ? (
          <span
            className="oe-fact"
            title="Sell-side consensus: number of analysts, and upside from the current price to their mean price target."
          >
            Analysts: <b>{a.consensus ?? '—'}</b>
            {a.num_analysts != null ? ` · ${a.num_analysts} covering` : ''}
            {a.upside_to_mean_pct != null ? ` · target ${pct(a.upside_to_mean_pct)}` : ''}
          </span>
        ) : (
          <span className="oe-fact muted" title="No analyst coverage stored for this ticker.">
            Analysts: none stored
          </span>
        )}
        {tech && (
          <span
            className={`oe-fact${tech.flag ? ' neg' : ''}`}
            title={tech.summary ?? 'Technical read from the price history (trend, momentum, RSI, MACD).'}
          >
            {tech.flag ? '⚠ ' : ''}Technical: <b>{tech.trend ?? '—'}</b>
            {tech.momentum ? ` · ${tech.momentum.toLowerCase()} momentum` : ''}
          </span>
        )}
        {risk && (
          <span className={`oe-fact${risk.flag ? ' neg' : ''}`} title={risk.summary ?? 'Your own risk check.'}>
            {risk.flag ? '⚠ ' : ''}Your risk check{risk.score != null ? ` ${risk.score}/10` : ''}
          </span>
        )}
        {o.limited_data && (
          <span
            className="oe-chip ret"
            title={`Judged without ${(o.data_gaps ?? []).map((g) => GAP_TEXT[g] ?? g).join(', ')}. Treat the score as less certain.`}
          >
            limited data
          </span>
        )}
      </div>
    </div>
  );
}

function Trend({ o, previous }: { o: Opp; previous: string | null | undefined }) {
  if (!o.trend) return null;
  const since = previous ? ` Compared with the previous batch (${previous}).` : '';
  const chips: React.ReactNode[] = [];
  if (o.trend === 'new') {
    chips.push(
      <span key="t" className="oe-chip new" title={`Not flagged as BUY/WATCH in any of the last 30 batches.${since}`}>
        NEW
      </span>,
    );
  } else if (o.trend === 'returning') {
    chips.push(
      <span key="t" className="oe-chip ret" title={`Flagged before, but not in the previous batch.${since}`}>
        returning · last seen {o.last_seen}
      </span>,
    );
  } else {
    chips.push(
      <span
        key="t"
        className="oe-chip cont"
        title={`Qualified as BUY/WATCH in ${o.streak} batches in a row (up to 30 looked back).${since}`}
      >
        {o.streak} batches in a row
      </span>,
    );
  }
  if (o.rank_change != null && o.rank_change !== 0) {
    const up = o.rank_change > 0;
    chips.push(
      <span
        key="r"
        className={`oe-chip ${up ? 'up' : 'down'}`}
        title={`Was #${o.prev_rank} in the previous batch, #${o.rank} now.`}
      >
        {up ? '▲' : '▼'} {Math.abs(o.rank_change)}
      </span>,
    );
  } else if (o.rank_change === 0) {
    chips.push(
      <span key="r" className="oe-chip flat" title={`Same place as the previous batch (#${o.prev_rank}).`}>
        = #{o.prev_rank}
      </span>,
    );
  }
  return <>{chips}</>;
}

const DROP_TEXT: Record<string, string> = {
  no_longer_qualifies: 'no longer a BUY/WATCH',
  ranked_lower: 'still qualifies, ranked lower',
  not_scored: 'not in this batch',
};

function Dropped({ items, previous }: { items: Opps['dropped']; previous: string | null | undefined }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="oe-dropped" data-testid="dropped">
      <strong>Dropped since {previous}:</strong>{' '}
      {items.map((d, i) => (
        <span key={d.ticker}>
          {i > 0 && ' · '}
          {d.ticker}{' '}
          <span className="muted">
            (was #{d.prev_rank}, {DROP_TEXT[d.now]}
            {d.recommendation && d.now === 'no_longer_qualifies' ? ` — now ${d.recommendation}` : ''})
          </span>
        </span>
      ))}
    </div>
  );
}

function useWatchlistAdd() {
  const qc = useQueryClient();
  const [added, setAdded] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: (t: string) => api.post<Added>('/watchlist', { tickers: [t] }),
    onSuccess: (_d, t) => {
      setAdded(t);
      return Promise.all([
        qc.invalidateQueries({ queryKey: ['opportunities', 'context'] }),
        qc.invalidateQueries({ queryKey: ['screener'] }),
      ]);
    },
  });
  return { add: m.mutate, pending: m.isPending, error: m.error, added };
}

function WatchlistButton({
  ticker,
  onList,
  full,
  wl,
}: {
  ticker: string;
  onList: boolean;
  full: boolean;
  wl: ReturnType<typeof useWatchlistAdd>;
}) {
  if (onList || full) {
    return (
      <button className="btn small" disabled>
        {onList ? 'On list' : 'Full'}
      </button>
    );
  }
  return (
    <button
      className="btn small"
      aria-label={`Add ${ticker} to watchlist`}
      disabled={wl.pending}
      onClick={() => wl.add(ticker)}
    >
      + Watchlist
    </button>
  );
}

function TopOpportunities({
  wl,
  watch,
  date,
}: {
  wl: ReturnType<typeof useWatchlistAdd>;
  watch: Set<string>;
  date: string;
}) {
  const opps = useQuery({
    queryKey: ['opportunities', 'top', date],
    queryFn: () => api.get<Opps>('/opportunities', { query: { top_n: 10, date: date || undefined } }),
  });
  const ctx = useQuery({
    queryKey: ['opportunities', 'context', date],
    queryFn: () => api.get<Ctx>('/opportunities/context', { query: { date: date || undefined } }),
  });
  const past = !!opps.data?.latest && !!opps.data.as_of && opps.data.as_of !== opps.data.latest;
  const byTicker = new Map((ctx.data?.items ?? []).map((i) => [i.ticker, i]));
  const atCap = watch.size >= WATCHLIST_CAP;

  if (opps.isLoading) return <Spinner />;
  if (opps.isError) return <ErrorNotice error={opps.error} />;
  const items = opps.data?.items ?? [];
  if (items.length === 0) {
    return (
      <Alert kind="info">
        {date ? (
          <>
            No opportunities were scored on {opps.data?.as_of ?? date} — the morning batch only runs on trading days
            (and some days produce none). Pick another date or use the previous/next batch buttons.
          </>
        ) : (
          <>
            No opportunities scored yet today — the morning batch generates APEX predictions for trending/screener
            candidates once per trading day. Check back after the morning run, or see what&apos;s been flagged but not
            yet analyzed below.
          </>
        )}
      </Alert>
    );
  }
  return (
    <Card className="oe-section">
      <div className="oe-head">
        <h2 className="card-title">{past ? `Top Opportunities — ${opps.data?.as_of}` : "Today's Top Opportunities"}</h2>
        <span className="oe-badge" style={{ color: '#2563EB', background: '#EFF6FF' }}>{`${items.length} ranked`}</span>
      </div>
      {past && (
        <Alert kind="info">
          This is the batch from {opps.data?.as_of}, not the latest ({opps.data?.latest}). Picks are ranked against your
          holdings <strong>as they are now</strong>, not the holdings you had that day.
        </Alert>
      )}
      {atCap && <Alert kind="warning">Watchlist is at capacity (70) — remove tickers before promoting more.</Alert>}
      {wl.added && <Alert kind="success">Added {wl.added} to watchlist.</Alert>}
      <ErrorNotice error={wl.error} />
      <Dropped items={opps.data?.dropped} previous={opps.data?.previous} />
      {items.map((o: Opp) => {
        const style = (o.call && CALL_STYLE[o.call]) || NEUTRAL_CALL;
        const c = byTicker.get(o.ticker);
        return (
          <div className="oe-row" key={o.ticker}>
            <div className="oe-card">
              <div className="oe-line">
                <div className="oe-rank">#{o.rank}</div>
                <div className="oe-ticker">{o.ticker}</div>
                {o.company_name && (
                  <span className="oe-name" title={o.company_name}>
                    {o.company_name}
                  </span>
                )}
                <span className="oe-call" style={{ color: style.color, background: style.bg }}>
                  {o.call ?? '—'}
                </span>
                <div
                  className="oe-score"
                  style={{ color: opportunityScoreColor(o.opportunity_score) }}
                  title="0-100 blend of APEX's fundamentals+research+macro+news synthesis (dominant factor), quant-screener conviction, and portfolio fit (correlation + sector diversification)."
                >
                  score {o.opportunity_score ?? '—'}
                </div>
                <Trend o={o} previous={opps.data?.previous} />
                {o.already_held && (
                  <span className="muted">held{o.weight_pct != null ? ` · ${o.weight_pct.toFixed(2)}%` : ''}</span>
                )}
                <div className="oe-fit">
                  <Fit c={c} ticker={o.ticker} />
                </div>
              </div>
              <p className="oe-why">{o.why ?? '—'}</p>
              <Backing o={o} />
              <History c={c} />
              {o.note && <div className="oe-note">{o.note}</div>}
            </div>
            <div className="oe-actions">
              <Link
                className="btn small"
                to={`/predictions?ticker=${encodeURIComponent(o.ticker)}`}
                title="Prediction, reasoning and the DCF valuation behind it"
              >
                Details
              </Link>
              <WatchlistButton ticker={o.ticker} onList={watch.has(o.ticker)} full={atCap} wl={wl} />
            </div>
          </div>
        );
      })}
      {(opps.data?.withheld?.length ?? 0) > 0 && (
        <p className="muted" style={{ fontSize: '0.8rem' }}>
          Withheld by your own compliance rules:{' '}
          {opps.data?.withheld
            ?.map((w) => `${w.ticker} (${w.status.toLowerCase()}${w.reason ? ` — ${w.reason}` : ''})`)
            .join(', ')}
        </p>
      )}
    </Card>
  );
}

function SignalChip({ token, tier }: { token: string; tier: string }) {
  const key = token.split(':', 1)[0] ?? token;
  const tip = (SIGNAL_DEFS[tier] ?? SIGNAL_DEFS['extended'])?.[key] ?? token;
  return (
    <span className="oe-signal" title={tip}>
      {token}
    </span>
  );
}

function Screener({
  wl,
  watch,
  shown,
  date,
}: {
  wl: ReturnType<typeof useWatchlistAdd>;
  watch: Set<string>;
  shown: Set<string>;
  date: string;
}) {
  const sig = useInfiniteQuery({
    queryKey: ['screener', 2, date],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.get<Screen>('/screener', { query: { min_score: 2, limit: 200, cursor: pageParam, date: date || undefined } }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const sigItems = sig.data?.pages.flatMap((p) => p.items) ?? [];
  const [tier, setTier] = useState('All');
  const atCap = watch.size >= WATCHLIST_CAP;
  const first = sig.data?.pages[0];

  let body: React.ReactNode;
  if (sig.isLoading) body = <Spinner />;
  else if (sig.isError) body = <ErrorNotice error={sig.error} />;
  else if (first && !first.has_universe) {
    body = (
      <p className="muted">
        No universe data cached yet — run <code>scripts/refresh_universe.py</code> to build the extended/broad ticker
        universe, then a morning pipeline run to generate signals.
      </p>
    );
  } else if (first && !first.signal_date) {
    body = (
      <p className="muted">
        Universe is cached but no screener signals yet — the morning pipeline runs the screener once per day.
      </p>
    );
  } else if (date && first && first.total === 0) {
    body = <p className="muted">No screener signals were recorded for {first.signal_date}.</p>;
  } else {
    // Excludes anything already shown in the ranked picks (already APEX-vetted) and anything already on the watchlist.
    const all = sigItems
      .filter((s) => !shown.has(s.ticker) && !watch.has(s.ticker) && !s.on_my_watchlist)
      .sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
    const filtered = all.filter((s) => tier === 'All' || (s.tier ?? '').toLowerCase() === tier.toLowerCase());
    const discovered = filtered.slice(0, DISCOVERED_CAP);
    body = (
      <>
        <p className="muted">
          {all.length} candidate(s) {date ? `on ${first?.signal_date}` : 'today'} · signals as of {first?.signal_date}
        </p>
        <div className="oe-filters">
          <label>
            Tier
            <select
              value={tier}
              onChange={(e) => setTier(e.target.value)}
              title="Extended = S&P 1500 (standard thresholds). Broad = outside S&P 1500 (stricter thresholds, noisier universe)."
            >
              <option>All</option>
              <option>Extended</option>
              <option>Broad</option>
            </select>
          </label>
        </div>
        <p className="muted">
          Showing {discovered.length} of {filtered.length} matching filters.
        </p>
        {discovered.length === 0 ? (
          <Alert kind="success">
            No candidates match these filters — either nothing tripped a signal, or everything flagged is already shown
            above or on your watchlist.
          </Alert>
        ) : (
          discovered.map((s) => {
            const tk = s.tier ?? '?';
            const tierKey = tk in SIGNAL_DEFS ? tk : 'extended';
            const score = s.score ?? 0;
            const color = score >= 4 ? '#059669' : score >= 2 ? '#D97706' : '#6B7280';
            return (
              <div className="oe-row" key={s.ticker}>
                <div className="oe-card">
                  <div className="oe-line">
                    <div
                      className="oe-ticker"
                      title="Flagged by today's quant screener, not yet given a full APEX analysis."
                    >
                      {s.ticker}
                    </div>
                    {s.company_name && (
                      <span className="oe-name" title={s.company_name}>
                        {s.company_name}
                      </span>
                    )}
                    <span
                      className="oe-call"
                      style={{ color: '#2563EB', background: '#EFF6FF' }}
                      title={TIER_DEFS[tk] ?? ''}
                    >
                      {tk}
                    </span>
                    <div
                      className="oe-score"
                      style={{ color }}
                      title={`Signals fired today, summed (higher = more conditions tripped at once). ${SCORE_TIP}`}
                    >
                      score {num(s.score, 2)}
                    </div>
                    <div className="oe-signals">
                      {(s.signals ?? []).length === 0
                        ? '—'
                        : (s.signals ?? []).flatMap((t, i) =>
                            i === 0
                              ? [<SignalChip key={t + i} token={t} tier={tierKey} />]
                              : [' · ', <SignalChip key={t + i} token={t} tier={tierKey} />],
                          )}
                    </div>
                  </div>
                </div>
                <div className="oe-actions">
                  <WatchlistButton ticker={s.ticker} onList={false} full={atCap} wl={wl} />
                </div>
              </div>
            );
          })
        )}
        {sig.hasNextPage && (
          <button className="btn small" disabled={sig.isFetchingNextPage} onClick={() => void sig.fetchNextPage()}>
            Load more signals
          </button>
        )}
      </>
    );
  }

  return (
    <Card className="oe-section">
      <div className="oe-head">
        <h2 className="card-title">
          {date ? `Also Flagged ${date} — Not Yet Analyzed` : 'Also Flagged Today — Not Yet Analyzed'}
        </h2>
        <span className="oe-badge" style={{ color: '#6B7280', background: '#F9FAFB' }}>
          raw quant screener feed
        </span>
      </div>
      <p className="muted" style={{ fontSize: '0.82rem' }}>
        Tickers flagged by the daily quant screener (momentum vs 200d SMA, volume spike, overnight gap,
        near-52-week-high) that have not (yet) received a full APEX analysis above. Ranked by score.
      </p>
      {body}
    </Card>
  );
}

function DateBar({ date, data, onChange }: { date: string; data: Opps | undefined; onChange: (d: string) => void }) {
  const dates = data?.available_dates ?? [];
  const current = data?.as_of ?? date;
  const i = dates.indexOf(current ?? '');
  const older = i >= 0 ? dates[i + 1] : dates.find((d) => d < (current ?? ''));
  const newer = i >= 0 ? (i > 0 ? dates[i - 1] : undefined) : [...dates].reverse().find((d) => d > (current ?? ''));
  const oldest = dates[dates.length - 1];
  const latest = data?.latest ?? undefined;
  return (
    <div className="oe-datebar controls" role="group" aria-label="Opportunity date">
      <div className="field">
        <label htmlFor="oe-date">Batch date</label>
        <input
          id="oe-date"
          type="date"
          value={current ?? ''}
          min={oldest}
          max={latest}
          onChange={(e) => onChange(e.target.value)}
          title="Show the opportunities generated on this day (days without a batch are empty)"
        />
      </div>
      <button
        className="btn small"
        disabled={!older}
        onClick={() => older && onChange(older)}
        title="The previous day that has a batch"
      >
        ← Previous batch
      </button>
      <button
        className="btn small"
        disabled={!newer}
        onClick={() => newer && onChange(newer)}
        title="The next day that has a batch"
      >
        Next batch →
      </button>
      <button className="btn small" disabled={!date || current === latest} onClick={() => onChange('')}>
        Latest
      </button>
      {dates.length > 0 && <span className="muted">{dates.length} batches on record</span>}
    </div>
  );
}

export default function Page() {
  const [sp, setSp] = useSearchParams();
  const date = sp.get('date') ?? '';
  const ctx = useQuery({
    queryKey: ['opportunities', 'context', date],
    queryFn: () => api.get<Ctx>('/opportunities/context', { query: { date: date || undefined } }),
  });
  const opps = useQuery({
    queryKey: ['opportunities', 'top', date],
    queryFn: () => api.get<Opps>('/opportunities', { query: { top_n: 10, date: date || undefined } }),
  });
  const setDate = (d: string) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        // Picking the newest batch is the same as "latest": keep the URL clean.
        if (!d || d === opps.data?.latest) n.delete('date');
        else n.set('date', d);
        return n;
      },
      { replace: true },
    );
  const wl = useWatchlistAdd();
  const watch = new Set(ctx.data?.watchlist ?? []);
  const shown = new Set((opps.data?.items ?? []).map((o) => o.ticker));
  return (
    <>
      <PageHeader
        title="Opportunity Engine"
        subtitle="Today's best new opportunities for your portfolio — ranked, scored, and evaluated against your current holdings"
      />
      <Link className="oe-link" to="/predictions">
        Predictions for your holdings and watchlist
      </Link>
      <p className="oe-intro">
        Candidates that received a full APEX analysis today (fundamentals, research, macro, news) as either a
        news-trending name or a top quant-screener pick — not simply &quot;what&apos;s moving,&quot; but what the panel
        would actually call a BUY or WATCH, weighed against what it would do to your portfolio&apos;s concentration and
        correlation.
      </p>
      <p className="oe-intro small">
        <strong>Two views below, decreasing filtering:</strong> &quot;Today&apos;s Top Opportunities&quot; is the top
        10, ranked and scored against your actual holdings. &quot;Also Flagged Today&quot; is one step earlier — raw
        quant-screener signals that haven&apos;t gotten a full APEX call yet at all.
      </p>
      <DateBar date={date} data={opps.data} onChange={setDate} />
      <TopOpportunities wl={wl} watch={watch} date={date} />
      <Screener wl={wl} watch={watch} shown={shown} date={date} />
    </>
  );
}
