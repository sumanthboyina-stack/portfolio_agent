import { useMemo, useState } from 'react';
import { api } from '@/api/client';
import { Alert, Card, DataTable, EmptyState, ErrorNotice, Metric, Spinner, type Column } from '@/components/ui';
import { signClass } from '@/lib/format';
import { AllocationCard, PerformanceCard } from './Charts';
import { AddPositionDialog } from './AddPosition';
import { ImportDialog } from './Imports';
import { usePfMutation, useAccounts, useHoldings, type Holding } from './api';
import { accountLabel, brokerLabel, DASH, fmtMoney, fmtPct, fmtShares3, isSyntheticTicker, titleCase } from './fmt';
import { ConfirmDialog, Field, Flash, WriteError } from './parts';

type Col = {
  key: string;
  header: string;
  render: (h: Holding) => React.ReactNode;
  sort?: (h: Holding) => string | number | null;
  right?: boolean;
};

const ALL_COLS: Col[] = [
  { key: 'ticker', header: 'Ticker', render: (h) => <strong>{h.ticker}</strong>, sort: (h) => h.ticker },
  { key: 'description', header: 'Description', render: (h) => h.description ?? '', sort: (h) => h.description ?? '' },
  { key: 'shares', header: 'Shares', render: (h) => fmtShares3(h.shares), sort: (h) => h.shares ?? null, right: true },
  {
    key: 'avg_cost',
    header: 'Avg cost',
    render: (h) => fmtMoney(h.avg_cost),
    sort: (h) => h.avg_cost ?? null,
    right: true,
  },
  {
    key: 'current_price',
    header: 'Price',
    render: (h) => fmtMoney(h.current_price),
    sort: (h) => h.current_price ?? null,
    right: true,
  },
  {
    key: 'current_value',
    header: 'Value',
    render: (h) => fmtMoney(h.current_value),
    sort: (h) => h.current_value ?? null,
    right: true,
  },
  {
    key: 'cost_basis_total',
    header: 'Cost basis',
    render: (h) => fmtMoney(h.cost_basis_total),
    sort: (h) => h.cost_basis_total ?? null,
    right: true,
  },
  {
    key: 'gain',
    header: 'Unrealized $',
    render: (h) => <span className={signClass(h.gain)}>{fmtMoney(h.gain)}</span>,
    sort: (h) => h.gain ?? null,
    right: true,
  },
  {
    key: 'gain_pct',
    header: 'Unrealized %',
    render: (h) => (
      <span className={signClass(h.gain_pct)}>
        {h.gain_pct === null || h.gain_pct === undefined ? DASH : `${h.gain_pct.toFixed(2)}%`}
      </span>
    ),
    sort: (h) => h.gain_pct ?? null,
    right: true,
  },
  { key: 'broker', header: 'Broker', render: (h) => brokerLabel(h.broker), sort: (h) => h.broker ?? '' },
  {
    key: 'account',
    header: 'Account',
    render: (h) => h.account_name || h.account_masked,
    sort: (h) => h.account_name ?? '',
  },
  { key: 'account_masked', header: 'Acct #', render: (h) => h.account_masked },
  { key: 'price_as_of', header: 'Price as of', render: (h) => h.price_as_of ?? DASH, sort: (h) => h.price_as_of ?? '' },
  {
    key: 'instrument_type',
    header: 'Type',
    render: (h) => (h.instrument_type ? titleCase(h.instrument_type) : 'Unknown'),
    sort: (h) => h.instrument_type ?? '',
  },
  {
    key: 'asset_class',
    header: 'Asset class',
    render: (h) => (h.asset_class ? titleCase(h.asset_class) : 'Unknown'),
    sort: (h) => h.asset_class ?? '',
  },
];
const DEFAULT_COLS = [
  'ticker',
  'description',
  'instrument_type',
  'shares',
  'avg_cost',
  'current_price',
  'current_value',
  'gain',
  'gain_pct',
  'account',
];
const COMPACT_COLS = ['ticker', 'shares', 'current_value', 'gain_pct'];

function range(mm: { oldest?: string | null; newest?: string | null }, n = 10): string {
  const o = (mm.oldest ?? '').slice(0, n);
  const nw = (mm.newest ?? '').slice(0, n);
  if (!nw) return DASH;
  return (o === nw ? nw : `${o} → ${nw}`).replace(/T/g, ' ');
}

export function HoldingsSection({ go }: { go: (s: string) => void }) {
  const accountsQ = useAccounts();
  const [scope, setScope] = useState('all');
  const hq = useHoldings(scope);
  const [flash, setFlash] = useState<string | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [showAdd, setShowAdd] = useState(false);

  const active = accountsQ.accounts.filter((a) => a.status === 'active');
  const scopeLabel =
    scope === 'all'
      ? 'All accounts'
      : (() => {
          const a = active.find((x) => String(x.id) === scope);
          return a ? accountLabel(a) : 'Account';
        })();

  if (hq.isPending || accountsQ.isPending) return <Spinner />;
  if (hq.isError) return <ErrorNotice error={hq.error} />;
  const summary = hq.summary;
  if (!summary) return <Spinner />;

  const hasAny = scope !== 'all' || hq.items.length > 0;
  const dialogs = (
    <>
      {showImport && <ImportDialog onClose={() => setShowImport(false)} onDone={(m) => setFlash(m)} />}
      {showAdd && <AddPositionDialog accounts={active} onClose={() => setShowAdd(false)} onDone={(m) => setFlash(m)} />}
    </>
  );

  if (!hasAny) {
    return (
      <div className="stack">
        <Flash message={flash} onDismiss={() => setFlash(null)} />
        <div className="pf-onboard">
          <h2>Add your portfolio</h2>
          <p className="muted">Import a brokerage holdings file or enter positions manually.</p>
          <div className="row-actions" style={{ justifyContent: 'center' }}>
            <button type="button" className="btn primary" onClick={() => setShowImport(true)}>
              Import holdings
            </button>
            <button type="button" className="btn" onClick={() => setShowAdd(true)}>
              Add manually
            </button>
          </div>
          <p className="muted pf-hint">
            Fidelity and Vanguard CSVs are detected automatically; other brokers&apos; CSV or Excel exports are read by
            the generic extractor. Cash is recorded separately from securities.
          </p>
        </div>
        {dialogs}
      </div>
    );
  }

  const fr = summary.freshness;
  const imported = (fr.imported_at.newest ?? '').slice(0, 10) || 'never';
  const prices = fr.price_as_of;
  const priceTxt = !prices.newest
    ? DASH
    : prices.oldest === prices.newest
      ? prices.newest.slice(0, 10)
      : `${(prices.oldest ?? '').slice(0, 10)} → ${prices.newest.slice(0, 10)}`;
  const unreal = summary.unrealized;
  const valued = summary.valued_count;

  return (
    <div className="stack">
      <Flash message={flash} onDismiss={() => setFlash(null)} />
      <Field label="Portfolio scope" hint="Every section below follows this selection unless it says otherwise.">
        {(id) => (
          <select id={id} className="pf-select" value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="all">All accounts ({active.length})</option>
            {[...active]
              .sort((a, b) => accountLabel(a).localeCompare(accountLabel(b)))
              .map((a) => (
                <option key={a.id} value={String(a.id)}>
                  {accountLabel(a)}
                </option>
              ))}
          </select>
        )}
      </Field>

      <Card title="My Holdings">
        <div className="row-actions" style={{ justifyContent: 'space-between' }}>
          <div>
            <strong>My Portfolio</strong> <span className="muted">· {scopeLabel}</span>
            <div className="pf-line">
              Holdings last imported <b>{imported}</b> · Quotes as of <b>{priceTxt}</b>
              {fr.price_missing > 0 && <span className="pf-warn"> ({fr.price_missing} missing)</span>}
            </div>
          </div>
          <div className="row-actions">
            <button type="button" className="btn primary" onClick={() => setShowImport(true)}>
              Update holdings
            </button>
            <button type="button" className="btn" onClick={() => go('accounts')}>
              Manage accounts
            </button>
          </div>
        </div>
        <div className="grid cols-4">
          <Metric
            label="Imported securities value"
            value={valued ? fmtMoney(summary.securities_value) : DASH}
            hint="Sum of positions that have a current price. Cash is not included."
          />
          <Metric
            label="Cash (separate)"
            value={summary.cash_accounts ? fmtMoney(summary.cash_balance) : DASH}
            hint="Cash / money-market balances read from broker files. Kept apart from securities value."
          />
          <Metric
            label="Unrealized gain/loss"
            value={unreal !== null && unreal !== undefined ? fmtMoney(unreal, true) : DASH}
            tone={unreal === null || unreal === undefined ? undefined : signClass(unreal)}
            hint={
              (summary.unrealized_pct !== null && summary.unrealized_pct !== undefined
                ? fmtPct(summary.unrealized_pct, 2, true) + '. '
                : '') +
              'Value minus recorded cost basis, over the positions that have both.' +
              (summary.cost_known_count < valued
                ? ` Based on ${summary.cost_known_count} of ${valued} valued positions; the rest have no recorded cost, so they are left out rather than counted as profit.`
                : '')
            }
          />
          <Metric label="Positions" value={summary.holding_count} />
        </div>
        <p className="pf-line">
          <b>
            {valued} of {summary.holding_count}
          </b>{' '}
          positions valued
          {' · '}
          {summary.cash_accounts
            ? `cash from ${summary.cash_accounts} account${summary.cash_accounts !== 1 ? 's' : ''} shown separately`
            : 'cash excluded (no cash lines in the imports)'}
          {summary.unvalued_count > 0 && (
            <span className="pf-warn">
              {' · '}
              {summary.unvalued_count} price{summary.unvalued_count !== 1 ? 's' : ''} unavailable:{' '}
              {summary.unvalued_tickers.join(', ')}
            </span>
          )}
          {summary.cost_known_count < valued && ` · cost basis known for ${summary.cost_known_count} of ${valued}`}
        </p>
        <p className="pf-line faint">
          Statement date <b>{range(fr.statement_date)}</b> · Last imported <b>{range(fr.imported_at, 16)}</b> · Prices
          as of <b>{range(fr.price_as_of)}</b>
          {fr.price_missing > 0 && <span className="pf-warn"> ({fr.price_missing} missing)</span>}
        </p>
      </Card>

      <Card title={`Holdings · ${scopeLabel} · ${hq.items.length} positions`}>
        <HoldingsTable
          items={hq.items}
          accountCount={active.length}
          onFlash={setFlash}
          onAdd={() => setShowAdd(true)}
        />
      </Card>

      <Card title="Sector Allocation">
        <AllocationCard items={hq.items} sector={hq.allocation} />
      </Card>

      <Card title="Performance">
        <PerformanceCard scope={scope} />
      </Card>
      {dialogs}
    </div>
  );
}

function HoldingsTable({
  items,
  onFlash,
  onAdd,
}: {
  items: Holding[];
  accountCount: number;
  onFlash: (m: string) => void;
  onAdd: () => void;
}) {
  const [query, setQuery] = useState('');
  const [group, setGroup] = useState(false);
  const [compact, setCompact] = useState(false);
  const [cols, setCols] = useState<string[]>(DEFAULT_COLS);
  const [type, setType] = useState('');
  const [klass, setKlass] = useState('');
  const [selected, setSelected] = useState<number | null>(null);

  const types = useMemo(() => [...new Set(items.map((h) => h.instrument_type ?? 'UNKNOWN'))].sort(), [items]);
  const classes = useMemo(() => [...new Set(items.map((h) => h.asset_class ?? 'UNKNOWN'))].sort(), [items]);
  const q = query.trim().toLowerCase();
  const rows = items.filter(
    (h) =>
      (!q ||
        h.ticker.toLowerCase().includes(q) ||
        (h.description ?? '').toLowerCase().includes(q) ||
        (h.account_name ?? '').toLowerCase().includes(q)) &&
      (!type || (h.instrument_type ?? 'UNKNOWN') === type) &&
      (!klass || (h.asset_class ?? 'UNKNOWN') === klass),
  );
  let keys = compact ? COMPACT_COLS : cols;
  if (group) keys = keys.filter((c) => !['account', 'account_masked', 'broker'].includes(c));
  const columns: Column<Holding>[] = [
    ...ALL_COLS.filter((c) => keys.includes(c.key)).map((c) => ({
      key: c.key,
      header: c.header,
      render: c.render,
      ...(c.sort ? { sortValue: c.sort } : {}),
      ...(c.right ? { align: 'right' as const } : {}),
    })),
    {
      key: '_edit',
      header: '',
      render: (h: Holding) => (
        <button type="button" className="btn small" aria-label={`Edit ${h.ticker}`} onClick={() => setSelected(h.id)}>
          Edit
        </button>
      ),
    },
  ];

  const valuedRows = rows.filter((h) => h.current_value !== null && h.current_value !== undefined);
  const totalMkt = valuedRows.length ? valuedRows.reduce((s, h) => s + (h.current_value ?? 0), 0) : null;
  const costed = rows.filter(
    (h) =>
      h.cost_basis_total !== null &&
      h.cost_basis_total !== undefined &&
      h.current_value !== null &&
      h.current_value !== undefined,
  );
  const totalCost = costed.length ? costed.reduce((s, h) => s + (h.cost_basis_total ?? 0), 0) : null;
  const costedValue = costed.reduce((s, h) => s + (h.current_value ?? 0), 0);
  const totalGain = totalCost !== null ? costedValue - totalCost : null;
  const gainPct = totalGain !== null && totalCost ? (totalGain / totalCost) * 100 : null;

  const byAccount = new Map<number, Holding[]>();
  for (const h of rows) byAccount.set(h.account_id, [...(byAccount.get(h.account_id) ?? []), h]);
  const sel = items.find((h) => h.id === selected);

  return (
    <div className="stack">
      <div className="pf-toolbar">
        <Field label="Search holdings">
          {(id) => (
            <input
              id={id}
              type="search"
              placeholder="Ticker, description or account…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          )}
        </Field>
        <label>
          <input type="checkbox" checked={group} onChange={(e) => setGroup(e.target.checked)} /> Group by account
        </label>
        <label title="Fewer columns for narrow screens.">
          <input type="checkbox" checked={compact} onChange={(e) => setCompact(e.target.checked)} /> Compact
        </label>
        <Field label="Type">
          {(id) => (
            <select id={id} className="pf-select" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">All types</option>
              {types.map((t) => (
                <option key={t} value={t}>
                  {t === 'UNKNOWN' ? 'Unknown' : titleCase(t)}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Asset class">
          {(id) => (
            <select id={id} className="pf-select" value={klass} onChange={(e) => setKlass(e.target.value)}>
              <option value="">All asset classes</option>
              {classes.map((t) => (
                <option key={t} value={t}>
                  {t === 'UNKNOWN' ? 'Unknown' : titleCase(t)}
                </option>
              ))}
            </select>
          )}
        </Field>
        <button type="button" className="btn" onClick={onAdd}>
          Add a position
        </button>
      </div>
      {!compact && (
        <details>
          <summary>Columns</summary>
          <div className="pf-cols">
            {ALL_COLS.map((c) => (
              <label key={c.key}>
                <input
                  type="checkbox"
                  checked={cols.includes(c.key)}
                  onChange={(e) =>
                    setCols(
                      e.target.checked
                        ? ALL_COLS.map((x) => x.key).filter((k) => k === c.key || cols.includes(k))
                        : cols.filter((k) => k !== c.key),
                    )
                  }
                />{' '}
                {c.header}
              </label>
            ))}
          </div>
        </details>
      )}
      {rows.length === 0 ? (
        <EmptyState>No positions match that search.</EmptyState>
      ) : group ? (
        [...byAccount.entries()].map(([id, frame]) => {
          const first = frame[0];
          const v = frame.filter((h) => h.current_value !== null && h.current_value !== undefined);
          return (
            <div key={id}>
              <div className="row-actions" style={{ justifyContent: 'space-between' }}>
                <strong>
                  {brokerLabel(first?.broker)} · {first?.account_name || first?.account_masked}{' '}
                  <span className="muted">{first?.account_masked}</span>
                </strong>
                <span>
                  {fmtMoney(v.length ? v.reduce((s, h) => s + (h.current_value ?? 0), 0) : null)}
                  <span className="muted"> · {frame.length} pos</span>
                </span>
              </div>
              <DataTable rows={frame} columns={columns} rowKey={(h) => h.id} />
            </div>
          );
        })
      ) : (
        <DataTable rows={rows} columns={columns} rowKey={(h) => h.id} />
      )}
      <div className="pf-totals">
        <span>
          Value <b>{fmtMoney(totalMkt)}</b>{' '}
          <span className="muted">
            ({valuedRows.length} of {rows.length} valued)
          </span>
        </span>
        <span>
          Cost <b>{fmtMoney(totalCost)}</b> <span className="muted">({costed.length} with cost basis)</span>
        </span>
        <span>
          Unrealized{' '}
          {totalGain !== null ? (
            <b className={signClass(totalGain)}>
              {fmtMoney(totalGain, true)} ({fmtPct(gainPct, 2, true)})
            </b>
          ) : (
            DASH
          )}
        </span>
        <span className="muted">Select a row to edit or remove that position.</span>
      </div>
      {sel && (
        <EditPosition key={`${sel.id}-${sel.version}`} h={sel} onFlash={onFlash} onClose={() => setSelected(null)} />
      )}
    </div>
  );
}

function EditPosition({ h, onFlash, onClose }: { h: Holding; onFlash: (m: string) => void; onClose: () => void }) {
  const [shares, setShares] = useState(String(h.shares ?? ''));
  const [cost, setCost] = useState(String(h.avg_cost ?? ''));
  const [price, setPrice] = useState(String(h.current_price ?? ''));
  const [confirm, setConfirm] = useState(false);
  const acct = h.account_name || h.account_masked || 'account';
  const [local, setLocal] = useState<string | null>(null);
  const save = usePfMutation(
    () => {
      const c = Number(cost);
      return api.patch<Holding>(
        `/positions/${h.id}`,
        { shares: Number(shares), avg_cost: c > 0 ? c : null },
        { version: h.version },
      );
    },
    () => {
      onFlash(`Updated ${h.ticker}.`);
      onClose();
    },
  );
  const remove = usePfMutation(
    () => api.delete(`/positions/${h.id}`, { version: h.version }),
    () => {
      onFlash(`Removed ${h.ticker} from ${acct}.`);
      onClose();
    },
  );
  const setPx = usePfMutation(
    () => api.patch<Holding>(`/positions/${h.id}/price`, { price: Number(price) }, { version: h.version }),
    () => {
      onFlash('Price saved.');
      onClose();
    },
  );
  const err = save.error ?? remove.error ?? setPx.error;
  return (
    <div className="card" role="group" aria-label={`Edit position ${h.ticker}`}>
      <p>
        <strong>Edit position — {h.ticker}</strong> · {brokerLabel(h.broker)} · {acct}
      </p>
      <div className="grid cols-2">
        <Field label="Shares">
          {(id) => (
            <input
              id={id}
              type="number"
              min="0"
              step="0.001"
              value={shares}
              onChange={(e) => setShares(e.target.value)}
            />
          )}
        </Field>
        <Field label="Avg cost / share ($)">
          {(id) => (
            <input id={id} type="number" min="0" step="0.01" value={cost} onChange={(e) => setCost(e.target.value)} />
          )}
        </Field>
      </div>
      {isSyntheticTicker(h.ticker) && (
        <div className="pf-toolbar">
          <Field label="Unit price ($) — entered by hand, never fetched">
            {(id) => (
              <input
                id={id}
                type="number"
                min="0"
                step="0.01"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
              />
            )}
          </Field>
          <button
            type="button"
            className="btn"
            disabled={setPx.isPending || !(Number(price) > 0)}
            onClick={() => setPx.mutate(undefined)}
          >
            Save price
          </button>
        </div>
      )}
      {local && <Alert kind="warning">{local}</Alert>}
      <WriteError error={err} />
      <div className="row-actions">
        <button
          type="button"
          className="btn primary"
          disabled={save.isPending}
          onClick={() => {
            if (!(Number(shares) > 0)) return setLocal('Enter a share count above zero.');
            setLocal(null);
            save.mutate(undefined);
          }}
        >
          Save changes
        </button>
        <button type="button" className="btn danger" onClick={() => setConfirm(true)}>
          Remove this position
        </button>
        <button type="button" className="btn" onClick={onClose}>
          Close
        </button>
      </div>
      {confirm && (
        <ConfirmDialog
          title={`Remove ${h.ticker}?`}
          confirmLabel="Yes, remove position"
          busy={remove.isPending}
          onCancel={() => setConfirm(false)}
          onConfirm={() => remove.mutate(undefined, { onSettled: () => setConfirm(false) })}
        >
          <p>
            This removes {h.ticker} from {acct}. Importing the holdings file again will bring it back.
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}
