import { useState } from 'react';
import { api } from '@/api/client';
import { Alert, DataTable, ErrorNotice } from '@/components/ui';
import { usePfMutation, type ImportCommitted, type ImportPreview } from './api';
import { brokerLabel, fmtMoney } from './fmt';
import { Field, Modal } from './parts';

const BROKER_META: Record<string, { label: string; instructions: string }> = {
  fidelity: {
    label: 'Fidelity',
    instructions: 'Fidelity → Accounts & Trade → Portfolio → Positions → Download (CSV).',
  },
  vanguard: { label: 'Vanguard', instructions: 'Vanguard → My Accounts → Holdings → Download → CSV.' },
  other: {
    label: 'Other broker',
    instructions:
      'Schwab, E*TRADE, Robinhood, Merrill, Webull, Chase, or any other broker: open the Holdings / Positions page, look for Download or Export (CSV or Excel), upload it here. A retirement-plan statement (PDF) also works.',
  },
};
const STEPS = ['Choose file', 'Name accounts', 'Preview changes', 'Confirm'];

export function Steps({ active }: { active: number }) {
  return (
    <div className="pf-steps" aria-label="Import steps">
      {STEPS.map((s, i) => (
        <span
          key={s}
          className={i === active ? 'on' : i < active ? 'done' : 'todo'}
          aria-current={i === active ? 'step' : undefined}
        >
          {i + 1} {s}
        </span>
      ))}
    </div>
  );
}

/** Choose file -> (name unnumbered accounts) -> preview -> confirm. The server holds the parsed rows in a draft; commit sends only choices. */
export function ImportFlow({ onDone, onCancel }: { onDone: (msg: string) => void; onCancel?: () => void }) {
  const [broker, setBroker] = useState('fidelity');
  const [brokerName, setBrokerName] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [removeMissing, setRemoveMissing] = useState(false);

  const upload = usePfMutation(
    () => {
      const f = new FormData();
      f.append('file', file as File);
      f.append('broker', broker);
      if (broker === 'other' && brokerName.trim()) f.append('broker_name', brokerName.trim());
      return api.upload<ImportPreview>('/imports/holdings', f);
    },
    (p) => {
      setPreview(p);
      setLabels(Object.fromEntries((p.unnamed_groups ?? []).map((g) => [g, g || `${brokerLabel(p.broker)} account`])));
    },
  );
  const choices = { labels, ...(preview?.is_statement ? { remove_missing: removeMissing } : {}) };
  const repreview = usePfMutation(
    () => api.post<ImportPreview>(`/imports/holdings/${preview?.draft_id}/preview`, choices),
    setPreview,
  );
  const commit = usePfMutation(
    () => api.post<ImportCommitted>(`/imports/holdings/${preview?.draft_id}/commit`, choices),
    (r) => onDone(r.message),
  );
  const discard = usePfMutation(
    () => api.delete(`/imports/holdings/${preview?.draft_id}`),
    () => {
      setPreview(null);
      setFile(null);
      setLabels({});
    },
  );

  if (!preview) {
    const meta = BROKER_META[broker];
    return (
      <div className="stack">
        <Steps active={0} />
        <div className="grid cols-2">
          <Field
            label="Broker"
            hint="Fidelity and Vanguard CSVs are detected automatically; anything else is read by the generic extractor."
          >
            {(id) => (
              <select id={id} className="pf-select" value={broker} onChange={(e) => setBroker(e.target.value)}>
                {Object.entries(BROKER_META).map(([k, m]) => (
                  <option key={k} value={k}>
                    {m.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          {broker === 'other' && (
            <Field
              label="Broker name (optional)"
              hint="e.g. Charles Schwab. Shown on the account and used to match it on your next import."
            >
              {(id) => (
                <input
                  id={id}
                  type="text"
                  maxLength={40}
                  value={brokerName}
                  placeholder="Charles Schwab"
                  onChange={(e) => setBrokerName(e.target.value)}
                />
              )}
            </Field>
          )}
          <Field label="Holdings export (CSV or Excel) or a retirement-plan statement (PDF)">
            {(id) => (
              <input
                id={id}
                type="file"
                accept=".csv,.xlsx,.pdf"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            )}
          </Field>
        </div>
        <p className="muted pf-hint">{meta?.instructions}</p>
        <p className="muted pf-hint">
          An import <b>replaces the complete holdings</b> of each account in the file (including positions added
          manually to it) and records its cash line separately. Other accounts are untouched.
        </p>
        <ErrorNotice error={upload.error} />
        <div className="actions">
          {onCancel && (
            <button type="button" className="btn" onClick={onCancel}>
              Cancel
            </button>
          )}
          <button
            type="button"
            className="btn primary"
            disabled={!file || upload.isPending}
            onClick={() => upload.mutate(undefined)}
          >
            {upload.isPending ? 'Parsing…' : 'Preview import'}
          </button>
        </div>
      </div>
    );
  }

  const unnamed = preview.unnamed_groups ?? [];
  const accountsIn = preview.accounts ?? [];
  const warnings = preview.warnings ?? [];
  if (preview.status === 'needs_labels') {
    const ready = unnamed.every((g) => (labels[g] ?? '').trim());
    return (
      <div className="stack">
        <Steps active={1} />
        <Alert kind="warning">
          {unnamed.length} account(s) in this file have no account number. Give each one a nickname so it is tracked as
          its own account (re-use the same nickname next time to update it).
        </Alert>
        {unnamed.map((g) => (
          <Field key={g || '_'} label={`Nickname for ${g ? `'${g}'` : 'the unnamed account'}`}>
            {(id) => (
              <input id={id} value={labels[g] ?? ''} onChange={(e) => setLabels({ ...labels, [g]: e.target.value })} />
            )}
          </Field>
        ))}
        <ErrorNotice error={repreview.error} />
        <div className="actions">
          <button type="button" className="btn" onClick={() => discard.mutate(undefined)}>
            Start over
          </button>
          <button
            type="button"
            className="btn primary"
            disabled={!ready || repreview.isPending}
            onClick={() => repreview.mutate(undefined)}
          >
            Continue to preview
          </button>
        </div>
      </div>
    );
  }

  const t = preview.totals ?? {};
  return (
    <div className="stack">
      <Steps active={2} />
      <p>
        <b>{brokerLabel(preview.broker)}</b> · {accountsIn.length} account{accountsIn.length !== 1 ? 's' : ''} ·
        statement date <b>{preview.statement_date ?? 'not in file (import date will be used)'}</b>
      </p>
      <p>
        <span className="pos">
          <b>{t['added'] ?? 0}</b> to add
        </span>
        {' · '}
        <span style={{ color: 'var(--warning)' }}>
          <b>{t['updated'] ?? 0}</b> to update
        </span>
        {' · '}
        <span className="neg">
          <b>{t['removed'] ?? 0}</b> to remove
        </span>
        {' · '}
        <span className="muted">
          <b>{t['unchanged'] ?? 0}</b> unchanged
        </span>
        {' · '}
        <span className="muted">
          cash for <b>{t['cash_accounts'] ?? 0}</b> account{(t['cash_accounts'] ?? 0) !== 1 ? 's' : ''}
        </span>
      </p>
      {warnings.map((w) => (
        <Alert key={w} kind="warning">
          {w}
        </Alert>
      ))}
      {preview.is_statement && (
        <label>
          <input type="checkbox" checked={removeMissing} onChange={(e) => setRemoveMissing(e.target.checked)} /> Also
          remove positions in these accounts that are not on this statement
        </label>
      )}
      {accountsIn.map((a) => (
        <div key={`${a.label}-${a.account_masked}`} className="card">
          {a.ledger_managed ? (
            <>
              <strong>{a.label}</strong> · {a.positions} positions in file · managed by its transaction ledger
              <p className="muted pf-hint">
                This account&apos;s positions come from its ledger, so the file will be <b>compared, not applied</b>:
                nothing in it changes.
                {a.ledger_matches !== null &&
                  a.ledger_matches !== undefined &&
                  (a.ledger_matches ? ' Everything matches.' : ` ${a.ledger_differences ?? 0} difference(s).`)}
              </p>
            </>
          ) : (
            <>
              <strong>{a.label}</strong> <span className="muted">{a.account_masked}</span> · {a.positions} positions in
              file
              {a.cash_amount !== null && a.cash_amount !== undefined
                ? ` · cash ${fmtMoney(a.cash_amount)}`
                : ' · no cash line (cash will be unknown)'}
              <DataTable
                rows={[
                  ...a.added.map((x) => ({ change: 'add', ticker: x })),
                  ...a.updated.map((x) => ({ change: 'update', ticker: x })),
                  ...a.removed.map((x) => ({ change: 'remove', ticker: x })),
                ]}
                rowKey={(r) => `${r.change}-${r.ticker}`}
                empty="No changes for this account."
                columns={[
                  { key: 'change', header: 'Change', render: (r) => r.change },
                  { key: 'ticker', header: 'Ticker', render: (r) => r.ticker },
                ]}
              />
              {a.unchanged > 0 && <p className="muted pf-hint">Unchanged: {a.unchanged} position(s)</p>}
            </>
          )}
        </div>
      ))}
      <ErrorNotice error={commit.error ?? repreview.error} />
      <div className="actions">
        <button type="button" className="btn" onClick={() => discard.mutate(undefined)}>
          Start over
        </button>
        <button
          type="button"
          className="btn"
          disabled={repreview.isPending}
          onClick={() => repreview.mutate(undefined)}
        >
          Refresh preview
        </button>
        <button
          type="button"
          className="btn primary"
          disabled={commit.isPending}
          onClick={() => commit.mutate(undefined)}
        >
          {commit.isPending ? 'Importing…' : 'Confirm & import'}
        </button>
      </div>
    </div>
  );
}

export function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: (m: string) => void }) {
  return (
    <Modal title="Update holdings" onClose={onClose} wide>
      <ImportFlow
        onCancel={onClose}
        onDone={(m) => {
          onDone(m);
          onClose();
        }}
      />
    </Modal>
  );
}
