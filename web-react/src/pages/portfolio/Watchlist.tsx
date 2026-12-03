import { useState } from 'react';
import { api } from '@/api/client';
import { Alert, Card, ErrorNotice, Metric, Spinner } from '@/components/ui';
import { usePfMutation, useWatchlist } from './api';
import { Field, Flash } from './parts';

export function WatchlistSection() {
  const q = useWatchlist();
  const [search, setSearch] = useState('');
  const [missing, setMissing] = useState(false);
  const [input, setInput] = useState('');
  const [flash, setFlash] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: 'warning' | 'info'; text: string } | null>(null);
  const add = usePfMutation(
    () =>
      api.post<{ added: string[]; warning?: string | null; total: number }>('/watchlist', {
        tickers: input
          .split(',')
          .map((t) => t.trim().toUpperCase())
          .filter(Boolean),
      }),
    (r) => {
      setNotice(null);
      if (r.warning) setNotice({ kind: 'warning', text: r.warning });
      if (r.added.length) {
        setFlash(`Added: ${r.added.join(', ')}`);
        setInput('');
      } else if (!r.warning) setNotice({ kind: 'info', text: 'All tickers already in watchlist.' });
    },
  );
  const remove = usePfMutation((t: string) => api.delete(`/watchlist/${encodeURIComponent(t)}`));
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  const all = q.data.items;
  const cap = q.data.cap;
  const shown = all.filter(
    (t) => (!search || t.ticker.includes(search.toUpperCase())) && (!missing || !t.has_fundamentals),
  );
  const used = Math.floor((all.length / cap) * 100);
  const doAdd = () => {
    if (!input.split(',').some((t) => t.trim()))
      return setNotice({ kind: 'warning', text: 'Enter at least one ticker.' });
    add.mutate(undefined);
  };
  return (
    <div className="stack">
      <Flash message={flash} onDismiss={() => setFlash(null)} />
      <div className="grid cols-3">
        <Metric label="With Fundamentals" value={all.filter((t) => t.has_fundamentals).length} />
        <Metric label="With Predictions" value={all.filter((t) => t.has_prediction).length} />
        <div>
          <label htmlFor="wl-cap">
            Capacity: {all.length}/{cap} ({used}%)
          </label>
          <progress id="wl-cap" value={all.length} max={cap} style={{ width: '100%' }} />
        </div>
      </div>
      <div className="pf-toolbar">
        <Field label="Search tickers">
          {(id) => (
            <input id={id} placeholder="Type to filter…" value={search} onChange={(e) => setSearch(e.target.value)} />
          )}
        </Field>
        <label>
          <input type="checkbox" checked={missing} onChange={(e) => setMissing(e.target.checked)} /> Show tickers
          missing fundamentals
        </label>
      </div>
      <Card title={`Tickers · ${shown.length} shown`}>
        <div className="pf-tickers">
          {shown.map((t) => (
            <div key={t.ticker} className="card pf-tile">
              <strong>{t.ticker}</strong>
              {t.company_name && (
                <div className="muted pf-hint" title={t.company_name}>
                  {t.company_name.length > 22 ? `${t.company_name.slice(0, 21).trimEnd()}…` : t.company_name}
                </div>
              )}
              <div>
                <span
                  className="pf-dot"
                  style={{ color: t.has_fundamentals ? 'var(--success)' : '#E2E8F0' }}
                  title={`Fundamentals: ${t.has_fundamentals ? 'in DB' : 'missing'}`}
                >
                  ●
                </span>
                <span
                  className="pf-dot"
                  style={{ color: t.has_research ? 'var(--primary)' : '#E2E8F0' }}
                  title={`Research: ${t.has_research ? 'in DB' : 'missing'}`}
                >
                  ●
                </span>
                <span
                  className="pf-dot"
                  style={{ color: t.has_prediction ? 'var(--purple)' : '#E2E8F0' }}
                  title={`Predictions: ${t.has_prediction ? 'in DB' : 'missing'}`}
                >
                  ●
                </span>
              </div>
              <button
                type="button"
                className="btn small"
                aria-label={`Remove ${t.ticker}`}
                title={`Remove ${t.ticker}`}
                onClick={() => remove.mutate(t.ticker, { onSuccess: () => setFlash(`Removed: ${t.ticker}`) })}
              >
                Remove
              </button>
            </div>
          ))}
          <div className="card pf-tile">
            <strong style={{ color: 'var(--primary)' }}>Add Ticker</strong>
            <Field label="Ticker or company name">
              {(id) => (
                <input id={id} placeholder="NVDA or Nvidia" value={input} onChange={(e) => setInput(e.target.value)} />
              )}
            </Field>
            <button type="button" className="btn small primary" disabled={add.isPending} onClick={doAdd}>
              Add
            </button>
          </div>
        </div>
        {shown.length === 0 && (
          <Alert kind="info">
            No tickers match your filter — the Add Ticker tile above still adds to the full watchlist.
          </Alert>
        )}
        {notice && <Alert kind={notice.kind}>{notice.text}</Alert>}
        <ErrorNotice error={add.error ?? remove.error} />
      </Card>
    </div>
  );
}
