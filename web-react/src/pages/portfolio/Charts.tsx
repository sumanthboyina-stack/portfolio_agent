import { useState } from 'react';
import type { Data } from 'plotly.js';
import { Alert, EmptyState, ErrorNotice, Metric, Spinner } from '@/components/ui';
import { PlotlyChart } from '@/components/PlotlyChart';
import { signClass } from '@/lib/format';
import { useTrend, type Holding, type HoldingsResponse } from './api';
import { DASH, fmtMoney, fmtPct, titleCase } from './fmt';

// web/components/portfolio_charts.py: validated categorical palette, 8 slots, never cycled; the rest fold into Other.
const PALETTE = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#4a3aa7', '#e34948'];
const OTHER = '#9CA3AF';
const MAX_SLICES = 7;

interface Row {
  sector: string;
  value: number;
  pct: number;
  tickers: string[];
}
interface Breakdown {
  total: number;
  rows: Row[];
  unvalued: number;
}

/** label_breakdown() of portfolio_view: value by a holding field; no value for the field groups under "Unclassified". */
export function labelBreakdown(items: Holding[], field: 'asset_class' | 'instrument_type'): Breakdown {
  const valued = items.filter((h) => h.current_value !== null && h.current_value !== undefined && h.ticker);
  const groups = new Map<string, { value: number; tickers: Set<string> }>();
  for (const h of valued) {
    const raw = h[field];
    const label = raw ? titleCase(raw) : 'Unclassified';
    const g = groups.get(label) ?? { value: 0, tickers: new Set<string>() };
    g.value += h.current_value ?? 0;
    g.tickers.add(h.ticker.toUpperCase());
    groups.set(label, g);
  }
  const total = [...groups.values()].reduce((s, g) => s + g.value, 0);
  const rows = [...groups.entries()]
    .map(([sector, g]) => ({
      sector,
      value: Math.round(g.value * 100) / 100,
      pct: total ? Math.round((g.value / total) * 10000) / 100 : 0,
      tickers: [...g.tickers].sort(),
    }))
    .sort((a, b) => b.value - a.value);
  return { total: Math.round(total * 100) / 100, rows, unvalued: items.length - valued.length };
}

export function AllocationCard({
  items,
  sector,
}: {
  items: Holding[];
  sector: HoldingsResponse['allocation'] | undefined;
}) {
  const [by, setBy] = useState<'Sector' | 'Asset class' | 'Instrument type'>('Sector');
  const b: Breakdown | undefined =
    by === 'Sector' ? sector : labelBreakdown(items, by === 'Asset class' ? 'asset_class' : 'instrument_type');
  return (
    <div className="stack">
      <div className="pf-radio" role="radiogroup" aria-label="Group by">
        {(['Sector', 'Asset class', 'Instrument type'] as const).map((g) => (
          <label key={g}>
            <input type="radio" name="alloc-group" checked={by === g} onChange={() => setBy(g)} /> {g}
          </label>
        ))}
      </div>
      {!b || b.rows.length === 0 || b.total <= 0 ? (
        <EmptyState>No valued positions to allocate.</EmptyState>
      ) : (
        <Donut b={b} by={by} />
      )}
    </div>
  );
}

function Donut({ b, by }: { b: Breakdown; by: string }) {
  const head = b.rows.slice(0, MAX_SLICES);
  const tail = b.rows.slice(MAX_SLICES);
  const labels = head.map((r) => r.sector);
  const values = head.map((r) => r.value);
  const colors = head.map((_, i) => PALETTE[i] ?? OTHER);
  if (tail.length) {
    labels.push(`Other (${tail.length} sectors)`);
    values.push(Math.round(tail.reduce((s, r) => s + r.value, 0) * 100) / 100);
    colors.push(OTHER);
  }
  const data: Data[] = [
    {
      type: 'pie',
      labels,
      values,
      hole: 0.58,
      sort: false,
      marker: { colors, line: { color: 'white', width: 2 } },
      textinfo: 'label+percent',
      hovertemplate: '<b>%{label}</b><br>$%{value:,.2f}  ·  %{percent}<extra></extra>',
    },
  ];
  const table = b.rows.map((r, i) => ({ r, color: i < 7 ? (PALETTE[i] ?? OTHER) : OTHER }));
  return (
    <div className="pf-alloc">
      <PlotlyChart
        data={data}
        height={380}
        label={`Allocation by ${by.toLowerCase()}`}
        layout={{
          showlegend: false,
          annotations: [
            {
              text: `<b>${fmtMoney(b.total).replace(/\.\d+$/, '')}</b><br>securities`,
              x: 0.5,
              y: 0.5,
              showarrow: false,
            },
          ],
        }}
      />
      <div>
        <table className="table">
          <tbody>
            {table.map(({ r, color }) => (
              <tr key={r.sector}>
                <td>
                  <span className="pf-swatch" style={{ background: color }} />
                  <strong>{r.sector}</strong>
                  <div className="muted pf-hint" style={{ marginLeft: 18 }}>
                    {r.tickers.slice(0, 6).join(', ')}
                    {r.tickers.length > 6 ? '…' : ''}
                  </div>
                </td>
                <td className="r">
                  <strong>{fmtMoney(r.value)}</strong>
                </td>
                <td className="r muted">{r.pct.toFixed(1)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted pf-hint">
          {by === 'Sector' &&
            b.rows.some((r) => r.sector === 'Unknown') &&
            'Unknown = no sector on the import and none in the cached universe data. '}
          {by !== 'Sector' &&
            b.rows.some((r) => r.sector === 'Unclassified') &&
            'Unclassified = not yet identified; correct it on the Accounts page. '}
          {b.unvalued > 0 && `${b.unvalued} unvalued position(s) excluded.`}
        </p>
      </div>
    </div>
  );
}

const PERIODS = ['1M', '3M', '6M', '1Y', 'All'] as const;
const TYPES = [
  ['all', 'All'],
  ['stocks', 'Stocks only'],
  ['funds', 'Funds only'],
] as const;
const VIEWS = [
  ['value', 'Value ($)'],
  ['gain', 'Unrealized gain/loss ($)'],
  ['change', 'Recorded value change (%)'],
  ['return', 'Investment return (%)'],
] as const;

export function PerformanceCard({ scope }: { scope: string }) {
  const [period, setPeriod] = useState<(typeof PERIODS)[number]>('3M');
  const [type, setType] = useState<(typeof TYPES)[number][0]>('all');
  const [view, setView] = useState<(typeof VIEWS)[number][0]>('value');
  const q = useTrend(scope, period, type);
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  const t = q.data;
  if (!t.has_history) {
    return (
      <Alert kind="info">
        No price history for this scope yet. The evening pipeline snapshots closing prices daily; history from before
        the per-account migration is only visible under All accounts.
      </Alert>
    );
  }
  const controls = (
    <div className="pf-toolbar">
      <div className="pf-radio" role="radiogroup" aria-label="Security type">
        {TYPES.map(([k, l]) => (
          <label key={k}>
            <input type="radio" name="trend-type" checked={type === k} onChange={() => setType(k)} /> {l}
          </label>
        ))}
      </div>
      <div className="pf-seg" role="group" aria-label="Performance period">
        {PERIODS.map((p) => (
          <button key={p} type="button" className="btn small" aria-pressed={period === p} onClick={() => setPeriod(p)}>
            {p}
          </button>
        ))}
      </div>
    </div>
  );
  if (t.dates.length === 0) {
    return (
      <div className="stack">
        {controls}
        <EmptyState>No history rows match this filter.</EmptyState>
      </div>
    );
  }
  const hasReturn = t.investment_return_pct.some((v) => v !== null);
  const views = VIEWS.filter(([k]) => k !== 'return' || hasReturn);
  const cur = views.some(([k]) => k === view) ? view : 'value';
  const series: Record<string, { y: (number | null)[]; name: string; color: string; fill?: boolean; pct: boolean }> = {
    value: { y: t.value, name: 'Recorded value', color: '#2563EB', pct: false },
    gain: { y: t.gain_abs, name: 'Unrealized gain/loss', color: '#059669', fill: true, pct: false },
    change: { y: t.recorded_change_pct, name: 'Recorded value change (incl. buys/sells)', color: '#2563EB', pct: true },
    return: { y: t.investment_return_pct, name: 'Investment return (flow-adjusted)', color: '#7C3AED', pct: true },
  };
  const s = series[cur];
  const last = t.dates.length - 1;
  const gain = t.gain_abs[last] ?? 0;
  const days = Math.round((Date.parse(t.window_end ?? '') - Date.parse(t.window_start ?? '')) / 86400000);
  const retVal = [...t.investment_return_pct].reverse().find((v) => v !== null) ?? null;
  const data: Data[] = s
    ? [
        {
          type: 'scatter',
          mode: 'lines',
          x: t.dates,
          y: s.y,
          name: s.name,
          connectgaps: false,
          line: { color: s.color, width: 2.5, shape: 'spline', smoothing: 0.4 },
          ...(s.fill ? { fill: 'tozeroy' as const, fillcolor: 'rgba(5,150,105,0.07)' } : {}),
          hovertemplate: s.pct
            ? '<b>%{x}</b><br>%{y:+.2f}%<extra></extra>'
            : '<b>%{x}</b><br>$%{y:,.2f}<extra></extra>',
        },
      ]
    : [];
  return (
    <div className="stack">
      {controls}
      <div className="pf-seg" role="group" aria-label="View">
        {views.map(([k, l]) => (
          <button key={k} type="button" className="btn small" aria-pressed={cur === k} onClick={() => setView(k)}>
            {l}
          </button>
        ))}
      </div>
      <PlotlyChart
        data={data}
        height={420}
        label={`Portfolio ${cur} over ${period}`}
        layout={{
          hovermode: 'x unified',
          showlegend: false,
          yaxis: {
            tickprefix: s?.pct ? '' : '$',
            ticksuffix: s?.pct ? '%' : '',
            tickformat: s?.pct ? '+.2f' : ',.0f',
            gridcolor: '#EEF2F7',
          },
        }}
      />
      <p className="pf-line">
        Selected window{' '}
        <b>
          {t.window_start} → {t.window_end}
        </b>{' '}
        · {days}d · {period}
        {' · '}Recorded value <b>{fmtMoney(t.value[last])}</b> · {fmtPct(t.recorded_change_pct[last], 2, true)} incl.
        buys/sells
        {' · '}Unrealized{' '}
        <b className={signClass(gain)}>
          {fmtMoney(gain, true)} ({fmtPct(t.gain_pct[last], 2, true)})
        </b>
      </p>
      {hasReturn ? (
        <>
          <div className="grid cols-4">
            <Metric
              label="Portfolio return"
              value={fmtPct(retVal, 2, true)}
              hint="Time-weighted return over the observed period. Deposits and withdrawals are separated from performance."
            />
            <Metric label="S&P 500" value={DASH} hint="Benchmark comparison is not available in this view yet." />
          </div>
          <p className="muted pf-hint">
            Return window: {t.return_start_date} → {t.return_end_date} · {t.return_intervals} observed intervals.
            {type === 'all'
              ? ` Ledger-recorded fees: ${fmtMoney(t.ledger_fees)}. Ledger cash included: ${fmtMoney(t.ledger_cash)} across ${t.ledger_cash_coverage} ledger-managed account(s).`
              : ' Security-type subset: account cash and ledger fees are excluded.'}
          </p>
        </>
      ) : (
        <Alert kind="info">Investment return needs at least two consecutive observed snapshots.</Alert>
      )}
      <p className="muted pf-hint">
        {t.return_method}
        {t.estimated_dates.length ? ` ${t.estimated_dates.length} estimated dates are excluded from returns.` : ''}{' '}
        Snapshot-managed accounts do not have historical cash or complete transaction-fee data; their return is based on
        observed security-share changes.{' '}
        {type === 'all'
          ? 'Ledger cash and transaction fees are included only for ledger-managed accounts. '
          : 'Security-type subset returns exclude account cash and ledger transaction fees. '}
      </p>
    </div>
  );
}
