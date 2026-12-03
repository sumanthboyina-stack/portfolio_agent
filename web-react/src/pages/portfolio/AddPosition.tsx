import { useState } from 'react';
import { api } from '@/api/client';
import { Alert } from '@/components/ui';
import { usePfMutation, type Account, type Holding } from './api';
import { accountLabel, ACCOUNT_TYPES } from './fmt';
import { Field, Modal, WriteError } from './parts';

const NEW = 'new';

/** Add exactly one position to an existing account, or to a new manual account (account_masked is the only identifier shown). */
export function AddPositionForm({
  accounts,
  onDone,
  onCancel,
}: {
  accounts: Account[];
  onDone: (msg: string) => void;
  onCancel?: () => void;
}) {
  const sorted = [...accounts].sort((a, b) => accountLabel(a).localeCompare(accountLabel(b)));
  const [chosen, setChosen] = useState<string>(sorted[0] ? String(sorted[0].id) : NEW);
  const [name, setName] = useState('');
  const [type, setType] = useState<string>('TAXABLE');
  const [ticker, setTicker] = useState('');
  const [shares, setShares] = useState('');
  const [cost, setCost] = useState('');
  const [local, setLocal] = useState<string | null>(null);
  const target = sorted.find((a) => String(a.id) === chosen);
  const m = usePfMutation(
    async () => {
      let accountId = Number(chosen);
      if (chosen === NEW) {
        const created = await api.post<Account>('/accounts', {
          broker: 'manual',
          display_name: name.trim(),
          account_type: type,
        });
        accountId = created.id;
      }
      const s = Number(shares);
      const c = Number(cost);
      return api.post<Holding>(`/accounts/${accountId}/positions`, {
        ticker: ticker.trim().toUpperCase(),
        shares: s,
        ...(c > 0 ? { avg_cost: c } : {}),
        as_of_date: new Date().toISOString().slice(0, 10),
      });
    },
    () =>
      onDone(
        `Added ${ticker.trim().toUpperCase()} to ${target?.display_name || (chosen === NEW ? name.trim() : '') || 'account'}.`,
      ),
  );
  const submit = () => {
    if (!ticker.trim()) return setLocal('Enter a ticker symbol.');
    if (chosen === NEW && !name.trim()) return setLocal('Give the new account a name.');
    if (!(Number(shares) > 0)) return setLocal('Enter a share count above zero.');
    setLocal(null);
    m.mutate(undefined);
  };
  return (
    <div className="stack">
      <Field label="Account" hint="Every account is its own bucket — adding here never affects other accounts.">
        {(id) => (
          <select id={id} className="pf-select" value={chosen} onChange={(e) => setChosen(e.target.value)}>
            {sorted.map((a) => (
              <option key={a.id} value={String(a.id)}>
                {accountLabel(a)}
              </option>
            ))}
            <option value={NEW}>＋ Create new account…</option>
          </select>
        )}
      </Field>
      {chosen === NEW ? (
        <div className="grid cols-2">
          <Field label="New account name">
            {(id) => (
              <input
                id={id}
                placeholder="e.g. Robinhood brokerage"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <Field label="Account type">
            {(id) => (
              <select id={id} className="pf-select" value={type} onChange={(e) => setType(e.target.value)}>
                {ACCOUNT_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t
                      .replace(/_/g, ' ')
                      .toLowerCase()
                      .replace(/\b\w/g, (c) => c.toUpperCase())}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
      ) : (
        target &&
        target.broker !== 'manual' && (
          <p className="muted pf-hint">
            This account is fed by a broker file. A position added here stays until the next import for this account
            replaces its complete holdings.
          </p>
        )
      )}
      <div className="grid cols-3">
        <Field label="Ticker">
          {(id) => <input id={id} placeholder="AAPL" value={ticker} onChange={(e) => setTicker(e.target.value)} />}
        </Field>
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
      {local && <Alert kind="warning">{local}</Alert>}
      <WriteError
        error={m.error}
        conflict={`${ticker.trim().toUpperCase() || 'That position'} is already in this account, or an account with that name already exists. Select the position in the holdings table to edit it.`}
      />
      <div className="actions">
        {onCancel && (
          <button type="button" className="btn" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button type="button" className="btn primary" disabled={m.isPending} onClick={submit}>
          Add position
        </button>
      </div>
    </div>
  );
}

export function AddPositionDialog({
  accounts,
  onClose,
  onDone,
}: {
  accounts: Account[];
  onClose: () => void;
  onDone: (m: string) => void;
}) {
  return (
    <Modal title="Add a position" onClose={onClose}>
      <AddPositionForm
        accounts={accounts}
        onCancel={onClose}
        onDone={(m) => {
          onDone(m);
          onClose();
        }}
      />
    </Modal>
  );
}
