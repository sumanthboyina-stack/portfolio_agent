import { Link } from 'react-router-dom';
import { Alert, Card, EmptyState, ErrorNotice, Metric, Spinner } from '@/components/ui';
import { useWealth } from './api';
import { brokerLabel, DASH, fmtMoney, titleCase } from './fmt';

const GREEN = new Set(['DEPOSIT', 'DIVIDEND', 'INTEREST', 'EMPLOYER_MATCH']);
const RED = new Set(['WITHDRAWAL', 'FEE']);

export function Overview({ go }: { go: (section: string) => void }) {
  const q = useWealth();
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNotice error={q.error} />;
  const w = q.data;
  const gain = w.unrealized_gain;
  const active = w.goals.filter((g) => g.status === 'ACTIVE');
  return (
    <div className="stack">
      <p className="muted">
        Tracked brokerage assets only: imported securities plus cash reported by your accounts. This is not a complete
        net-worth statement; debts, property, and accounts not added here are excluded.
      </p>
      <div className="grid cols-4">
        <Metric label="Tracked assets" value={fmtMoney(w.tracked_assets)} />
        <Metric label="Investments" value={fmtMoney(w.securities_value)} />
        <Metric
          label="Cash on file"
          value={w.cash_account_count ? fmtMoney(w.cash_on_file) : DASH}
          hint="Cash is shown only when an account statement includes a cash balance."
        />
        <Metric
          label="Unrealized gain/loss"
          value={gain !== null && gain !== undefined ? fmtMoney(gain, true) : DASH}
          tone={gain === null || gain === undefined ? undefined : gain > 0 ? 'pos' : gain < 0 ? 'neg' : 'flat'}
          hint={
            w.unrealized_gain_pct !== null && w.unrealized_gain_pct !== undefined
              ? `${w.unrealized_gain_pct >= 0 ? '+' : ''}${w.unrealized_gain_pct.toFixed(2)}%`
              : 'Shown only when cost basis is recorded for every valued position.'
          }
        />
      </div>
      {w.unvalued_positions > 0 && (
        <Alert kind="warning">
          {w.unvalued_positions} position{w.unvalued_positions !== 1 ? 's' : ''}{' '}
          {w.unvalued_positions === 1 ? 'has' : 'have'} no current value and are excluded from tracked assets. Review
          prices in the Holdings section.
        </Alert>
      )}
      <div className="grid cols-2">
        <Card title={`Accounts · ${w.account_count} tracked`}>
          {w.accounts.length === 0 ? (
            <>
              <EmptyState>Add an investment account to see your portfolio here.</EmptyState>
              <button type="button" className="btn" onClick={() => go('accounts')}>
                Set up accounts
              </button>
            </>
          ) : (
            <div className="stack">
              {w.accounts.map((a) => (
                <div key={a.id} className="card">
                  <strong>{a.display_name || a.account_masked || `Account ${a.id}`}</strong> · {brokerLabel(a.broker)}
                  <div className="grid cols-2">
                    <Metric label="Investments" value={a.valued_positions ? fmtMoney(a.securities_value) : DASH} />
                    <Metric
                      label="Cash"
                      value={
                        a.cash_amount !== null && a.cash_amount !== undefined ? fmtMoney(a.cash_amount) : 'Not reported'
                      }
                    />
                  </div>
                  <span className="muted">
                    {a.valued_positions} of {a.position_count} positions valued
                  </span>
                </div>
              ))}
              <div>
                <button type="button" className="btn" onClick={() => go('holdings')}>
                  View holdings and allocation
                </button>
              </div>
            </div>
          )}
        </Card>
        <Card title={`Financial goals · ${w.active_goal_count} active`}>
          <p className="muted">
            Targets are personal planning notes. They are not linked to account balances or presented as funded
            progress.
          </p>
          {active.length === 0 && (
            <EmptyState>No active goals yet. Add a target to keep your plans visible.</EmptyState>
          )}
          <div className="stack">
            {active.map((g) => (
              <div key={g.id} className="card">
                <strong>{g.name}</strong>
                <div className="muted">{titleCase(g.goal_type)}</div>
                <div className="muted">
                  {[
                    g.target_amount !== null && g.target_amount !== undefined
                      ? `Target · ${fmtMoney(g.target_amount)}`
                      : null,
                    g.target_date ? `By · ${g.target_date}` : null,
                  ]
                    .filter(Boolean)
                    .join(' · ') || 'No target amount or date set'}
                </div>
              </div>
            ))}
          </div>
          <p>
            <Link to="/profile">Manage goals and profile</Link>
          </p>
        </Card>
      </div>
      <Card title={`Recent account activity · ${w.activity.length} transactions`}>
        {w.activity.length === 0 ? (
          <>
            <EmptyState>
              No transaction-ledger activity to show. Add transactions from Accounts &amp; Imports.
            </EmptyState>
            <button type="button" className="btn" onClick={() => go('accounts')}>
              Open accounts and transactions
            </button>
          </>
        ) : (
          w.activity.map((t) => (
            <div key={t.txn_id} className="pf-actrow">
              <div>
                <div>
                  <strong>
                    {t.type_label}
                    {t.ticker ? ` · ${t.ticker}` : ''}
                  </strong>
                </div>
                <div className="muted">
                  {t.date} · {t.account_name}
                </div>
              </div>
              <div
                className={GREEN.has(t.type) ? 'pos' : RED.has(t.type) ? 'neg' : ''}
                style={{
                  whiteSpace: 'nowrap',
                  fontWeight: 600,
                  color: GREEN.has(t.type) || RED.has(t.type) ? undefined : 'var(--primary)',
                }}
              >
                {t.amount !== null && t.amount !== undefined ? fmtMoney(t.amount) : DASH}
              </div>
            </div>
          ))
        )}
      </Card>
    </div>
  );
}
