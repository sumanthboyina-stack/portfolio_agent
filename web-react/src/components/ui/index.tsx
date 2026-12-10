import { useMemo, useState, type ReactNode } from 'react';
import { ApiError, CHANGED_SINCE_LOADED } from '@/api/errors';

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

export function Card({ title, children, className }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`card${className ? ` ${className}` : ''}`}>
      {title && <h2 className="card-title">{title}</h2>}
      {children}
    </section>
  );
}

export function Alert({
  kind = 'error',
  children,
}: {
  kind?: 'error' | 'success' | 'warning' | 'info';
  children: ReactNode;
}) {
  return (
    <p className={`alert ${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      {children}
    </p>
  );
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="center-screen" role="status">
      {label}
    </div>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <p className="empty muted">{children}</p>;
}

export function Metric({
  label,
  value,
  hint,
  info,
  tone,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  /** Long explanation: shown on hover (title) instead of as a paragraph under the number. */
  info?: string;
  tone?: 'pos' | 'neg' | 'flat';
}) {
  return (
    <div className="metric">
      <div
        className="metric-label"
        title={info}
        style={info ? { cursor: 'help', textDecoration: 'underline dotted' } : undefined}
      >
        {label}
      </div>
      <div className={`metric-value${tone ? ` ${tone}` : ''}`}>{value}</div>
      {hint && <div className="metric-hint muted">{hint}</div>}
    </div>
  );
}

const REC: Record<string, string> = {
  STRONG_BUY: 'strong-buy',
  BUY: 'buy',
  HOLD: 'hold',
  SELL: 'sell',
  STRONG_SELL: 'strong-sell',
};
/** Recommendation pill; colours are the REC_STYLES of web/styles.py (tokens.css). */
export function RecPill({ rec }: { rec: string | null | undefined }) {
  if (!rec) return <span className="pill none">—</span>;
  return <span className={`pill rec-${REC[rec] ?? 'hold'}`}>{rec.replace('_', ' ')}</span>;
}

export function Tabs({ tabs, initial = 0 }: { tabs: { label: string; content: ReactNode }[]; initial?: number }) {
  const [i, setI] = useState(initial);
  return (
    <div>
      <div className="tabs" role="tablist">
        {tabs.map((t, n) => (
          <button
            key={t.label}
            role="tab"
            aria-selected={n === i}
            className={`tab${n === i ? ' active' : ''}`}
            onClick={() => setI(n)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel">{tabs[i]?.content}</div>
    </div>
  );
}

/** A write that lost an optimistic-concurrency race (409 / 412) says the same thing everywhere. */
export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  if (error instanceof ApiError) {
    if (error.isConflict) return <Alert>{CHANGED_SINCE_LOADED}</Alert>;
    if (error.isRateLimited) return <Alert>Too many requests. Try again later.</Alert>;
    if (error.status === 403) return <Alert>You do not have access to this.</Alert>;
    if (error.status === 404) return <Alert>Not found.</Alert>;
    return <Alert>{error.detail ?? 'Something went wrong. Please try again.'}</Alert>;
  }
  return <Alert>Something went wrong. Please try again.</Alert>;
}

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  sortValue?: (row: T) => string | number | null;
  align?: 'left' | 'right';
}

/** A plain accessible table with optional client-side sort on one page of data (server pagination is the caller's concern). */
export function DataTable<T>({
  rows,
  columns,
  rowKey,
  empty = 'No rows.',
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (r: T) => string | number;
  empty?: string;
}) {
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const sorted = useMemo(() => {
    const col = columns.find((c) => c.key === sort?.key);
    if (!sort || !col?.sortValue) return rows;
    const sv = col.sortValue;
    return [...rows].sort((a, b) => {
      const x = sv(a);
      const y = sv(b);
      if (x === y) return 0;
      if (x === null) return 1; // unknown sorts last either way
      if (y === null) return -1;
      return (x < y ? -1 : 1) * sort.dir;
    });
  }, [rows, columns, sort]);
  if (rows.length === 0) return <EmptyState>{empty}</EmptyState>;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                className={c.align === 'right' ? 'r' : ''}
                aria-sort={sort?.key === c.key ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}
              >
                {c.sortValue ? (
                  <button
                    className="th-btn"
                    onClick={() =>
                      setSort((s) =>
                        s?.key === c.key ? { key: c.key, dir: s.dir === 1 ? -1 : 1 } : { key: c.key, dir: 1 },
                      )
                    }
                  >
                    {c.header}
                  </button>
                ) : (
                  c.header
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={rowKey(r)}>
              {columns.map((c) => (
                <td key={c.key} className={c.align === 'right' ? 'r' : ''}>
                  {c.render(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
