import { useState } from 'react';
import { Link } from 'react-router-dom';
import { EmptyState, ErrorNotice, Spinner } from '@/components/ui';
import { useHealth } from './api';
import { fmtMoney, titleCase } from './fmt';

const ORDER = ['ACTION', 'WATCH', 'UNKNOWN', 'GOOD'] as const;
const LABEL: Record<string, string> = { ACTION: 'Action', WATCH: 'Watch', UNKNOWN: 'Unknown', GOOD: 'Good' };
const EXPLAIN: Record<string, string> = {
  ACTION: 'over a limit or far outside a band',
  WATCH: 'close to a limit or outside a band',
  UNKNOWN: 'not enough data to judge — never counted as good',
  GOOD: 'inside your limits',
};
const TONE: Record<string, string> = { ACTION: 'bad', WATCH: 'warn', UNKNOWN: 'neutral', GOOD: 'good' };
const DISCLAIMER =
  'Portfolio Health compares your holdings with your own profile and limits. It is educational, not investment, tax or legal advice, and it does not tell you to buy or sell anything.';

function Counts({ counts }: { counts: Record<string, number> }) {
  return (
    <div>
      {ORDER.map((s) => {
        const n = counts[s] ?? 0;
        return (
          <span
            key={s}
            title={EXPLAIN[s]}
            className={`pf-chip ${n ? TONE[s] : ''}`}
            style={{ marginRight: 6, cursor: 'help' }}
          >
            {n} {LABEL[s]}
          </span>
        );
      })}
    </div>
  );
}

export function HealthSection() {
  const q = useHealth();
  const [scopeKey, setScopeKey] = useState('household');
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  const h = q.data;
  if (h.scopes.length === 0) {
    return (
      <EmptyState>
        You don&apos;t have a portfolio here yet. Add an account on the Accounts page and your checkup will appear.
      </EmptyState>
    );
  }
  const household = h.scopes.find((s) => s.scope === 'household') ?? h.scopes[0];
  const scope = h.scopes.find((s) => s.scope === scopeKey) ?? household;
  if (!household || !scope) return null;
  const rank = (s: string) => ORDER.indexOf(s as (typeof ORDER)[number]);
  const p = h.profile;
  const src =
    ({ DEFAULT: 'default', QUIZ: 'from your quiz', PICKED: 'chosen by you' } as Record<string, string>)[
      (p?.source ?? '').toUpperCase()
    ] ?? (p?.source ?? '').toLowerCase();
  return (
    <div className="stack">
      <div className="grid cols-4">
        {ORDER.map((s) => (
          <div key={s} className="card">
            <div className="metric-label">{LABEL[s]}</div>
            <div className={`metric-value ${s === 'ACTION' ? 'neg' : s === 'GOOD' ? 'pos' : ''}`}>
              {(household.counts ?? {})[s] ?? 0}
            </div>
          </div>
        ))}
      </div>
      <p className="muted">
        There is no single overall score on purpose: a number can hide the one thing that needs your attention. Unknown
        means the data to judge is missing — it is never counted as good.
      </p>
      {p?.profile && (
        <p className="muted">
          Judged against your {titleCase(p.profile)} profile ({src}) and a {fmtMoney(p.reserve_amount)} emergency
          reserve ({(p.reserve_source ?? '').toUpperCase() === 'USER' ? 'your own' : 'default'}). Change these on the{' '}
          <Link to="/profile">Profile page</Link>.
        </p>
      )}
      <div className="field">
        <label htmlFor="health-scope">Look at</label>
        <select
          id="health-scope"
          className="pf-select"
          value={scope.scope}
          onChange={(e) => setScopeKey(e.target.value)}
        >
          {h.scopes.map((s) => (
            <option key={s.scope} value={s.scope}>
              {`${s.label} — ${(s.counts ?? {})['ACTION'] ?? 0} action · ${(s.counts ?? {})['WATCH'] ?? 0} watch · ${(s.counts ?? {})['UNKNOWN'] ?? 0} unknown`}
            </option>
          ))}
        </select>
      </div>
      {scope.scope !== 'household' && (
        <p className="muted">
          This slice is judged on its own value against the same limits. Your allocation targets, emergency reserve,
          profile and restricted list apply to the household as a whole.
        </p>
      )}
      <div>
        <Counts counts={scope.counts ?? {}} />
        <span className="muted"> of {fmtMoney(scope.total_value)}</span>
      </div>
      {[...(scope.checks ?? [])]
        .sort((a, b) => rank(a.status) - rank(b.status))
        .map((c) => (
          <div key={c.key} className={`pf-health-row ${c.status}`}>
            <span className={`pf-chip ${TONE[c.status] ?? ''}`}>{LABEL[c.status] ?? c.status}</span>{' '}
            <strong>{c.title}</strong>
            <div>{c.summary}</div>
            {(c.reason_codes ?? []).length > 0 && (
              <div className="muted pf-hint">Reason codes: {(c.reason_codes ?? []).join(', ')}</div>
            )}
          </div>
        ))}
      <p className="muted pf-hint">{DISCLAIMER}</p>
    </div>
  );
}
