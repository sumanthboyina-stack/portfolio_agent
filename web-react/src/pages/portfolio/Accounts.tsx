import { useState } from 'react';
import { api } from '@/api/client';
import { Alert, DataTable, EmptyState, ErrorNotice, Spinner } from '@/components/ui';
import { AddPositionForm } from './AddPosition';
import { ImportFlow } from './Imports';
import { LedgerPanel } from './Ledger';
import { usePfMutation, useAccounts, useHoldings, useWealth, type Account, type WealthAccount } from './api';
import { accountTypeLabel, ACCOUNT_TYPES, brokerLabel, fmtMoney, RETIREMENT_TYPES, titleCase } from './fmt';
import { ConfirmDialog, Field, Flash, Modal, Tile, WriteError } from './parts';

export function AccountsSection() {
  const aq = useAccounts();
  const wq = useWealth();
  const hq = useHoldings('all');
  const [flash, setFlash] = useState<string | null>(null);
  if (aq.isPending || wq.isPending) return <Spinner />;
  if (aq.isError) return <ErrorNotice error={aq.error} />;
  const active = aq.accounts.filter((a) => a.status === 'active');
  const archived = aq.accounts.filter((a) => a.status !== 'active');
  const wealth = new Map((wq.data?.accounts ?? []).map((w) => [w.id, w]));
  return (
    <div className="stack">
      <Flash message={flash} onDismiss={() => setFlash(null)} />
      <Tile title="Accounts" badge={`${active.length} account${active.length !== 1 ? 's' : ''}`} open>
        <p className="muted">
          Holdings come from file imports or manual entry — there is no live broker connection. An account is identified
          by its broker and account number; its name is just a label you can change.
        </p>
        {wq.isError && <ErrorNotice error={wq.error} />}
        {active.length === 0 && (
          <EmptyState>No accounts yet. Import a holdings file or add a position manually below.</EmptyState>
        )}
        {[...active]
          .sort(
            (a, b) =>
              brokerLabel(a.broker).localeCompare(brokerLabel(b.broker)) ||
              (a.display_name ?? '').localeCompare(b.display_name ?? ''),
          )
          .map((a) => (
            <AccountCard
              key={a.id}
              a={a}
              w={wealth.get(a.id)}
              prices={priceRange(hq.items.filter((h) => h.account_id === a.id).map((h) => h.price_as_of))}
              onFlash={setFlash}
            />
          ))}
        {archived.length > 0 && (
          <details>
            <summary>Archived accounts ({archived.length})</summary>
            {archived.map((a) => (
              <ArchivedRow key={a.id} a={a} onFlash={setFlash} />
            ))}
          </details>
        )}
      </Tile>

      <Tile title="What each holding is" badge="stock · ETF · fund · money market · …">
        <p className="muted">
          Classified automatically from market data. The same security is shared across every account that holds it, so
          a manual override is not offered here yet.
        </p>
        {hq.items.length === 0 ? (
          <EmptyState>No holdings yet.</EmptyState>
        ) : (
          <DataTable
            rows={[...new Map(hq.items.map((h) => [h.ticker, h])).values()]}
            rowKey={(h) => h.ticker}
            columns={[
              {
                key: 'ticker',
                header: 'Ticker',
                render: (h) => (h.ticker.toUpperCase().startsWith('CIT:') ? '(no ticker)' : h.ticker),
              },
              { key: 'name', header: 'Name', render: (h) => h.description ?? '' },
              { key: 'type', header: 'Type', render: (h) => h.instrument_type ?? 'UNKNOWN' },
              { key: 'class', header: 'Asset class', render: (h) => h.asset_class ?? 'UNKNOWN' },
            ]}
          />
        )}
      </Tile>

      <Tile title="Transactions & ledger" badge="trades · lots · CSV">
        <LedgerPanel accounts={active} />
      </Tile>

      <Tile title="Import holdings" badge="choose file → map accounts → preview → confirm">
        <ImportFlow onDone={setFlash} />
      </Tile>

      <Tile title="Add a position manually">
        <AddPositionForm accounts={active} onDone={setFlash} />
      </Tile>
    </div>
  );
}

function priceRange(dates: (string | null | undefined)[]): string[] {
  return [...new Set(dates.filter((d): d is string => !!d).map((d) => d.slice(0, 10)))].sort();
}

function AccountCard({
  a,
  w,
  prices,
  onFlash,
}: {
  a: Account;
  w: WealthAccount | undefined;
  prices: string[];
  onFlash: (m: string) => void;
}) {
  const [edit, setEdit] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const name = a.display_name || a.account_masked || 'Unnamed account';
  const archive = usePfMutation(
    () => api.post(`/accounts/${a.id}/archive`, undefined, { version: a.version }),
    () => onFlash(`Archived ${name}.`),
  );
  const remove = usePfMutation(
    () => api.delete<{ positions_removed: number }>(`/accounts/${a.id}`, { version: a.version }),
    (r) => {
      const n = r.positions_removed;
      onFlash(`Removed ${n} position${n !== 1 ? 's' : ''} from ${name}.`);
    },
  );
  const planBits = [
    a.plan_name,
    a.provider,
    a.statement_period_end ? `statement ${a.statement_period_end}` : null,
    a.vested_balance ? `vested ${fmtMoney(a.vested_balance)}` : null,
    a.loan_balance ? `loan ${fmtMoney(a.loan_balance)} (not a holding)` : null,
  ].filter(Boolean);
  const valued = w?.valued_positions ?? 0;
  return (
    <div className="card pf-acct" aria-label={`Account ${name}`}>
      <div>
        <div className="pf-acct-name">
          {name} <small>{a.account_masked}</small>
        </div>
        <div className="pf-line">
          {brokerLabel(a.broker)} · {accountTypeLabel(a.account_type)}
        </div>
        {planBits.length > 0 && <div className="pf-line">{planBits.join(' · ')}</div>}
      </div>
      <div>
        <div>
          <b>{valued ? fmtMoney(w?.securities_value) : '—'}</b> securities{' '}
          <span className="muted">
            ({valued} of {w?.position_count ?? 0} valued)
          </span>
          {w?.cash_amount !== null && w?.cash_amount !== undefined ? (
            <>
              {' · '}cash <b>{fmtMoney(w.cash_amount)}</b>
            </>
          ) : (
            ' · cash unknown'
          )}
        </div>
        {prices.length > 0 && (
          <div className="pf-line faint">
            prices as of {prices[0]}
            {prices.length > 1 ? ` → ${prices[prices.length - 1]}` : ''}
          </div>
        )}
      </div>
      <div>
        <div className="row-actions">
          <button type="button" className="btn small" onClick={() => setEdit(true)}>
            Edit
          </button>
          <button
            type="button"
            className="btn small"
            disabled={archive.isPending}
            onClick={() => archive.mutate(undefined)}
            title="Hide it from Portfolio and totals; positions, cash and history are kept and it can be restored below."
          >
            Archive
          </button>
          <button
            type="button"
            className="btn small danger"
            onClick={() => setConfirm(true)}
            title={`Permanently delete all holdings and cash recorded for ${name}`}
          >
            Delete
          </button>
        </div>
        <ErrorNotice error={archive.error} />
        <WriteError error={remove.error} />
      </div>
      {edit && <EditAccount a={a} onClose={() => setEdit(false)} onFlash={onFlash} />}
      {confirm && (
        <ConfirmDialog
          title={`Remove ${name} permanently?`}
          confirmLabel="Yes, remove permanently"
          busy={remove.isPending}
          onCancel={() => setConfirm(false)}
          onConfirm={() => remove.mutate(undefined, { onSettled: () => setConfirm(false) })}
        >
          <Alert kind="warning">
            You&apos;re about to permanently remove{' '}
            <b>
              {w?.position_count ?? 0} position{(w?.position_count ?? 0) !== 1 ? 's' : ''}
            </b>{' '}
            in <b>{name}</b> from your portfolio, together with its recorded cash balance. This can&apos;t be undone —
            to restore them you&apos;ll need to import the holdings file again. If you only want it out of the way, use
            Archive instead.
          </Alert>
        </ConfirmDialog>
      )}
    </div>
  );
}

function EditAccount({ a, onClose, onFlash }: { a: Account; onClose: () => void; onFlash: (m: string) => void }) {
  const [name, setName] = useState(a.display_name ?? '');
  const [type, setType] = useState(
    a.account_type && (ACCOUNT_TYPES as readonly string[]).includes(a.account_type) ? a.account_type : 'OTHER',
  );
  const [plan, setPlan] = useState(a.plan_name ?? '');
  const [prov, setProv] = useState(a.provider ?? '');
  const [vest, setVest] = useState(String(a.vested_balance ?? 0));
  const [loan, setLoan] = useState(String(a.loan_balance ?? 0));
  const retirement = RETIREMENT_TYPES.includes(a.account_type ?? '');
  const m = usePfMutation(
    () => {
      const body: Record<string, unknown> = {};
      if (name.trim() && name.trim() !== (a.display_name ?? '')) body['display_name'] = name.trim();
      if (type !== a.account_type) body['account_type'] = type;
      if (retirement) {
        body['plan_name'] = plan.trim() || null;
        body['provider'] = prov.trim() || null;
        body['vested_balance'] = Number(vest) > 0 ? Number(vest) : null;
        body['loan_balance'] = Number(loan) > 0 ? Number(loan) : null;
      }
      if (Object.keys(body).length === 0) return Promise.resolve(a);
      return api.patch<Account>(`/accounts/${a.id}`, body, { version: a.version });
    },
    () => {
      onFlash(`Updated ${name || a.display_name || 'account'}.`);
      onClose();
    },
  );
  return (
    <Modal title="Edit account" onClose={onClose}>
      <Field label="Account name">
        {(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Account type" hint="Drives the tax treatment shown on the card (taxable, tax-deferred, tax-free).">
        {(id) => (
          <select id={id} className="pf-select" value={type} onChange={(e) => setType(e.target.value)}>
            {ACCOUNT_TYPES.map((t) => (
              <option key={t} value={t}>
                {titleCase(t)}
              </option>
            ))}
          </select>
        )}
      </Field>
      {retirement && (
        <>
          <p className="muted">Retirement plan details (optional)</p>
          <Field label="Plan name">
            {(id) => <input id={id} value={plan} onChange={(e) => setPlan(e.target.value)} />}
          </Field>
          <Field label="Provider">
            {(id) => <input id={id} value={prov} onChange={(e) => setProv(e.target.value)} />}
          </Field>
          <Field label="Vested balance ($, 0 = not stated)">
            {(id) => (
              <input id={id} type="number" min="0" step="100" value={vest} onChange={(e) => setVest(e.target.value)} />
            )}
          </Field>
          <Field label="Loan balance ($, not a holding)">
            {(id) => (
              <input id={id} type="number" min="0" step="100" value={loan} onChange={(e) => setLoan(e.target.value)} />
            )}
          </Field>
        </>
      )}
      <WriteError error={m.error} conflict="An account with that name already exists." />
      <div className="actions">
        <button type="button" className="btn" onClick={onClose}>
          Cancel
        </button>
        <button type="button" className="btn primary" disabled={m.isPending} onClick={() => m.mutate(undefined)}>
          Save
        </button>
      </div>
    </Modal>
  );
}

function ArchivedRow({ a, onFlash }: { a: Account; onFlash: (m: string) => void }) {
  const name = a.display_name || a.account_masked;
  const restore = usePfMutation(
    () => api.post(`/accounts/${a.id}/restore`, undefined, { version: a.version }),
    () => onFlash(`Restored ${name}.`),
  );
  return (
    <div className="pf-actrow">
      <span>
        <strong>{name}</strong> · {brokerLabel(a.broker)} <span className="muted">{a.account_masked}</span>
      </span>
      <span>
        <button
          type="button"
          className="btn small"
          disabled={restore.isPending}
          onClick={() => restore.mutate(undefined)}
        >
          Restore
        </button>
        <ErrorNotice error={restore.error} />
      </span>
    </div>
  );
}
