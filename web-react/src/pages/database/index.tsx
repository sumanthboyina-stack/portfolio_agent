import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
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
import './database.css';

type Table = components['schemas']['TableOut'];
type Counts = components['schemas']['DbCounts'];
type Dates = components['schemas']['DbDates'];
type Cell = string | number | boolean | null;
type Row = { id: number; cells: Record<string, Cell> };

const DASH = '—';
const PAGE = 200;

/** Header text for raw API columns (the Streamlit grids' labels where the viewer has one; otherwise Title Case of the column). */
export const HEADERS: Record<string, string> = {
  as_of_date: 'As Of Date',
  ticker: 'Ticker',
  filing_type: 'Filing',
  filing_date: 'Filing Date',
  revenue_growth_yoy_pct: 'Rev Gth %',
  net_margin: 'Net Margin %',
  fcf: 'FCF ($)',
  debt_to_equity: 'D/E',
  fundamental_score: 'Score',
  top_strength: 'Top Strength',
  top_risk: 'Top Risk',
  model_name: 'Model',
  model_provider: 'Provider',
  sentiment: 'Sentiment',
  sentiment_score: 'Score',
  headline_1: 'Headline 1',
  headline_2: 'Headline 2',
  top_themes: 'Themes',
  trending: 'Trending',
  consensus: 'Consensus',
  rec_trend: 'Rec Trend',
  consensus_mean: 'Mean Rtg',
  num_analysts: 'Analysts',
  price_target_avg: 'Target Avg',
  price_target_median: 'Target Med',
  price_target_high: 'Target High',
  price_target_low: 'Target Low',
  current_price: 'Price',
  upside_to_mean_pct: 'Upside %',
  latest_upgrade_date: 'Last Upgrade',
  research_score: 'Score',
  created_at: 'Created',
  recommendation: 'Rec',
  prediction: 'Direction',
  horizon_days: 'Horizon',
  confidence: 'Conf',
  composite_score: 'Composite',
  macro_score: 'Macro',
  news_score: 'News',
  trigger_type: 'Trigger',
  validated_at: 'As Of Date',
  pred_date: 'Pred Date',
  predicted_direction: 'Pred Dir',
  actual_direction: 'Actual Dir',
  outcome: 'Outcome',
  brier_score: 'Brier',
  log_loss: 'Log-Loss',
  excess_return_pct: 'Excess Rtn %',
  conviction_score: 'Conviction',
  in_range: 'In Range',
  pred_low: 'Pred Low %',
  pred_high: 'Pred High %',
  actual_return_pct: 'Actual Rtn %',
  id: 'ID',
  detected_at: 'Detected At',
  event_type: 'Event Type',
  severity: 'Severity',
  source: 'Source',
  summary: 'Summary',
  processed: 'Processed',
  processed_at: 'Processed At',
  cnt: 'Count',
};
export function headerFor(col: string): string {
  return HEADERS[col] ?? col.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Unknown cells show "—", never 0 or "null". */
export function cellText(v: Cell | undefined): string {
  if (v === null || v === undefined || v === '') return DASH;
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  return String(v);
}

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const daysAgo = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return iso(d);
};
const QUICK = [
  { label: 'Today', days: 0 },
  { label: '7 days', days: 7 },
  { label: '30 days', days: 30 },
  { label: 'All time', days: null },
] as const;

interface Scope {
  from: string;
  to: string;
  tier: string;
}

/** One named query, fetched lazily (only the open tab mounts it) and paged with "Load more". */
function QueryTable({
  name,
  scope,
  empty,
  scoped = true,
  onRows,
}: {
  name: string;
  scope: Scope;
  empty: string;
  scoped?: boolean;
  onRows?: (rows: Row[]) => void;
}) {
  const [filter, setFilter] = useState('');
  const q = useInfiniteQuery({
    queryKey: ['admin', 'db-query', name, scoped ? scope : null],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.get<Table>(`/admin/database/queries/${name}`, {
        query: {
          ...(scoped ? { date_from: scope.from, date_to: scope.to, tier: scope.tier } : {}),
          limit: PAGE,
          cursor: pageParam,
        },
      }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const columns = useMemo(() => q.data?.pages[0]?.columns ?? [], [q.data]);
  const rows = useMemo<Row[]>(() => {
    let n = 0;
    return (q.data?.pages ?? []).flatMap((p) =>
      p.rows.map((r) => ({ id: n++, cells: Object.fromEntries(p.columns.map((c, i) => [c, r[i] ?? null])) })),
    );
  }, [q.data]);
  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return f ? rows.filter((r) => Object.values(r.cells).some((v) => cellText(v).toLowerCase().includes(f))) : rows;
  }, [rows, filter]);
  const cols = useMemo<Column<Row>[]>(
    () =>
      columns.map((c) => ({
        key: c,
        header: headerFor(c),
        render: (r) => cellText(r.cells[c]),
        sortValue: (r) => {
          const v = r.cells[c];
          return v === null || v === undefined ? null : typeof v === 'number' ? v : String(v);
        },
        align: rows.some((r) => typeof r.cells[c] === 'number') ? 'right' : 'left',
      })),
    [columns, rows],
  );
  const total = q.data?.pages[0]?.total ?? 0;
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  if (rows.length === 0) return <EmptyState>{empty}</EmptyState>;
  return (
    <div>
      {onRows && <Report rows={rows} onRows={onRows} />}
      <div className="db-toolbar">
        <label className="db-filter">
          <span className="muted caption">Filter rows</span>
          <input
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Type to filter loaded rows"
          />
        </label>
        <span className="muted caption" aria-live="polite">
          {filter ? `${shown.length} of ${rows.length} loaded rows` : `${rows.length} of ${total} rows`}
        </span>
      </div>
      <DataTable rows={shown} columns={cols} rowKey={(r) => r.id} empty="No rows match the filter." />
      {q.hasNextPage && (
        <button className="btn" onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>
          {q.isFetchingNextPage ? 'Loading…' : 'Load more'}
        </button>
      )}
    </div>
  );
}

/** Lets a parent derive tiles from the rows the table loaded (the Events tab); renders nothing. */
function Report({ rows, onRows }: { rows: Row[]; onRows: (rows: Row[]) => void }) {
  useEffect(() => onRows(rows), [rows, onRows]);
  return null;
}

function EventsTab({ scope }: { scope: Scope }) {
  const [rows, setRows] = useState<Row[]>([]);
  const m = useMemo(() => {
    const processed = rows.filter((r) => r.cells['processed'] === 1 || r.cells['processed'] === true).length;
    return {
      total: rows.length,
      sev3: rows.filter((r) => Number(r.cells['severity']) === 3).length,
      processed: rows.length ? `${((processed / rows.length) * 100).toFixed(1)}%` : DASH,
      tickers: new Set(rows.map((r) => r.cells['ticker']).filter(Boolean)).size,
    };
  }, [rows]);
  return (
    <div>
      {rows.length > 0 && (
        <div className="db-metrics">
          <Metric label="Total Events" value={m.total} />
          <Metric label="Severity 3" value={m.sev3} />
          <Metric label="Processed" value={m.processed} />
          <Metric label="Unique Tickers" value={m.tickers} />
        </div>
      )}
      <QueryTable
        name="trigger_events"
        scope={scope}
        scoped={false}
        onRows={setRows}
        empty="No events detected yet. Events are populated by the morning batch."
      />
      <h3 className="db-sub">Trigger breakdown (7 days)</h3>
      <QueryTable name="trigger_breakdown_7d" scope={scope} scoped={false} empty="No predictions in the last 7 days." />
    </div>
  );
}

export default function Database() {
  const [from, setFrom] = useState(daysAgo(0));
  const [to, setTo] = useState(daysAgo(0));
  const [tier, setTier] = useState('All models');
  const dates = useQuery({ queryKey: ['admin', 'db-dates'], queryFn: () => api.get<Dates>('/admin/database/dates') });
  const bad = from > to;
  const counts = useQuery({
    queryKey: ['admin', 'db-counts', from, to],
    enabled: !bad && dates.data?.exists === true,
    queryFn: () => api.get<Counts>('/admin/database/counts', { query: { date_from: from, date_to: to } }),
  });
  const scope: Scope = { from, to, tier };
  const c = counts.data?.counts ?? {};
  const label = (t: string, k: string) => (counts.data ? `${t} (${c[k] ?? 0})` : t);
  const none = (what: string) => `No ${what} between ${from} and ${to}.`;

  if (dates.isPending) return <Spinner />;
  if (dates.isError) return <ErrorNotice error={dates.error} />;
  if (!dates.data.exists)
    return (
      <div>
        <PageHeader title="Database" />
        <Alert kind="error">Database not found. Run `python main.py --daily` to initialise it.</Alert>
      </div>
    );
  const d = dates.data;
  const quick = (days: number | null) => {
    setFrom(days === null ? d.earliest : daysAgo(days));
    setTo(daysAgo(0));
  };
  return (
    <div className="db-page">
      <PageHeader
        title="Database"
        subtitle={
          counts.data
            ? `${c['fundamentals'] ?? 0} fundamentals · ${c['news'] ?? 0} news · ${c['research'] ?? 0} research · ${c['predictions'] ?? 0} predictions`
            : undefined
        }
      />
      <Card>
        <div className="db-range">
          {QUICK.map((qk) => (
            <button key={qk.label} className="btn" onClick={() => quick(qk.days)}>
              {qk.label}
            </button>
          ))}
          <label>
            <span className="muted caption">From</span>
            <input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label>
            <span className="muted caption">To</span>
            <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
          </label>
          <span className="muted caption">{d.count} dates with data</span>
        </div>
        {bad && <Alert kind="warning">The start date is after the end date.</Alert>}
        {counts.isError && <ErrorNotice error={counts.error} />}
      </Card>
      {!bad && (
        <Tabs
          tabs={[
            {
              label: label('Fundamentals', 'fundamentals'),
              content: <QueryTable name="fundamentals" scope={scope} empty={none('fundamentals')} />,
            },
            { label: label('News', 'news'), content: <QueryTable name="news" scope={scope} empty={none('news')} /> },
            {
              label: label('Research', 'research'),
              content: <QueryTable name="research" scope={scope} empty={none('research')} />,
            },
            {
              label: label('Predictions', 'predictions'),
              content: <QueryTable name="predictions" scope={scope} empty={none('predictions')} />,
            },
            {
              label: label('Validation', 'validation_metrics'),
              content: (
                <div>
                  <label className="db-filter">
                    <span className="muted caption">Model tier</span>
                    <select value={tier} onChange={(e) => setTier(e.target.value)}>
                      {['All models', 'Higher reasoning', 'Lower reasoning'].map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </select>
                  </label>
                  <QueryTable name="evaluated_predictions" scope={scope} empty={none('evaluated predictions')} />
                </div>
              ),
            },
            { label: 'Events', content: <EventsTab scope={scope} /> },
            {
              label: label('Holdings', 'holdings'),
              content: (
                <div>
                  <Metric label="Holdings rows in range" value={counts.data ? (c['holdings'] ?? 0) : DASH} />
                  <Alert kind="info">
                    Raw holdings rows are every owner&apos;s positions, so this viewer shows only their count. Use the
                    Portfolio page for your own positions.
                  </Alert>
                </div>
              ),
            },
          ]}
        />
      )}
    </div>
  );
}
