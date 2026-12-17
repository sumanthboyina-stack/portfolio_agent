import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Icon } from '@/components/Icon';
import { PlotlyChart } from '@/components/PlotlyChart';
import { ErrorNotice } from '@/components/ui';
import { Grid, type GridRow } from './Grid';
import { History } from './History';
import { FORECAST_DATE_HELP, forecastDates, GROUP_COLORS, hLabel, REC_ORDER, rollingMean } from './helpers';
import { CapBanner, PlansTab } from './Plans';
import './validation.css';

type Board = components['schemas']['ValidationBoard'];
type Group = components['schemas']['GroupBlock'];

function GroupBlocks({ b }: { b: Board }) {
  return (
    <div className="groups">
      {b.groups.map((g) => (
        <GroupBlockView key={g.label} g={g} lookback={b.lookback_days} established={b.established_dates} />
      ))}
    </div>
  );
}

function GroupBlockView({ g, lookback, established }: { g: Group; lookback: number; established: number }) {
  if (!g.has_results) {
    return (
      <div className="group card" title={`Scored predictions on ${g.description}: none in the last ${lookback} days.`}>
        <div className="label">{g.label}</div>
        <div className="big">no results yet</div>
        {g.note && <div className="note">{g.note}</div>}
        {g.error && <div className="note tone-danger">{g.error}</div>}
      </div>
    );
  }
  return (
    <div
      className="group card"
      title={`Scored predictions on ${g.description}. Firm conclusions need ${established}+ forecast dates. ${FORECAST_DATE_HELP}`}
    >
      <div className="label">{g.label}</div>
      <div className="big">{forecastDates(g.n_dates)}</div>
      <div className="note">
        {hLabel(g.best_horizon)} calls · {g.tickers} tickers · {g.level_label}
      </div>
    </div>
  );
}

function PredictionsTab({ b }: { b: Board }) {
  const withResults = b.groups.filter((g) => g.has_results);
  if (withResults.length === 0) {
    return (
      <p className="alert info">
        <Icon name="hourglass_top" size={16} /> No scored predictions yet. They are scored once they mature (5 to 63
        trading days after they are made).
      </p>
    );
  }
  const cols = b.row_titles.map((t, i) => ({
    label: t.title,
    tooltip: withResults[0]?.horizons[0]?.items[i]?.row_tooltip ?? '',
  }));
  const rows: GridRow[] = [];
  for (const h of b.horizons) {
    for (const g of b.groups) {
      const card = g.horizons.find((c) => c.horizon_days === h);
      if (!card) continue;
      rows.push({
        title: `${hLabel(h)} · ${g.label}`,
        tooltip: `${g.label}, predictions that looked ${h} trading days ahead: ${forecastDates(card.n_dates)} so far.`,
        cells: card.items,
      });
    }
  }
  const sel = b.chart_horizon;
  const cards = b.groups.flatMap((g) => {
    const c = g.horizons.find((x) => x.horizon_days === sel);
    return c ? [{ name: g.label, card: c }] : [];
  });
  const cats = REC_ORDER.filter((r) =>
    cards.some((c) => c.card.by_recommendation.some((x) => x.recommendation === r && x.n)),
  );
  const anyRec = cards.some((c) => c.card.by_recommendation.some((r) => r.n));
  const anyTrend = cards.some((c) => c.card.trend.length > 0);
  return (
    <>
      <GroupBlocks b={b} />
      <Grid columns={cols} rows={rows} />
      <p className="caption">
        Hover any number for what it means and its likely range. Opportunities are market-only forecasts, the same for
        every viewer.
        {b.all_prices ? '' : ' Price-based baselines are skipped for a list this long.'}
      </p>
      <div className="charts">
        <div>
          <div className="chart-title">Average return vs SPY, by rating · {hLabel(sel)}</div>
          {anyRec ? (
            <PlotlyChart
              label="Average return versus SPY by rating, per group"
              height={320}
              data={cards.map(({ name, card }) => {
                const by = new Map(card.by_recommendation.filter((r) => r.n).map((r) => [r.recommendation, r]));
                return {
                  type: 'bar' as const,
                  name,
                  x: cats.map((c) =>
                    c
                      .replace('_', ' ')
                      .toLowerCase()
                      .replace(/\b\w/g, (m) => m.toUpperCase()),
                  ),
                  y: cats.map((c) => {
                    const v = by.get(c)?.mean_excess;
                    return v !== null && v !== undefined ? v * 100 : null;
                  }),
                  text: cats.map((c) => {
                    const r = by.get(c);
                    return r && r.mean_excess !== null && r.mean_excess !== undefined
                      ? `${r.mean_excess * 100 >= 0 ? '+' : ''}${(r.mean_excess * 100).toFixed(2)}% (n=${r.n})${r.n < 30 ? ' ⚠' : ''}`
                      : '';
                  }),
                  textposition: 'outside' as const,
                  marker: { color: GROUP_COLORS[name] ?? '#94A3B8' },
                  hovertemplate: `${name}<br>%{x}: %{y:.2f}% vs SPY<extra></extra>`,
                };
              })}
              layout={{
                barmode: 'group',
                yaxis: { title: { text: 'Avg return vs SPY (%)' }, gridcolor: '#F1F5F9' },
                legend: { orientation: 'h', y: -0.2 },
                margin: { t: 30, b: 50, l: 50, r: 20 },
              }}
            />
          ) : (
            <p className="alert info">No rated, evaluated predictions at this horizon yet.</p>
          )}
        </div>
        <div>
          <div className="chart-title">Does a higher APEX score go with beating SPY? · day by day</div>
          {anyTrend ? (
            <PlotlyChart
              label="Rolling relationship between APEX score and beating SPY, per group"
              height={320}
              data={cards.flatMap(({ name, card }) => {
                const t = [...card.trend].sort((a, c) => a.date.localeCompare(c.date));
                const x = t.map((p) => p.date);
                const y = t.map((p) => p.value ?? 0);
                const color = GROUP_COLORS[name] ?? '#94A3B8';
                return [
                  {
                    type: 'scatter' as const,
                    mode: 'markers' as const,
                    x,
                    y,
                    name: `${name} (each day)`,
                    showlegend: false,
                    marker: { size: 6, color, opacity: 0.35 },
                  },
                  ...(t.length >= 2
                    ? [
                        {
                          type: 'scatter' as const,
                          mode: 'lines' as const,
                          x,
                          y: rollingMean(y),
                          name,
                          line: { color, width: 2.5 },
                        },
                      ]
                    : []),
                ];
              })}
              layout={{
                yaxis: { title: { text: 'Score vs result (−1 to +1)' }, range: [-1, 1], gridcolor: '#F1F5F9' },
                xaxis: { title: { text: 'Prediction date' } },
                legend: { orientation: 'h', y: -0.3 },
                margin: { t: 30, b: 50, l: 60, r: 20 },
              }}
            />
          ) : (
            <p className="alert info">Needs at least 10 stocks scored on the same day.</p>
          )}
        </div>
      </div>
      <History lookback={b.lookback_days} />
    </>
  );
}

const DEFAULT_LOOKBACK = 90;

/** How far back predictions count. The label follows the thumb; the page is re-scored only when it is released (or a key is pressed). */
function LookbackSlider({
  value,
  min,
  max,
  onCommit,
}: {
  value: number;
  min: number;
  max: number;
  onCommit: (v: number) => void;
}) {
  const [draft, setDraft] = useState(value);
  const [seen, setSeen] = useState(value);
  if (seen !== value) {
    setSeen(value);
    setDraft(value);
  }
  const commit = () => {
    if (draft !== value) onCommit(draft);
  };
  return (
    <div className="lookback card">
      <label htmlFor="lookback-range">
        Look-back window: <strong>last {draft} days</strong>
      </label>
      <input
        id="lookback-range"
        type="range"
        min={min}
        max={max}
        step={1}
        value={draft}
        aria-valuetext={`last ${draft} days`}
        onChange={(e) => setDraft(Number(e.target.value))}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
      />
      <span className="muted lookback-hint">
        Counts forecasts made in the last N calendar days. A shorter window shows recent behaviour; a longer one gives
        more forecast dates to judge by.
      </span>
      {value !== DEFAULT_LOOKBACK && (
        <button className="btn small" onClick={() => onCommit(DEFAULT_LOOKBACK)}>
          Reset to {DEFAULT_LOOKBACK}
        </button>
      )}
    </div>
  );
}

export default function Page() {
  const [tab, setTab] = useState<'pred' | 'plans'>('pred');
  const [sp, setSp] = useSearchParams();
  const asked = Number(sp.get('lookback'));
  const lookback = Number.isInteger(asked) && asked >= 14 && asked <= 365 ? asked : DEFAULT_LOOKBACK;
  const q = useQuery({
    queryKey: ['validation-board', lookback],
    queryFn: () => api.get<Board>('/validation-board', { query: { lookback_days: lookback } }),
    staleTime: 300_000,
    placeholderData: keepPreviousData,
  });
  const setLookback = (v: number) =>
    setSp(
      (prev) => {
        const n = new URLSearchParams(prev);
        if (v === DEFAULT_LOOKBACK) n.delete('lookback');
        else n.set('lookback', String(v));
        return n;
      },
      { replace: true },
    );
  return (
    <div className="val">
      <header className="page-header">
        <div>
          <h1>
            <Icon name="track_changes" size={26} /> APEX Prediction Validation
          </h1>
          <p className="muted">
            System version: <code>{q.data?.system_version ?? '—'}</code> · Scores predictions after they mature ·
            Detailed diagnostics: <Link to="/validation-qa">Validation QA</Link> (admin)
          </p>
        </div>
      </header>
      <CapBanner />
      <div className="tabs" role="tablist" aria-label="Section">
        {(
          [
            ['pred', 'Predictions'],
            ['plans', 'Plans & Simulation'],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            className={`tab${tab === k ? ' active' : ''}`}
            onClick={() => setTab(k)}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === 'pred' && (
        <LookbackSlider
          value={lookback}
          min={q.data?.min_lookback_days ?? 14}
          max={q.data?.max_lookback_days ?? 365}
          onCommit={setLookback}
        />
      )}
      {tab === 'plans' ? (
        <PlansTab />
      ) : q.isLoading ? (
        <p className="muted" role="status">
          Scoring…
        </p>
      ) : q.isError || !q.data ? (
        <ErrorNotice error={q.error} />
      ) : (
        <PredictionsTab b={q.data} />
      )}
    </div>
  );
}
