import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Icon } from '@/components/Icon';
import { ErrorNotice, PageHeader } from '@/components/ui';
import { ActionItems, AllPredictions } from './Board';
import { DrillDown } from './Drill';
import './predictions.css';

type Board = components['schemas']['BoardResponse'];
const HORIZONS: Record<string, number | undefined> = { All: undefined, '5d': 5, '21d': 21, '63d': 63 };

function SystemStrip({ b }: { b: Board }) {
  const s = b.strip;
  const when = b.as_of_end ? `${b.as_of_date} → ${b.as_of_end}` : b.as_of_date;
  return (
    <div className="strip" aria-label="System status">
      <div className="grp">
        <span className={`dot ${s.has_predictions ? 'tone-success' : 'tone-danger'}`} aria-hidden="true" />
        <span>{s.has_predictions ? `Predictions available for ${when}` : `No predictions for ${when}`}</span>
        <span>|</span>
        <span>
          Last run: <b>{s.last_run ?? '—'}</b>
        </span>
        <span>·</span>
        <span>
          <b>{s.predictions_today}</b> predictions today
        </span>
        <span>·</span>
        <span>
          <b>{s.system_version || 'v1.0'}</b>
        </span>
      </div>
      <div className="grp" style={{ fontSize: '0.78rem' }}>
        <span>
          Coverage:{' '}
          <b>
            {s.coverage_today}/{s.total_tickers}
          </b>{' '}
          tickers
        </span>
        <span>·</span>
        <span>
          Matured: <b>{s.matured}</b>
        </span>
        <span>·</span>
        <span>
          Brier Score (5d): <b>{s.brier_5d !== null && s.brier_5d !== undefined ? s.brier_5d.toFixed(2) : '—'}</b>
        </span>
      </div>
    </div>
  );
}

export default function Page() {
  const [sp, setSp] = useSearchParams();
  const asOf = sp.get('date') ?? '';
  const asOfEnd = sp.get('to') ?? '';
  const [rangeMode, setRangeMode] = useState(!!sp.get('to'));
  const horizon = sp.get('h') ?? 'All';
  const trigger = sp.get('trigger') ?? 'All';
  const conv = Number(sp.get('conv') ?? 0) || 0;
  const hideLow = sp.get('low') === '1';
  const drillTicker = sp.get('ticker');
  const drillDate = sp.get('ddate');
  const [convInput, setConvInput] = useState(conv);
  const set = (k: string, v: string | null) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        if (v === null || v === '') n.delete(k);
        else n.set(k, v);
        return n;
      },
      { replace: true },
    );

  useEffect(() => {
    if (convInput === conv) return;
    const t = setTimeout(() => set('conv', convInput ? String(convInput) : null), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [convInput]);

  const q = useQuery({
    queryKey: ['predictions-board', asOf, asOfEnd, horizon, trigger, conv, hideLow],
    placeholderData: keepPreviousData,
    queryFn: () =>
      api.get<Board>('/predictions-board', {
        query: {
          as_of: asOf || undefined,
          as_of_end: asOfEnd && asOf ? asOfEnd : undefined,
          horizon_days: HORIZONS[horizon],
          trigger,
          min_conviction: conv,
          hide_low_edge: hideLow,
        },
      }),
  });
  const openDrill = (t: string, d: string | null) => {
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        n.set('ticker', t);
        if (d) n.set('ddate', d);
        else n.delete('ddate');
        return n;
      },
      { replace: true },
    );
  };
  const closeDrill = () =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        n.delete('ticker');
        n.delete('ddate');
        return n;
      },
      { replace: true },
    );

  const b = q.data;
  const latest = b?.latest_as_of_date;
  const today = new Date().toISOString().slice(0, 10);
  const maxDate = latest && latest > today ? latest : today;
  return (
    <div className="preds">
      <PageHeader title="Predictions" subtitle="Forecasts for your holdings and watchlist" />
      <div className="controls">
        <div className="field">
          <label htmlFor="p-mode">Date filter</label>
          <select
            id="p-mode"
            value={rangeMode ? 'range' : 'single'}
            onChange={(e) => {
              const r = e.target.value === 'range';
              setRangeMode(r);
              if (!r) set('to', null);
            }}
            title="Show one prediction date, or every date in a range (latest prediction per ticker and horizon)"
          >
            <option value="single">Single date</option>
            <option value="range">Date range</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="p-date">{rangeMode ? 'From' : 'Prediction date'}</label>
          <input
            id="p-date"
            type="date"
            value={asOf || b?.as_of_date || ''}
            max={rangeMode && asOfEnd ? asOfEnd : maxDate}
            onChange={(e) => set('date', e.target.value || null)}
            title={rangeMode ? 'First prediction date to include' : 'Show predictions for this date'}
          />
        </div>
        {rangeMode && (
          <div className="field">
            <label htmlFor="p-to">To</label>
            <input
              id="p-to"
              type="date"
              value={asOfEnd || b?.as_of_end || b?.as_of_date || ''}
              min={asOf || b?.as_of_date || undefined}
              max={maxDate}
              onChange={(e) => set('to', e.target.value || null)}
              title="Last prediction date to include"
            />
          </div>
        )}
        <div className="field">
          <label htmlFor="p-h">Horizon</label>
          <select
            id="p-h"
            value={horizon}
            onChange={(e) => set('h', e.target.value === 'All' ? null : e.target.value)}
            title="Filter by prediction horizon"
          >
            {Object.keys(HORIZONS).map((h) => (
              <option key={h}>{h}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="p-t">Trigger</label>
          <select
            id="p-t"
            value={trigger}
            onChange={(e) => set('trigger', e.target.value === 'All' ? null : e.target.value)}
            title="Filter by how the prediction was triggered"
          >
            {['All', 'scheduled', 'event'].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="p-c">Min Conviction Score: {convInput.toFixed(1)}</label>
          <input
            id="p-c"
            type="range"
            min={0}
            max={10}
            step={0.5}
            value={convInput}
            onChange={(e) => setConvInput(Number(e.target.value))}
            title="Minimum conviction score (0 = show all)"
          />
        </div>
        <div className="field">
          <label title="Hide predictions where validation accuracy < 52%">
            <input type="checkbox" checked={hideLow} onChange={(e) => set('low', e.target.checked ? '1' : null)} /> Hide
            low-edge segments
          </label>
        </div>
        <button className="btn" onClick={() => void q.refetch()} disabled={q.isFetching}>
          <Icon name="refresh" size={16} /> Refresh
        </button>
      </div>

      {q.isLoading && (
        <p className="muted" role="status">
          Loading predictions…
        </p>
      )}
      {q.isError && <ErrorNotice error={q.error} />}
      {b && (
        <>
          <SystemStrip b={b} />
          {drillTicker && (
            <DrillDown key={`${drillTicker}-${drillDate}`} ticker={drillTicker} date={drillDate} onClose={closeDrill} />
          )}
          <details className="card sect" open>
            <summary>
              Action Items <span className="badge-note">your holdings + watchlist</span>
            </summary>
            <ActionItems rows={b.rows} onOpen={openDrill} />
          </details>
          <details className="card sect" open>
            <summary>
              All Portfolio Predictions{' '}
              <span className="badge-note">{b.rows.length} rows · your holdings + watchlist</span>
            </summary>
            <AllPredictions rows={b.rows} onOpen={openDrill} />
          </details>
          {b.opportunity_tickers > 0 && (
            <p className="muted" style={{ fontSize: '0.8rem' }}>
              {b.opportunity_tickers} trending-discovery ticker(s) analyzed for{' '}
              {b.as_of_end ? `${b.as_of_date} → ${b.as_of_end}` : b.as_of_date} — see the Opportunity Engine page for
              these, ranked against your portfolio.
            </p>
          )}
          <p>
            <Link to="/opportunities">
              <Icon name="rocket_launch" size={16} /> New opportunities, ranked against your portfolio
            </Link>
          </p>
        </>
      )}
    </div>
  );
}
