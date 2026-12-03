import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import { Icon } from '@/components/Icon';
import { PlotlyChart } from '@/components/PlotlyChart';
import { DataTable, ErrorNotice, type Column } from '@/components/ui';
import {
  PROB_BUCKETS,
  parseVerdict,
  predIcon,
  predTone,
  probValues,
  REC_CLASS,
  REC_LABEL,
  scoreArrow,
  scoreTone,
  type BoardRow,
} from './helpers';

type S = components['schemas'];
type Drill = S['DrillResponse'];
type Prices = S['PriceSeries'];
type Hist = S['BoardHistoryRow'];

const f2 = (v: number | null | undefined) => (v !== null && v !== undefined ? v.toFixed(2) : '—');
const TONE_COLOR: Record<string, string> = {
  success: '#059669',
  warning: '#D97706',
  danger: '#DC2626',
  neutral: '#6B7280',
};

function Section({
  title,
  icon,
  open = true,
  children,
}: {
  title: string;
  icon: string;
  open?: boolean;
  children: React.ReactNode;
}) {
  return (
    <details className="card sect" open={open}>
      <summary>
        <Icon name={icon} size={16} /> {title}
      </summary>
      <div style={{ marginTop: 10 }}>{children}</div>
    </details>
  );
}

function PriceChart({ ticker }: { ticker: string }) {
  const [period, setPeriod] = useState<'1mo' | '3mo' | '6mo' | '1y'>('6mo');
  const q = useQuery({
    queryKey: ['pred-prices', ticker, period],
    queryFn: () => api.get<Prices>(`/predictions-board/${encodeURIComponent(ticker)}/prices`, { query: { period } }),
    staleTime: 300_000,
  });
  return (
    <>
      <div className="period" role="radiogroup" aria-label="Period">
        {(['1mo', '3mo', '6mo', '1y'] as const).map((p) => (
          <label key={p}>
            <input type="radio" name={`period-${ticker}`} checked={period === p} onChange={() => setPeriod(p)} /> {p}
          </label>
        ))}
      </div>
      {q.isLoading ? (
        <p className="muted" role="status">
          Loading price history…
        </p>
      ) : q.isError ? (
        <ErrorNotice error={q.error} />
      ) : !q.data?.available ? (
        <p className="alert info">No price history available for {ticker}.</p>
      ) : (
        <PlotlyChart
          label={`Price chart for ${ticker}`}
          height={480}
          data={[
            {
              x: q.data.dates,
              y: q.data.close,
              type: 'scatter',
              mode: 'lines',
              name: 'Close',
              line: { color: '#2563EB', width: 2 },
            },
            {
              x: q.data.dates,
              y: q.data.sma20,
              type: 'scatter',
              mode: 'lines',
              name: 'SMA20',
              line: { color: '#D97706', width: 1, dash: 'dot' },
            },
            {
              x: q.data.dates,
              y: q.data.sma50,
              type: 'scatter',
              mode: 'lines',
              name: 'SMA50',
              line: { color: '#7C3AED', width: 1, dash: 'dot' },
            },
            {
              x: q.data.dates,
              y: q.data.sma200,
              type: 'scatter',
              mode: 'lines',
              name: 'SMA200',
              line: { color: '#6B7280', width: 1, dash: 'dot' },
            },
            {
              x: q.data.dates,
              y: q.data.volume,
              type: 'bar',
              name: 'Volume',
              yaxis: 'y2',
              showlegend: false,
              marker: {
                color: q.data.close.map((c, i) => ((c ?? 0) >= (q.data.open[i] ?? 0) ? '#059669' : '#DC2626')),
              },
            },
            {
              x: q.data.dates,
              y: q.data.rsi14,
              type: 'scatter',
              mode: 'lines',
              name: 'RSI14',
              yaxis: 'y3',
              showlegend: false,
              line: { color: '#2563EB', width: 1.5 },
            },
          ]}
          layout={{
            hovermode: 'x unified',
            legend: { orientation: 'h', y: 1.04 },
            xaxis: { rangeslider: { visible: false }, anchor: 'y3' },
            yaxis: { domain: [0.45, 1] },
            yaxis2: { domain: [0.3, 0.42], title: { text: 'Volume' } },
            yaxis3: { domain: [0, 0.25], range: [0, 100], title: { text: 'RSI (14)' } },
            shapes: [70, 30].map((y) => ({
              type: 'line',
              xref: 'paper',
              x0: 0,
              x1: 1,
              yref: 'y3',
              y0: y,
              y1: y,
              line: { color: y === 70 ? '#DC2626' : '#059669', width: 1, dash: 'dash' },
            })),
          }}
        />
      )}
    </>
  );
}

function ProbBlock({ row }: { row: BoardRow }) {
  const v = probValues(row);
  const up = (v[3] ?? 0) + (v[4] ?? 0);
  const down = (v[0] ?? 0) + (v[1] ?? 0);
  const flat = v[2] ?? 0;
  const order = [...PROB_BUCKETS].reverse();
  return (
    <div className="twocol">
      <PlotlyChart
        label="Return probability distribution"
        height={260}
        data={order.map((b) => ({
          type: 'bar' as const,
          orientation: 'h' as const,
          y: [`${b.label}  ${b.range}`],
          x: [(row[b.key] as number | null | undefined) ?? 0],
          marker: { color: b.color },
          text: [`<b>${((row[b.key] as number | null | undefined) ?? 0).toFixed(2)}%</b>`],
          textposition: 'outside' as const,
          showlegend: false,
        }))}
        layout={{
          margin: { l: 10, r: 65, t: 30, b: 10 },
          xaxis: { range: [0, 120], showgrid: false, showticklabels: false, zeroline: false },
          yaxis: { showgrid: false },
          bargap: 0.3,
          title: {
            text: `Bullish <b>${up.toFixed(2)}%</b>   ·   Flat <b>${flat.toFixed(2)}%</b>   ·   Bearish <b>${down.toFixed(2)}%</b>`,
            x: 0,
            xanchor: 'left',
            font: { size: 12 },
          },
        }}
      />
      <div className="chips">
        <div className="badge success">
          <Icon name="trending_up" size={15} /> Bullish {up.toFixed(2)}%
        </div>
        <div className="badge neutral">
          <Icon name="trending_flat" size={15} /> Flat {flat.toFixed(2)}%
        </div>
        <div className="badge danger">
          <Icon name="trending_down" size={15} /> Bearish {down.toFixed(2)}%
        </div>
      </div>
    </div>
  );
}

function RadarBlock({ row }: { row: BoardRow }) {
  const cats = ['Fundamentals', 'Valuation', 'Research', 'Macro', 'News Sentiment'];
  const vals = [row.fundamental_score, row.valuation_score, row.research_score, row.macro_score, row.news_score].map(
    (x) => x ?? 0,
  );
  const breakdown: [string, number | null | undefined][] = [
    ['Composite Score', row.composite_score],
    ['Fundamentals', row.fundamental_score],
    ['Valuation', row.valuation_score],
    ['Analyst Research', row.research_score],
    ['Macro Environment', row.macro_score],
    ['News Sentiment', row.news_score],
  ];
  return (
    <div className="twocol half">
      <PlotlyChart
        label="Score radar"
        height={240}
        data={[
          {
            type: 'scatterpolar',
            r: [...vals, vals[0] ?? 0],
            theta: [...cats, cats[0] as string],
            fill: 'toself',
            fillcolor: 'rgba(37, 99, 235, 0.12)',
            line: { color: '#2563EB', width: 2 },
          },
        ]}
        layout={{
          margin: { l: 20, r: 20, t: 20, b: 20 },
          showlegend: false,
          polar: { radialaxis: { visible: true, range: [0, 10] } },
        }}
      />
      <div>
        <p style={{ fontSize: '0.82rem', fontWeight: 700, marginBottom: 8 }}>Score Breakdown</p>
        {breakdown.map(([lbl, val]) => {
          const tone = scoreTone(val);
          return (
            <div className="sbar" key={lbl}>
              <span className="lbl">{lbl}</span>
              <div className="track">
                <div
                  className="fill"
                  style={{
                    width: `${val !== null && val !== undefined ? Math.min(100, (val / 10) * 100).toFixed(2) : 0}%`,
                    background: TONE_COLOR[tone],
                  }}
                />
              </div>
              <span className="val" style={{ color: TONE_COLOR[tone] }}>
                {f2(val)}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

const AGENTS: [string, string, string, string, string][] = [
  ['FUNDAMENTALS', 'Earnings, balance sheet & margins', 'chen_verdict', '#2563EB', ''],
  ['VALUATION', 'DCF intrinsic value & margin of safety', 'malhotra_verdict', '#DC2626', 'val'],
  ['RESEARCH', 'Analyst targets & broker coverage', 'webb_verdict', '#7C3AED', ''],
  ['MACRO', 'Interest rates, inflation & regime', 'varga_verdict', '#D97706', ''],
  ['NEWS', 'Sentiment & recent headlines', 'park_verdict', '#059669', ''],
];
const VAL_STYLE: Record<string, [string, string]> = {
  UNDERVALUED: ['#059669', 'UNDERVALUED'],
  FAIRLY_VALUED: ['#D97706', 'FAIRLY VALUED'],
  OVERVALUED: ['#DC2626', 'OVERVALUED'],
};

function AgentPanel({ d }: { d: Drill }) {
  const panel = d.panel ?? {};
  if (!['chen_verdict', 'malhotra_verdict', 'webb_verdict', 'varga_verdict', 'park_verdict'].some((k) => panel[k])) {
    return <p className="muted">Agent panel summary not available for this prediction.</p>;
  }
  const vs = d.valuation_label ? VAL_STYLE[d.valuation_label] : undefined;
  return (
    <>
      <div className="panel5">
        {AGENTS.map(([name, desc, key, color, extra]) => {
          const { score, text } = parseVerdict(panel[key] ?? '—');
          return (
            <div
              className="agent"
              key={name}
              style={{ borderColor: `${color}44`, borderTopColor: color, background: `${color}08` }}
            >
              <div className="top">
                <span className="nm2" style={{ color }}>
                  {name}
                </span>
                <span>
                  {score && (
                    <span
                      style={{
                        background: `${color}22`,
                        color,
                        padding: '2px 8px',
                        borderRadius: 10,
                        fontWeight: 700,
                        fontSize: '0.78rem',
                      }}
                    >
                      {score}/10
                    </span>
                  )}
                  {extra === 'val' && vs && (
                    <span
                      style={{
                        background: `${vs[0]}22`,
                        color: vs[0],
                        padding: '2px 8px',
                        borderRadius: 10,
                        fontWeight: 700,
                        fontSize: '0.72rem',
                        marginLeft: 4,
                      }}
                    >
                      {vs[1]}
                    </span>
                  )}
                </span>
              </div>
              <div className="ds">{desc}</div>
              <div className="vd">{text}</div>
            </div>
          );
        })}
      </div>
      {panel['key_debate'] && (
        <div className="debate">
          <b>Key debate:</b> {panel['key_debate']}
        </div>
      )}
    </>
  );
}

function WhyChanged({ d }: { d: Drill }) {
  const c = d.why_changed;
  if (!c) return <p className="muted">Not enough prediction history yet to show a day-over-day breakdown.</p>;
  const net = c.net_change;
  return (
    <>
      <div style={{ fontSize: '0.85rem', marginBottom: 10 }}>
        <b>
          {c.yesterday.recommendation} {f2(c.yesterday.composite_score)}
        </b>{' '}
        ({c.yesterday.as_of_date}) &nbsp;→&nbsp;{' '}
        <b>
          {c.today.recommendation} {f2(c.today.composite_score)}
        </b>{' '}
        ({c.today.as_of_date})
      </div>
      {c.breakdown.map((b) => {
        const color = b.contribution > 0 ? '#059669' : b.contribution < 0 ? '#DC2626' : '#6B7280';
        return (
          <div className="change-row" key={b.source}>
            <span className="n" style={{ color }}>
              {b.contribution > 0 ? '+' : ''}
              {b.contribution.toFixed(2)}
            </span>
            <span className="s">{b.source}</span>
            <span className="r">{b.rationale || '—'}</span>
          </div>
        );
      })}
      {net !== null && net !== undefined && (
        <p
          style={{
            marginTop: 10,
            fontSize: '0.85rem',
            fontWeight: 800,
            color: net > 0 ? '#059669' : net < 0 ? '#DC2626' : '#6B7280',
          }}
        >
          Net change: {net > 0 ? '+' : ''}
          {net.toFixed(2)}
        </p>
      )}
      {!c.weights_available && (
        <p className="muted" style={{ fontSize: '0.8rem' }}>
          Exact weight mix wasn&apos;t recorded for one of these days — showing an approximate breakdown using base
          weights.
        </p>
      )}
    </>
  );
}

const HIST_COLS: Column<Hist>[] = [
  { key: 'd', header: 'Prediction Date', render: (r) => r.as_of_date ?? '—', sortValue: (r) => r.as_of_date ?? null },
  { key: 'h', header: 'Forecast Horizon', render: (r) => (r.horizon_days ? `${r.horizon_days}d` : '—') },
  { key: 'rec', header: 'Recommendation', render: (r) => r.recommendation ?? '—' },
  { key: 'p', header: 'Sentiment', render: (r) => r.prediction ?? '—' },
  { key: 'c', header: 'Composite Score', align: 'right', render: (r) => f2(r.composite_score) },
  { key: 'v', header: 'Conviction', align: 'right', render: (r) => f2(r.conviction_score) },
  { key: 's', header: 'Status', render: (r) => r.evaluation_status ?? 'pending' },
  { key: 'o', header: 'Outcome', render: (r) => r.outcome ?? '—' },
];

export function DrillDown({ ticker, date, onClose }: { ticker: string; date: string | null; onClose: () => void }) {
  const q = useQuery({
    queryKey: ['pred-drill', ticker, date],
    queryFn: () => api.get<Drill>(`/predictions-board/${encodeURIComponent(ticker)}`, { query: { as_of: date } }),
  });
  if (q.isLoading) {
    return (
      <section className="drill">
        <p className="muted" role="status">
          Loading {ticker}…
        </p>
      </section>
    );
  }
  if (q.isError || !q.data) {
    const notFound = q.error instanceof ApiError && q.error.status === 404;
    return (
      <section className="drill">
        {notFound ? (
          <p className="alert warning">
            No predictions found for {ticker} on {date ?? 'any date'}.
          </p>
        ) : (
          <ErrorNotice error={q.error} />
        )}
        <button className="btn small" onClick={onClose}>
          Clear selection
        </button>
      </section>
    );
  }
  const d = q.data;
  const row = d.rows[0] as BoardRow & Drill['rows'][number];
  const pt = row.pt_mean;
  const cp = row.start_price;
  const upside = pt && cp && cp > 0 ? ((pt - cp) / cp) * 100 : null;
  const hasP = PROB_BUCKETS.some((b) => row[b.key] !== null && row[b.key] !== undefined);
  const edge = row.edge;
  const edgeOk = edge && edge.accuracy !== null && edge.accuracy !== undefined && edge.accuracy >= 0.52;
  const scoreCards: [string, number | null | undefined, string][] = [
    ['Fundamentals', row.fundamental_score, `Snapshot score: ${row.snapshot_fundamentals_score ?? '—'}`],
    [
      'Analyst Research',
      row.research_score,
      pt ? `Price target: $${pt.toFixed(2)} ${upside !== null ? `(+${upside.toFixed(2)}%)` : ''}` : 'Price target: —',
    ],
    ['Macro Environment', row.macro_score, 'Interest rates, inflation, risk regime'],
    ['News Sentiment', row.news_score, `Sentiment score: ${row.snapshot_news_score ?? '—'}`],
  ];
  return (
    <section className="drill" aria-label={`Drill-down for ${ticker}`}>
      <h2 className="card-title">
        Drill-down: {d.company_name ? `${ticker} — ${d.company_name}` : ticker}{' '}
        <span className="badge purple">Detail View</span>
      </h2>
      <button className="btn small" onClick={onClose} style={{ marginBottom: 10 }}>
        <Icon name="close" size={14} /> Close
      </button>
      {d.own_private_horizons.length > 0 && (
        <p className="muted" style={{ fontSize: '0.8rem' }}>
          <Icon name="chat_bubble" size={12} /> You also have your own chat forecast on {ticker} for{' '}
          {d.own_private_horizons.map((h) => `${h}d`).join(', ')} — not shown here, since this view is the shared call
          everyone sees; ask about it in chat to see your own.
        </p>
      )}
      <div className="drill-head">
        <span className="big">{ticker}</span>
        {d.company_name && (
          <span className="nm" style={{ fontSize: '1rem' }}>
            {d.company_name}
          </span>
        )}
        <span className={`badge ${row.recommendation ? (REC_CLASS[row.recommendation] ?? 'neutral') : 'neutral'}`}>
          {row.recommendation ? (REC_LABEL[row.recommendation] ?? row.recommendation) : ''}
        </span>
        <span className={`badge ${predTone(row.prediction)}`}>
          {predIcon(row.prediction)} {row.prediction ?? ''}
        </span>
        <span className="badge primary">⏱ {row.horizon_days ? `${row.horizon_days}d` : '—'}</span>
        {row.conviction_score !== null && row.conviction_score !== undefined && (
          <span className="badge neutral">Conviction {row.conviction_score.toFixed(2)}/10</span>
        )}
        {row.composite_score !== null && row.composite_score !== undefined && (
          <span className="badge purple">Composite Score {row.composite_score.toFixed(2)}</span>
        )}
      </div>

      <Section title="Reasoning" icon="notes">
        <div className="reasoning">{row.reasoning || '—'}</div>
        <p className="muted" style={{ fontSize: '0.8rem', marginTop: 6 }}>
          Model: <b>{row.model_name ?? '—'}</b> ({row.model_provider ?? '—'}) · Changed from previous:{' '}
          {row.changed_from_previous ? 'Yes' : 'No'}
          {row.previous_prediction ? `  · Prev: ${row.previous_prediction}` : ''}
        </p>
      </Section>

      <Section title="Inputs at Prediction Time" icon="bar_chart">
        <div className="inputs">
          {scoreCards.map(([label, score, detail]) => (
            <div className="input-card" key={label}>
              <div className="l">{label}</div>
              <div className="v" style={{ color: TONE_COLOR[scoreTone(score)] }}>
                {score !== null && score !== undefined ? Math.trunc(score) : '—'}
                <span style={{ fontSize: '1rem' }}>{scoreArrow(score)}</span>
              </div>
              <div className="d">{detail}</div>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Price Chart" icon="trending_up">
        <PriceChart ticker={ticker} />
      </Section>

      <Section title="Return Probability Distribution" icon="insights">
        {hasP ? (
          <ProbBlock row={row} />
        ) : (
          <p className="alert info">Probability distribution data not available for this prediction.</p>
        )}
      </Section>

      <Section title="Score Radar" icon="track_changes" open={false}>
        <RadarBlock row={row} />
      </Section>

      <Section title="Agent Panel" icon="account_balance">
        <AgentPanel d={d} />
      </Section>

      <Section title="Why did it change?" icon="search" open={false}>
        <WhyChanged d={d} />
      </Section>

      <Section
        title={`Historical Predictions — ${d.company_name ? `${ticker} (${d.company_name})` : ticker}`}
        icon="calendar_month"
        open={false}
      >
        {d.history.length === 0 ? (
          <p className="alert info">No prediction history found for {ticker}.</p>
        ) : (
          <DataTable
            rows={d.history}
            columns={HIST_COLS}
            rowKey={(r) =>
              `${r.as_of_date}-${r.horizon_days}-${r.recommendation}-${r.evaluation_status}-${r.composite_score}`
            }
          />
        )}
      </Section>

      <Section title="Edge & Validation Data" icon="track_changes" open={false}>
        {edge ? (
          <div className={`edgebox ${edgeOk ? 'success' : 'warning'}`}>
            <b>{row.horizon_days}d horizon</b> · Segment: {row.risk_segment || 'all'} · Directional accuracy:{' '}
            <b style={{ color: edgeOk ? '#059669' : '#D97706' }}>
              {edge.accuracy !== null && edge.accuracy !== undefined ? `${(edge.accuracy * 100).toFixed(2)}%` : '—'}
            </b>{' '}
            · n={edge.n}
            {!edgeOk && ' (⚠ below baseline)'}
          </div>
        ) : (
          <p className="alert info">
            No validation metrics available for this horizon/segment. Run the evaluation pipeline to generate accuracy
            data.
          </p>
        )}
        <p className="muted" style={{ marginTop: 8, fontSize: '0.78rem' }}>
          For full validation history, visit the <Link to="/validation">Validation page</Link>.
        </p>
      </Section>
    </section>
  );
}
