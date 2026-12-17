import { useState } from 'react';
import { usePaged } from '@/api/usePaged';
import type { components } from '@/api/schema';
import { ErrorNotice } from '@/components/ui';
import { money } from '@/lib/format';
import { dist, hLabel, outcomeLabel, spct } from './helpers';

type Row = components['schemas']['EvaluatedRow'];

const COLS: { h: string; help: string }[] = [
  { h: 'Date', help: 'Date the prediction was made.' },
  {
    h: 'Group',
    help: 'Portfolio: you hold it · Watchlist: on your watchlist · Opportunities: found by APEX on its own. A ticker can be in more than one.',
  },
  { h: 'Ticker', help: '' },
  { h: 'Horizon', help: 'How many trading days ahead the prediction looked.' },
  { h: 'Predicted', help: 'Predicted direction: UP, DOWN, or FLAT.' },
  { h: 'Entry Price', help: 'Price at the time the prediction was made.' },
  { h: 'Pred Range %', help: 'Predicted return range (low – high) over the horizon.' },
  { h: 'Pred Price Range', help: 'Predicted return range converted to a dollar price window off the entry price.' },
  { h: 'Actual %', help: 'Actual realized return over the horizon.' },
  { h: 'Actual Price', help: 'Realized price at the end of the horizon.' },
  {
    h: 'Distribution',
    help: "Model's stated probability across 5 return buckets: ▼▼ strong down · ▼ moderate down · → flat · ▲ moderate up · ▲▲ strong up.",
  },
  { h: 'Bucket', help: 'Which of the 5 return buckets the actual return landed in.' },
  { h: 'Outcome', help: 'Whether the call was scored correct or wrong, and by how much.' },
  { h: 'Conviction', help: "Model's self-reported confidence in this call, 1 (low) – 10 (high)." },
  {
    h: 'Excess vs SPY',
    help: "Actual return minus the S&P 500's return over the same window. Positive = beat the market.",
  },
  {
    h: 'Source',
    help: 'Champion: the configured APEX model · Fallback: a backup model used because the champion failed that run · Legacy (random model): made before champion selection.',
  },
];

function cells(r: Row): string[] {
  const sp = r.start_price;
  const lo = r.predicted_return_low;
  const hi = r.predicted_return_high;
  const ar = r.actual_return;
  const known = (v: number | null | undefined): v is number => v !== null && v !== undefined;
  const have = sp !== null && sp !== undefined && sp > 0;
  return [
    r.date ?? '',
    r.group,
    r.ticker,
    hLabel(r.horizon_days),
    r.predicted_direction ?? '—',
    have ? money(sp) : '—',
    known(lo) && known(hi) ? `${spct(lo)} – ${spct(hi)}` : '—',
    have && known(lo) && known(hi) ? `${money(sp * (1 + lo / 100))} – ${money(sp * (1 + hi / 100))}` : '—',
    known(ar) ? spct(ar * 100) : '—',
    have && known(ar) ? money(sp * (1 + ar)) : '—',
    dist(r.distribution),
    r.bucket ?? '—',
    outcomeLabel(r.outcome),
    r.conviction_score !== null && r.conviction_score !== undefined ? String(r.conviction_score) : '—',
    known(r.excess_return) ? spct(r.excess_return * 100) : '—',
    r.source ?? '—',
  ];
}

/** Prediction history (collapsed): one table, a Group column says which section each row is in. */
export function History({ lookback }: { lookback: number }) {
  const [opened, setOpened] = useState(false);
  return (
    <details
      className="card"
      style={{ marginTop: 16 }}
      onToggle={(e) => setOpened((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>Prediction history</summary>
      {opened && <HistoryBody lookback={lookback} />}
    </details>
  );
}

/** Mounted only once the section is opened, so the (large) history is not fetched for a visitor who never looks at it. */
function HistoryBody({ lookback }: { lookback: number }) {
  const [wrongOnly, setWrongOnly] = useState(false);
  const q = usePaged<Row>(
    ['val-history'],
    '/validation-board/history',
    { wrong_only: wrongOnly, lookback_days: lookback },
    50,
  );
  if (q.isLoading) {
    return (
      <p className="muted" role="status">
        Loading history…
      </p>
    );
  }
  if (q.isError) return <ErrorNotice error={q.error} />;
  if (q.total === 0 && !wrongOnly) return <p className="alert info">No evaluated predictions yet.</p>;
  return (
    <>
      <div className="hist-controls">
        <label>
          <input type="checkbox" checked={wrongOnly} onChange={(e) => setWrongOnly(e.target.checked)} /> Wrong calls
          only
        </label>
      </div>
      <div className="table-wrap">
        <table className="table hist">
          <thead>
            <tr>
              {COLS.map((c) => (
                <th key={c.h} title={c.help || undefined}>
                  {c.h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {q.items.map((r) => (
              <tr key={r.key}>
                {cells(r).map((c, i) => (
                  <td key={COLS[i]?.h}>{c}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="caption">
        {q.items.length} of {q.total} evaluated predictions shown.
      </p>
      {q.hasNextPage && (
        <button className="btn small" onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>
          Load more
        </button>
      )}
    </>
  );
}
