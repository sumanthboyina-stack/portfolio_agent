import { useState } from 'react';
import { api } from '@/api/client';
import { usePaged } from '@/api/usePaged';
import { Alert, DataTable, EmptyState, ErrorNotice, Spinner, Tabs } from '@/components/ui';
import {
  PF,
  usePfMutation,
  type Account,
  type CsvSuggestion,
  type LedgerImported,
  type LedgerPreview,
  type Lot,
  type Txn,
} from './api';
import { accountLabel, fmtMoney, fmtQty6 } from './fmt';
import { Chip, ConfirmDialog, Field, Flash, WriteError } from './parts';

const TYPE_LABELS: Record<string, string> = {
  BUY: 'Buy',
  SELL: 'Sell',
  DEPOSIT: 'Deposit',
  WITHDRAWAL: 'Withdrawal',
  DIVIDEND: 'Dividend',
  INTEREST: 'Interest',
  EMPLOYER_MATCH: 'Employer match',
  FEE: 'Fee',
  SPLIT: 'Split',
  VOID: 'Void',
  OPENING_BALANCE: 'Opening balance',
};
const CLEARANCE: Record<string, [string, 'good' | 'bad' | 'warn' | 'neutral']> = {
  approved: ['Cleared', 'good'],
  missing: ['No approval', 'bad'],
  not_required: ['Not required', 'neutral'],
  unknown: ['Unchecked', 'warn'],
};
const FORM_TYPES = ['BUY', 'SELL', 'DEPOSIT', 'WITHDRAWAL', 'DIVIDEND', 'INTEREST', 'FEE'] as const;
type FormType = (typeof FORM_TYPES)[number];
const today = () => new Date().toISOString().slice(0, 10);

export function LedgerPanel({ accounts }: { accounts: Account[] }) {
  const [pick, setPick] = useState<number | null>(accounts[0]?.id ?? null);
  const [flash, setFlash] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (accounts.length === 0) return <EmptyState>No accounts yet.</EmptyState>;
  const acct = accounts.find((a) => a.id === pick) ?? accounts[0];
  if (!acct) return null;
  const isLedger = acct.holdings_source === 'ledger';
  return (
    <div className="stack">
      <Flash message={flash} onDismiss={() => setFlash(null)} />
      {err && <Alert>{err}</Alert>}
      <Field label="Account">
        {(id) => (
          <select id={id} className="pf-select" value={acct.id} onChange={(e) => setPick(Number(e.target.value))}>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {accountLabel(a)}
              </option>
            ))}
          </select>
        )}
      </Field>
      <div>
        <Chip tone={isLedger ? 'good' : 'neutral'}>{isLedger ? 'Ledger' : 'Snapshot'}</Chip>{' '}
        {acct.is_paper && <Chip tone="neutral">Paper</Chip>}{' '}
        {isLedger && <Chip tone="neutral">Lots: {acct.lot_method ?? 'FIFO (default)'}</Chip>}{' '}
        {isLedger && acct.ledger_start_date && <Chip tone="neutral">Since {acct.ledger_start_date}</Chip>}
      </div>
      {!isLedger && (
        <p className="muted">
          This account&apos;s positions are a snapshot (typed in or imported). Transactions recorded here are history
          only until you switch it to the ledger.
        </p>
      )}
      <Tabs
        key={acct.id}
        tabs={[
          {
            label: 'Transactions',
            content: (
              <Transactions
                acct={acct}
                onFlash={(m) => {
                  setErr(null);
                  setFlash(m);
                }}
                onError={setErr}
              />
            ),
          },
          {
            label: 'Add',
            content: (
              <AddTxn
                acct={acct}
                onFlash={(m) => {
                  setErr(null);
                  setFlash(m);
                }}
              />
            ),
          },
          { label: 'Lots', content: <Lots acct={acct} /> },
          {
            label: 'Import',
            content: (
              <CsvImport
                acct={acct}
                onFlash={(m) => {
                  setErr(null);
                  setFlash(m);
                }}
              />
            ),
          },
          {
            label: 'Ledger settings',
            content: (
              <Settings
                acct={acct}
                onFlash={(m) => {
                  setErr(null);
                  setFlash(m);
                }}
              />
            ),
          },
        ]}
      />
    </div>
  );
}

function Transactions({
  acct,
  onFlash,
  onError,
}: {
  acct: Account;
  onFlash: (m: string) => void;
  onError: (m: string | null) => void;
}) {
  const [showVoided, setShowVoided] = useState(true);
  const [ticker, setTicker] = useState('');
  const [type, setType] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [voidId, setVoidId] = useState<number | null>(null);
  const [why, setWhy] = useState('');
  const [confirmOpen, setConfirmOpen] = useState(false);
  const q = usePaged<Txn>(
    [...PF, 'txns', acct.id],
    `/accounts/${acct.id}/ledger/transactions`,
    { include_voided: showVoided },
    200,
  );
  const voidIt = usePfMutation(
    () => api.post(`/ledger/transactions/${voidId}/void`, { reason: why.trim() }),
    () => {
      onFlash(`Transaction #${voidId} voided.`);
      setVoidId(null);
      setWhy('');
    },
  );
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  const rows = q.items.filter(
    (t) =>
      (!type || t.type === type) &&
      (!ticker || (t.ticker ?? '').toLowerCase().includes(ticker.trim().toLowerCase())) &&
      (!from || t.trade_date >= from) &&
      (!to || t.trade_date <= to),
  );
  const voidable = rows.filter((t) => t.type !== 'VOID' && t.voided_by === null && t.voids_txn_id === null);
  return (
    <div className="stack">
      <div className="pf-toolbar">
        <Field label="Type">
          {(id) => (
            <select id={id} className="pf-select" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">All types</option>
              {[...FORM_TYPES, 'EMPLOYER_MATCH', 'SPLIT', 'OPENING_BALANCE', 'VOID'].map((t) => (
                <option key={t} value={t}>
                  {TYPE_LABELS[t]}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Ticker">
          {(id) => <input id={id} value={ticker} onChange={(e) => setTicker(e.target.value)} />}
        </Field>
        <Field label="From">
          {(id) => <input id={id} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />}
        </Field>
        <Field label="To">
          {(id) => <input id={id} type="date" value={to} onChange={(e) => setTo(e.target.value)} />}
        </Field>
        <label>
          <input type="checkbox" checked={showVoided} onChange={(e) => setShowVoided(e.target.checked)} /> Show voided
        </label>
      </div>
      <DataTable
        rows={rows}
        rowKey={(t) => t.txn_id}
        empty="No transactions match."
        columns={[
          { key: 'date', header: 'Date', render: (t) => <S t={t}>{t.trade_date}</S> },
          { key: 'type', header: 'Type', render: (t) => <S t={t}>{TYPE_LABELS[t.type] ?? t.type}</S> },
          { key: 'ticker', header: 'Ticker', render: (t) => <S t={t}>{t.ticker ?? ''}</S> },
          { key: 'qty', header: 'Qty', align: 'right', render: (t) => <S t={t}>{fmtQty6(t.quantity)}</S> },
          {
            key: 'price',
            header: 'Price',
            align: 'right',
            render: (t) => <S t={t}>{t.price === null || t.price === undefined ? '' : fmtMoney(t.price)}</S>,
          },
          {
            key: 'amount',
            header: 'Amount',
            align: 'right',
            render: (t) => <S t={t}>{t.amount ? fmtMoney(t.amount) : ''}</S>,
          },
          { key: 'method', header: 'Method', render: (t) => <S t={t}>{t.lot_method ?? ''}</S> },
          {
            key: 'clr',
            header: 'Clearance',
            render: (t) => {
              const c = t.clearance_status ? CLEARANCE[t.clearance_status] : undefined;
              return c ? <Chip tone={c[1]}>{c[0]}</Chip> : '';
            },
          },
          { key: 'note', header: 'Note', render: (t) => <S t={t}>{note(t)}</S> },
        ]}
      />
      {q.hasNextPage && (
        <button type="button" className="btn" disabled={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
          Load more ({q.items.length} of {q.total})
        </button>
      )}
      {voidable.length > 0 && (
        <div className="stack">
          <p>
            <strong>Void a transaction</strong> — it stays in the record, struck through; nothing is deleted.
          </p>
          <div className="pf-toolbar">
            <Field label="Transaction">
              {(id) => (
                <select
                  id={id}
                  className="pf-select"
                  value={voidId ?? ''}
                  onChange={(e) => setVoidId(e.target.value ? Number(e.target.value) : null)}
                >
                  <option value="">Choose…</option>
                  {voidable.map((t) => (
                    <option key={t.txn_id} value={t.txn_id}>
                      {`#${t.txn_id} · ${t.trade_date} · ${TYPE_LABELS[t.type] ?? t.type}${t.ticker ? ` ${t.ticker}` : ''}${t.amount ? ` · ${fmtMoney(t.amount)}` : ''}`}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Reason (required)">
              {(id) => <input id={id} value={why} onChange={(e) => setWhy(e.target.value)} />}
            </Field>
            <button
              type="button"
              className="btn danger"
              disabled={voidId === null || !why.trim()}
              onClick={() => {
                onError(null);
                voidIt.reset();
                setConfirmOpen(true);
              }}
            >
              Void
            </button>
          </div>
        </div>
      )}
      {confirmOpen && voidId !== null && (
        <ConfirmDialog
          title={`Void transaction #${voidId}?`}
          confirmLabel="Yes, void it"
          busy={voidIt.isPending}
          onCancel={() => setConfirmOpen(false)}
          onConfirm={() => voidIt.mutate(undefined, { onSettled: () => setConfirmOpen(false) })}
        >
          <p>It stays in the record, struck through, with the reason you gave. This cannot be undone.</p>
        </ConfirmDialog>
      )}
      <WriteError error={voidIt.error} />
    </div>
  );
}

function S({ t, children }: { t: Txn; children: React.ReactNode }) {
  const struck = t.voided_by !== null || t.type === 'VOID';
  return <span className={struck ? 'pf-struck' : ''}>{children}</span>;
}

function note(t: Txn): string {
  let n = t.memo ?? '';
  if (t.type === 'VOID') n = `voids #${t.voids_txn_id}` + (n ? ` — ${n}` : '');
  else if (t.voided_by !== null) n = `voided by #${t.voided_by}` + (n ? ` — ${n}` : '');
  if (t.contribution_source)
    n = `${t.contribution_source.charAt(0)}${t.contribution_source.slice(1).toLowerCase()} · ${n}`;
  return n;
}

interface EntryResult {
  txn: Txn;
  duplicate: boolean;
  realized: { realized_gain?: number | null }[];
}

function AddTxn({ acct, onFlash }: { acct: Account; onFlash: (m: string) => void }) {
  const [kind, setKind] = useState<FormType>('BUY');
  const [date, setDate] = useState(today());
  const [ticker, setTicker] = useState('');
  const [qty, setQty] = useState('');
  const [price, setPrice] = useState('');
  const [amount, setAmount] = useState('');
  const [fees, setFees] = useState('');
  const [lot, setLot] = useState('');
  const [source, setSource] = useState('');
  const [memo, setMemo] = useState('');
  const [local, setLocal] = useState<string | null>(null);
  const isLedger = acct.holdings_source === 'ledger';
  const show = {
    ticker: ['BUY', 'SELL', 'DIVIDEND', 'FEE'].includes(kind),
    qty: kind === 'BUY' || kind === 'SELL',
    price: kind === 'BUY' || kind === 'SELL',
    fees: kind === 'BUY' || kind === 'SELL',
    amount: !(kind === 'BUY' || kind === 'SELL'),
    lot: kind === 'SELL',
    source: kind === 'DEPOSIT',
  };
  const m = usePfMutation(
    () => {
      const base = { trade_date: date, ...(memo.trim() ? { memo: memo.trim() } : {}) };
      const t = ticker.trim().toUpperCase();
      const base2 = amount === '' ? {} : { amount: Number(amount) };
      if (kind === 'BUY' || kind === 'SELL') {
        return api.post<EntryResult>(`/accounts/${acct.id}/ledger/trades`, {
          ...base,
          ticker: t,
          side: kind,
          quantity: Number(qty),
          price: Number(price),
          fees: Number(fees || 0),
          ...(show.lot && lot ? { lot_method: lot } : {}),
        });
      }
      if (kind === 'DEPOSIT' || kind === 'WITHDRAWAL') {
        return api.post<EntryResult>(`/accounts/${acct.id}/ledger/cash`, {
          ...base,
          ...base2,
          direction: kind,
          ...(source ? { contribution_source: source } : {}),
        });
      }
      if (kind === 'FEE')
        return api.post<EntryResult>(`/accounts/${acct.id}/ledger/fees`, {
          ...base,
          ...base2,
          ...(t ? { ticker: t } : {}),
        });
      return api.post<EntryResult>(`/accounts/${acct.id}/ledger/income`, {
        ...base,
        ...base2,
        kind,
        ...(t ? { ticker: t } : {}),
      });
    },
    (r) => {
      let extra = '';
      if (r.txn.clearance_status === 'missing')
        extra = ' It has no pre-clearance approval on file; you have been notified.';
      if (r.realized.length)
        extra += ` Realized gain ${fmtMoney(
          r.realized.reduce((s, x) => s + (x.realized_gain ?? 0), 0),
          true,
        )}.`;
      onFlash(`${TYPE_LABELS[kind]} recorded.${extra}`);
      setQty('');
      setPrice('');
      setAmount('');
      setFees('');
      setMemo('');
    },
  );
  const submit = () => {
    if (show.ticker && kind !== 'FEE' && kind !== 'DIVIDEND' && !ticker.trim())
      return setLocal('Enter a ticker symbol.');
    if (kind === 'DIVIDEND' && !ticker.trim()) return setLocal('Enter a ticker symbol.');
    if (show.qty && !(Number(qty) > 0)) return setLocal('Enter a quantity above zero.');
    if (show.price && price === '') return setLocal('Enter a price.');
    if (show.amount && !(Number(amount) > 0)) return setLocal('Enter an amount above zero.');
    setLocal(null);
    m.mutate(undefined);
  };
  return (
    <div className="stack">
      {acct.is_paper && <p className="muted">Paper account: trades are not checked for pre-clearance.</p>}
      {!isLedger && (
        <Alert kind="warning">
          This is a snapshot account, so a transaction recorded here is history only: it does not change the positions
          shown.
        </Alert>
      )}
      <Field label="Type">
        {(id) => (
          <select id={id} className="pf-select" value={kind} onChange={(e) => setKind(e.target.value as FormType)}>
            {FORM_TYPES.map((t) => (
              <option key={t} value={t}>
                {TYPE_LABELS[t]}
              </option>
            ))}
          </select>
        )}
      </Field>
      <div className="grid cols-3">
        <Field label="Date">
          {(id) => <input id={id} type="date" max={today()} value={date} onChange={(e) => setDate(e.target.value)} />}
        </Field>
        {show.ticker && (
          <Field label={`Ticker${kind === 'FEE' ? ' (optional)' : ''}`}>
            {(id) => <input id={id} value={ticker} onChange={(e) => setTicker(e.target.value)} />}
          </Field>
        )}
        {show.qty && (
          <Field label="Shares">
            {(id) => (
              <input id={id} type="number" min="0" step="any" value={qty} onChange={(e) => setQty(e.target.value)} />
            )}
          </Field>
        )}
        {show.price && (
          <Field label="Price per share">
            {(id) => (
              <input
                id={id}
                type="number"
                min="0"
                step="0.0001"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
              />
            )}
          </Field>
        )}
        {show.amount && (
          <Field label="Amount ($)">
            {(id) => (
              <input
                id={id}
                type="number"
                min="0"
                step="0.01"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            )}
          </Field>
        )}
        {show.fees && (
          <Field label="Fees ($)">
            {(id) => (
              <input id={id} type="number" min="0" step="0.01" value={fees} onChange={(e) => setFees(e.target.value)} />
            )}
          </Field>
        )}
        {show.lot && (
          <Field label="Lot method">
            {(id) => (
              <select id={id} className="pf-select" value={lot} onChange={(e) => setLot(e.target.value)}>
                <option value="">(account default: {acct.lot_method ?? 'FIFO'})</option>
                {['FIFO', 'LIFO', 'HIFO'].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            )}
          </Field>
        )}
        {show.source && (
          <Field label="Money came from">
            {(id) => (
              <select id={id} className="pf-select" value={source} onChange={(e) => setSource(e.target.value)}>
                <option value="">—</option>
                {['EMPLOYEE', 'EMPLOYER', 'ROLLOVER', 'TRANSFER', 'OTHER'].map((x) => (
                  <option key={x} value={x}>
                    {x.charAt(0) + x.slice(1).toLowerCase()}
                  </option>
                ))}
              </select>
            )}
          </Field>
        )}
      </div>
      <Field label="Note (optional)">
        {(id) => <input id={id} value={memo} onChange={(e) => setMemo(e.target.value)} />}
      </Field>
      {local && <Alert kind="warning">{local}</Alert>}
      <WriteError error={m.error} />
      <div className="actions">
        <button type="button" className="btn primary" disabled={m.isPending} onClick={submit}>
          Record
        </button>
      </div>
    </div>
  );
}

function Lots({ acct }: { acct: Account }) {
  const q = usePaged<Lot>([...PF, 'lots', acct.id], `/accounts/${acct.id}/ledger/lots`, { open_only: true }, 200);
  if (acct.holdings_source !== 'ledger') {
    return (
      <p className="muted">Tax lots exist only for ledger accounts. Switch this account to the ledger to track them.</p>
    );
  }
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  return (
    <div className="stack">
      <strong>Open lots</strong>
      <DataTable
        rows={q.items}
        rowKey={(l) => l.open_transaction_id}
        empty="No open lots."
        columns={[
          { key: 't', header: 'Ticker', render: (l) => l.ticker ?? '' },
          { key: 'o', header: 'Opened', render: (l) => l.open_date ?? '' },
          { key: 's', header: 'Shares', align: 'right', render: (l) => fmtQty6(l.remaining_quantity) },
          {
            key: 'u',
            header: 'Unit cost',
            align: 'right',
            render: (l) => (l.basis_unknown ? 'unknown' : fmtMoney(l.unit_cost)),
          },
          {
            key: 'b',
            header: 'Cost basis',
            align: 'right',
            render: (l) => (l.basis_unknown ? 'unknown' : fmtMoney(l.basis_remaining)),
          },
        ]}
      />
      {q.items.some((l) => l.basis_unknown) && (
        <p className="muted pf-hint">
          Lots marked unknown were opened without a cost basis, so their gains and losses are not calculated (a cost of
          0 would make the whole value look like profit).
        </p>
      )}
    </div>
  );
}

const MAP_LABELS: [string, string][] = [
  ['date', 'Date *'],
  ['type', 'Type *'],
  ['ticker', 'Ticker'],
  ['quantity', 'Quantity'],
  ['price', 'Price'],
  ['amount', 'Amount'],
  ['fees', 'Fees'],
  ['external_ref', 'Reference / ID'],
  ['contribution_source', 'Money source'],
];

function CsvImport({ acct, onFlash }: { acct: Account; onFlash: (m: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [sug, setSug] = useState<CsvSuggestion | null>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [pv, setPv] = useState<LedgerPreview | null>(null);
  const form = (f: File, m?: Record<string, string | null>) => {
    const fd = new FormData();
    fd.append('file', f);
    if (m) fd.append('mapping', JSON.stringify(m));
    return fd;
  };
  const suggest = usePfMutation(
    () => api.upload<CsvSuggestion>(`/imports/ledger/${acct.id}/suggest`, form(file as File)),
    (s) => {
      setSug(s);
      setMapping(s.mapping);
      setPv(null);
    },
  );
  const preview = usePfMutation(
    () => api.upload<LedgerPreview>(`/imports/ledger/${acct.id}/preview`, form(file as File, mapping)),
    setPv,
  );
  const commit = usePfMutation(
    () => api.upload<LedgerImported>(`/imports/ledger/${acct.id}/commit`, form(file as File, mapping)),
    (r) => {
      onFlash(
        `Imported ${r.imported} transactions (${r.skipped} duplicates skipped).` +
          (r.missing_clearance ? ` ${r.missing_clearance} trade(s) have no pre-clearance approval.` : ''),
      );
      setFile(null);
      setSug(null);
      setPv(null);
    },
  );
  if (acct.holdings_source !== 'ledger') {
    return (
      <Alert kind="info">
        Transactions can only be imported into a ledger account. Switch this account to the ledger first.
      </Alert>
    );
  }
  const s = pv?.summary;
  return (
    <div className="stack">
      <strong>Import transactions from a CSV</strong>
      <p className="muted pf-hint">
        Fidelity&apos;s &quot;History for Account&quot; export and Vanguard&apos;s &quot;OfxDownload&quot; CSV are
        recognised automatically. Any other CSV: map its columns, review the preview, then import. Duplicates, rows
        dated on or before this account&apos;s ledger start (already in its opening balance) and money-market sweeps are
        skipped; nothing is written until you confirm.
      </p>
      <Field label="CSV file">
        {(id) => (
          <input
            id={id}
            type="file"
            accept=".csv"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setSug(null);
              setPv(null);
            }}
          />
        )}
      </Field>
      {file && !sug && (
        <div>
          <button
            type="button"
            className="btn primary"
            disabled={suggest.isPending}
            onClick={() => suggest.mutate(undefined)}
          >
            Read columns
          </button>
        </div>
      )}
      <ErrorNotice error={suggest.error} />
      {sug && (
        <>
          <p className="muted">{sug.rows} rows. Map the columns:</p>
          <div className="grid cols-3">
            {MAP_LABELS.map(([f, label]) => (
              <Field key={f} label={label}>
                {(id) => (
                  <select
                    id={id}
                    className="pf-select"
                    value={mapping[f] ?? ''}
                    onChange={(e) => {
                      setMapping({ ...mapping, [f]: e.target.value || null });
                      setPv(null);
                    }}
                  >
                    <option value="" />
                    {sug.headers.map((h) => (
                      <option key={h} value={h}>
                        {h}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
            ))}
          </div>
          <div>
            <button
              type="button"
              className="btn primary"
              disabled={preview.isPending}
              onClick={() => preview.mutate(undefined)}
            >
              Preview
            </button>
          </div>
          <ErrorNotice error={preview.error} />
        </>
      )}
      {pv && s && (
        <>
          <div>
            <Chip tone="good">{s['new'] ?? 0} new</Chip> <Chip tone="neutral">{s['duplicate'] ?? 0} duplicate</Chip>{' '}
            {(s['skipped'] ?? 0) > 0 && <Chip tone="neutral">{s['skipped']} skipped</Chip>}{' '}
            <Chip tone={(s['invalid'] ?? 0) > 0 ? 'bad' : 'neutral'}>{s['invalid'] ?? 0} invalid</Chip>
          </div>
          {pv.dry_run_error && <Alert>The rows do not fit this account&apos;s ledger: {pv.dry_run_error}</Alert>}
          <DataTable
            rows={pv.rows}
            rowKey={(r) => r.line}
            columns={[
              { key: 'l', header: 'Line', render: (r) => r.line },
              { key: 's', header: 'Status', render: (r) => r.status },
              { key: 't', header: 'Type', render: (r) => r.type ?? '' },
              { key: 'd', header: 'Date', render: (r) => r.trade_date ?? '' },
              { key: 'k', header: 'Ticker', render: (r) => r.ticker ?? '' },
              { key: 'q', header: 'Qty', align: 'right', render: (r) => fmtQty6(r.quantity) },
              {
                key: 'c',
                header: 'Cash',
                align: 'right',
                render: (r) => (r.cash_amount === null || r.cash_amount === undefined ? '' : fmtMoney(r.cash_amount)),
              },
              {
                key: 'n',
                header: 'Notes',
                render: (r) =>
                  [...(r.errors ?? []), ...(r.warnings ?? [])].join('; ') || r.skip_reason || r.reason || '',
              },
            ]}
          />
          {pv.truncated && <p className="muted pf-hint">Only the first 2000 rows are shown.</p>}
          <ErrorNotice error={commit.error} />
          <div>
            <button
              type="button"
              className="btn primary"
              disabled={!pv.can_import || commit.isPending}
              onClick={() => commit.mutate(undefined)}
            >
              Import {s['new'] ?? 0} new transaction{(s['new'] ?? 0) !== 1 ? 's' : ''}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function Settings({ acct, onFlash }: { acct: Account; onFlash: (m: string) => void }) {
  const [method, setMethod] = useState(acct.lot_method ?? '');
  const m = usePfMutation(
    () => api.patch<Account>(`/accounts/${acct.id}/lot-method`, { method: method || null }, { version: acct.version }),
    () => onFlash('Lot method saved.'),
  );
  if (acct.holdings_source !== 'ledger') {
    return (
      <p className="muted pf-hint">
        Switching an account between snapshot and ledger is not available in this view yet.
      </p>
    );
  }
  return (
    <div className="stack">
      <strong>Tax-lot method for future sales</strong>
      <Field label="Method" hint="Stored on each sale when it is recorded; changing it never changes past sales.">
        {(id) => (
          <select id={id} className="pf-select" value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="">(portfolio default)</option>
            {['FIFO', 'LIFO', 'HIFO'].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        )}
      </Field>
      <WriteError error={m.error} />
      <div>
        <button type="button" className="btn" disabled={m.isPending} onClick={() => m.mutate(undefined)}>
          Save method
        </button>
      </div>
    </div>
  );
}
