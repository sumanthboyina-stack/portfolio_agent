import { Icon } from '@/components/Icon';
import { EmptyState } from '@/components/ui';
import {
  convictionMeter,
  edgeIndicator,
  hasProb,
  multiHorizonPattern,
  predIcon,
  predTone,
  probValues,
  PROB_BUCKETS,
  REC_CLASS,
  REC_LABEL,
  REC_ORDER,
  retRange,
  scoreArrow,
  scoreTone,
  type BoardRow,
} from './helpers';

export function Name({ row }: { row: Pick<BoardRow, 'ticker' | 'company_name'> }) {
  return (
    <>
      <span className="tk">{row.ticker}</span>
      {row.company_name && <span className="nm">{row.company_name}</span>}
    </>
  );
}

export function PersonalBadges({ row, includeOwnPrivate = true }: { row: BoardRow; includeOwnPrivate?: boolean }) {
  const items: React.ReactNode[] = [];
  if (includeOwnPrivate && row.is_own_private) {
    items.push(
      <span key="own" className="badge purple">
        <Icon name="chat_bubble" size={11} /> your chat forecast
      </span>,
    );
  }
  if (row.held) {
    const w = row.weight_pct;
    items.push(
      <span key="held" className="badge primary">
        <Icon name="account_balance_wallet" size={11} /> held
        {w !== null && w !== undefined ? ` · ${w.toFixed(1)}% weight` : ''}
      </span>,
    );
  }
  if (row.restricted) {
    items.push(
      <span key="r" className="badge danger" title={row.restricted_reason ?? undefined} style={{ cursor: 'help' }}>
        <Icon name="block" size={11} /> restricted
      </span>,
    );
  }
  if (row.blackout) {
    items.push(
      <span key="b" className="badge danger">
        <Icon name="event_busy" size={11} /> blackout
      </span>,
    );
  }
  if (row.needs_pre_clearance) {
    items.push(
      <span key="p" className="badge warning">
        <Icon name="gavel" size={11} /> needs pre-clearance
      </span>,
    );
  }
  return items.length ? <div className="badges">{items}</div> : null;
}

export function ProbStrip({ row }: { row: BoardRow }) {
  const vals = probValues(row);
  const total = vals.reduce((a, b) => a + b, 0) || 100;
  const pcts = vals.map((v) => (v / total) * 100);
  const maxIdx = pcts.indexOf(Math.max(...pcts));
  const up = (vals[3] ?? 0) + (vals[4] ?? 0);
  const down = (vals[0] ?? 0) + (vals[1] ?? 0);
  return (
    <div className="strip-prob">
      <div className="bar" role="img" aria-label="Return probability distribution">
        {PROB_BUCKETS.map((b, i) => (
          <div
            key={b.key}
            title={`${b.label} (${b.range}): ${(vals[i] ?? 0).toFixed(2)}%`}
            style={{ width: `${(pcts[i] ?? 0).toFixed(2)}%`, background: b.color, height: 14 }}
          />
        ))}
      </div>
      <div className="labels">
        {PROB_BUCKETS.map((b, i) => (
          <div
            key={b.key}
            style={{ width: `${(pcts[i] ?? 0).toFixed(2)}%`, color: b.color, fontWeight: i === maxIdx ? 700 : 400 }}
          >
            {(vals[i] ?? 0).toFixed(2)}%
          </div>
        ))}
      </div>
      <div className="sum">
        <span style={{ color: '#059669' }}>
          <Icon name="trending_up" size={12} /> {up.toFixed(2)}% bullish
        </span>
        <span style={{ color: '#94A3B8' }}>
          <Icon name="trending_flat" size={12} /> {(vals[2] ?? 0).toFixed(2)}% flat
        </span>
        <span style={{ color: '#EF4444' }}>
          <Icon name="trending_down" size={12} /> {down.toFixed(2)}% bearish
        </span>
      </div>
    </div>
  );
}

function Drivers({ row }: { row: BoardRow }) {
  const parts: [string, number | null | undefined][] = [
    ['Fundamentals', row.fundamental_score],
    ['Valuation', row.valuation_score],
    ['Research', row.research_score],
    ['Macro', row.macro_score],
    ['News', row.news_score],
  ];
  return (
    <div className="drivers">
      {parts.map(([label, s]) => (
        <span key={label}>
          {label} <b>{s !== null && s !== undefined ? Math.trunc(s) : '—'}</b>
          {scoreArrow(s)}
        </span>
      ))}
    </div>
  );
}

const hStr = (h: number | null | undefined) => (h ? `${h}d` : '—');
const f2 = (v: number | null | undefined) => (v !== null && v !== undefined ? v.toFixed(2) : '—');

function PredBadge({ pred }: { pred: string | null | undefined }) {
  return (
    <span className={`badge ${predTone(pred)}`}>
      {predIcon(pred)} {pred ?? ''}
    </span>
  );
}

function RecBadge({ rec }: { rec: string | null | undefined }) {
  return (
    <span className={`badge ${rec ? (REC_CLASS[rec] ?? 'neutral') : 'neutral'}`}>
      {rec ? (REC_LABEL[rec] ?? rec) : ''}
    </span>
  );
}

function DetailsButton({ row, onOpen }: { row: BoardRow; onOpen: (t: string, d: string | null) => void }) {
  return (
    <button
      className="btn small"
      onClick={() => onOpen(row.ticker, row.as_of_date ?? null)}
      aria-label={`View details for ${row.ticker}`}
    >
      View Details
    </button>
  );
}

export function ActionItemCard({ row, onOpen }: { row: BoardRow; onOpen: (t: string, d: string | null) => void }) {
  const conf = row.confidence || row.conviction_score;
  const conv = row.conviction_score;
  return (
    <div className="pcard">
      <div className="main">
        <div className="head">
          <Name row={row} />
          <span className="chip">{hStr(row.horizon_days)}</span>
          <span className="sub">
            Confidence <b>{conf !== null && conf !== undefined ? Math.trunc(conf) : '—'}</b>
          </span>
          <span className="sub">
            Composite Score <b>{f2(row.composite_score)}</b>
          </span>
        </div>
        <div className="line">
          Predicted: <b>{retRange(row.predicted_return_low, row.predicted_return_high)}</b>
        </div>
        <div className={`meter tone-${scoreTone(conv)}`}>
          {convictionMeter(conv)} ({f2(conv)}/10)
        </div>
        <div>
          <PredBadge pred={row.prediction} />
          <RecBadge rec={row.recommendation} />
        </div>
        <PersonalBadges row={row} />
      </div>
      <DetailsButton row={row} onOpen={onOpen} />
    </div>
  );
}

/** Section 1: high-conviction STRONG BUY / STRONG SELL (conviction >= 7). */
export function ActionItems({ rows, onOpen }: { rows: BoardRow[]; onOpen: (t: string, d: string | null) => void }) {
  const act = rows.filter(
    (r) => (r.recommendation === 'STRONG_BUY' || r.recommendation === 'STRONG_SELL') && (r.conviction_score ?? 0) >= 7,
  );
  if (act.length === 0) {
    return <p className="alert info">No high-conviction STRONG BUY or STRONG SELL signals for this date.</p>;
  }
  const buy = act.filter((r) => r.recommendation === 'STRONG_BUY');
  const sell = act.filter((r) => r.recommendation === 'STRONG_SELL');
  return (
    <div>
      <div className="grp-title">
        Today&apos;s Action Items <span className="badge primary">High Conviction</span>
      </div>
      {buy.length > 0 && (
        <>
          <div className="grp-title tone-success">▲ STRONG BUY ({buy.length})</div>
          <div className="cards">
            {buy.map((r) => (
              <ActionItemCard key={r.id} row={r} onOpen={onOpen} />
            ))}
          </div>
        </>
      )}
      {sell.length > 0 && (
        <>
          <div className="grp-title tone-danger">▼ STRONG SELL ({sell.length})</div>
          <div className="cards">
            {sell.map((r) => (
              <ActionItemCard key={r.id} row={r} onOpen={onOpen} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function SingleCard({ row, onOpen }: { row: BoardRow; onOpen: (t: string, d: string | null) => void }) {
  const cp = row.start_price;
  const pt = row.pt_mean;
  const upside =
    cp && pt && cp > 0
      ? `$${cp.toFixed(2)} → PT $${pt.toFixed(2)} (${((pt - cp) / cp) * 100 >= 0 ? '+' : ''}${(((pt - cp) / cp) * 100).toFixed(2)}%)`
      : '';
  const edge = edgeIndicator(row);
  return (
    <div className="pcard wide">
      <div className="main">
        <div className="head">
          <Name row={row} />
          <span className="chip">{hStr(row.horizon_days)}</span>
          <PredBadge pred={row.prediction} />
          <span className="sub">
            Confidence <b>{f2(row.conviction_score)}</b>
          </span>
        </div>
        <div className="line">
          Predicted: <b>{retRange(row.predicted_return_low, row.predicted_return_high)}</b>
          {upside && <> &nbsp;|&nbsp; {upside}</>}
        </div>
        {hasProb(row) && <ProbStrip row={row} />}
        <PersonalBadges row={row} />
        <Drivers row={row} />
        <div style={{ marginTop: 3 }}>
          Edge:{' '}
          <span className={`tone-${edge.tone}`} style={{ fontSize: '0.72rem' }}>
            {edge.text}
          </span>
        </div>
      </div>
      <DetailsButton row={row} onOpen={onOpen} />
    </div>
  );
}

function MultiCard({
  ticker,
  rows,
  onOpen,
}: {
  ticker: string;
  rows: BoardRow[];
  onOpen: (t: string, d: string | null) => void;
}) {
  const first = rows[0] as BoardRow;
  return (
    <div className="pcard wide">
      <div className="main">
        <div className="head">
          <Name row={first} />
        </div>
        <PersonalBadges row={first} includeOwnPrivate={false} />
        {rows.map((r) => (
          <div className="hrow" key={r.id}>
            <span className="chip">{hStr(r.horizon_days)}</span>
            <PredBadge pred={r.prediction} />
            <span className="sub">
              Confidence <b>{f2(r.conviction_score)}</b>
            </span>
            <span>{retRange(r.predicted_return_low, r.predicted_return_high, ' / ')}</span>
            <span style={{ fontFamily: 'monospace', color: '#94A3B8' }}>{convictionMeter(r.conviction_score)}</span>
            {r.is_own_private && (
              <span className="badge purple" style={{ fontSize: '0.65rem', padding: '1px 6px', margin: 0 }}>
                <Icon name="chat_bubble" size={10} /> yours
              </span>
            )}
          </div>
        ))}
        <div className="pattern">Pattern: {multiHorizonPattern(rows)}</div>
        <Drivers row={first} />
      </div>
      <DetailsButton row={{ ...first, ticker }} onOpen={onOpen} />
    </div>
  );
}

/** Section 2: every row, grouped by recommendation; a ticker with several horizons becomes one multi-horizon card. */
export function AllPredictions({ rows, onOpen }: { rows: BoardRow[]; onOpen: (t: string, d: string | null) => void }) {
  if (rows.length === 0) return <EmptyState>No predictions to display for the selected filters.</EmptyState>;
  const autoOpen = new Set(['STRONG_BUY', 'BUY', 'STRONG_SELL']);
  return (
    <div>
      {REC_ORDER.map((rec) => {
        const recRows = rows.filter((r) => r.recommendation === rec);
        if (recRows.length === 0) return null;
        const byTicker = new Map<string, BoardRow[]>();
        for (const r of [...recRows].sort((a, b) => (a.horizon_days ?? 0) - (b.horizon_days ?? 0))) {
          byTicker.set(r.ticker, [...(byTicker.get(r.ticker) ?? []), r]);
        }
        const tickers = [...byTicker.keys()].sort();
        return (
          <details
            className="qitem"
            key={rec}
            open={autoOpen.has(rec)}
            style={{ border: '1px solid var(--border)', borderRadius: 8, marginBottom: 8 }}
          >
            <summary style={{ cursor: 'pointer', padding: '8px 12px', fontWeight: 600 }}>
              {REC_LABEL[rec]} ({tickers.length})
            </summary>
            <div className="cards" style={{ gridTemplateColumns: '1fr', padding: '0 12px 8px' }}>
              {tickers.map((t) => {
                const g = byTicker.get(t) as BoardRow[];
                return g.length > 1 ? (
                  <MultiCard key={t} ticker={t} rows={g} onOpen={onOpen} />
                ) : (
                  <SingleCard key={t} row={g[0] as BoardRow} onOpen={onOpen} />
                );
              })}
            </div>
          </details>
        );
      })}
    </div>
  );
}
