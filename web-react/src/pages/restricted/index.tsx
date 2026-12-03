import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '@/api/client';
import { useAuth } from '@/auth/AuthProvider';
import { Alert, Card, ErrorNotice, PageHeader, Spinner } from '@/components/ui';
import type { components } from '@/api/schema';
import './restricted.css';

type Restricted = components['schemas']['RestrictedOut'];
type Skip = components['schemas']['SkipOut'];
type Removed = components['schemas']['Removed'];

const TICKER = /^[A-Za-z0-9.\-^=]{1,20}$/;
const PHASES = ['news', 'research', 'fundamentals', 'all'] as const;

/** Destructive actions ask first: one click arms the button, the second confirms. */
function ConfirmRemove({ ticker, onConfirm, disabled }: { ticker: string; onConfirm: () => void; disabled?: boolean }) {
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <button
        type="button"
        className="btn small"
        aria-label={`Remove ${ticker}`}
        title={`Remove ${ticker}`}
        onClick={() => setArmed(true)}
      >
        Remove
      </button>
    );
  }
  return (
    <span className="rl-confirm" role="group" aria-label={`Confirm removing ${ticker}`}>
      <span>Remove {ticker}?</span>
      <button type="button" className="btn small danger" disabled={disabled} onClick={onConfirm}>
        Yes, remove
      </button>
      <button type="button" className="btn small" onClick={() => setArmed(false)}>
        Cancel
      </button>
    </span>
  );
}

function Badge({ children, tone }: { children: string; tone: 'danger' | 'neutral' }) {
  return <span className={`rl-badge ${tone}`}>{children}</span>;
}

function MyRestricted() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ['restricted'], queryFn: () => api.get<Restricted[]>('/restricted') });
  const [ticker, setTicker] = useState('');
  const [reason, setReason] = useState('');
  const [msg, setMsg] = useState<{ kind: 'success' | 'warning'; text: string } | null>(null);
  const done = () => qc.invalidateQueries({ queryKey: ['restricted'] });
  const add = useMutation({
    mutationFn: (v: { ticker: string; reason: string | null }) => api.post<Restricted>('/restricted', v),
    onSuccess: (_d, v) => {
      setMsg({ kind: 'success', text: `Added ${v.ticker} to your restricted list.` });
      setTicker('');
      setReason('');
      return done();
    },
  });
  const remove = useMutation({
    mutationFn: (t: string) => api.delete<Removed>(`/restricted/${encodeURIComponent(t)}`),
    onSuccess: (_d, t) => {
      setMsg({ kind: 'success', text: `Removed ${t} from your restricted list.` });
      return done();
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    const t = ticker.trim().toUpperCase();
    if (!t) return setMsg({ kind: 'warning', text: 'Enter a ticker.' });
    if (!TICKER.test(t)) return setMsg({ kind: 'warning', text: 'Enter a valid ticker (letters, digits, . - ^ =).' });
    setMsg(null);
    add.mutate({ ticker: t, reason: reason.trim() || null });
  }

  const rows = list.data ?? [];
  return (
    <Card className="rl-section">
      <div className="rl-head">
        <h2 className="card-title">My Restricted Tickers</h2>
        {list.data && <Badge tone="danger">{`${rows.length} blocked`}</Badge>}
      </div>
      <p className="muted">
        Tickers here are blocked from new recommendations for YOU (checked by the clearance agent before every trade
        call). Each member keeps their own list.
      </p>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <ErrorNotice error={add.error ?? remove.error} />
      {list.isLoading ? (
        <Spinner />
      ) : list.isError ? (
        <ErrorNotice error={list.error} />
      ) : rows.length === 0 ? (
        <Alert kind="success">No tickers currently restricted.</Alert>
      ) : (
        rows.map((r) => (
          <div className="rl-row" key={r.ticker}>
            <strong>{r.ticker}</strong>
            <span>{r.reason || '—'}</span>
            <ConfirmRemove ticker={r.ticker} disabled={remove.isPending} onConfirm={() => remove.mutate(r.ticker)} />
          </div>
        ))
      )}
      <form className="rl-form" onSubmit={submit} aria-label="Add restricted ticker">
        <input
          type="text"
          aria-label="Ticker"
          placeholder="XYZ"
          maxLength={20}
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
        />
        <input
          type="text"
          aria-label="Reason"
          placeholder="Reason for restriction…"
          maxLength={300}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <button type="submit" className="btn primary" disabled={add.isPending}>
          Add
        </button>
      </form>
    </Card>
  );
}

function PipelineSkip() {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ['admin', 'pipeline-skip'],
    queryFn: () => api.get<Skip[]>('/admin/pipeline-skip'),
  });
  const [ticker, setTicker] = useState('');
  const [phases, setPhases] = useState<string[]>([]);
  const [reason, setReason] = useState('');
  const [msg, setMsg] = useState<{ kind: 'success' | 'warning'; text: string } | null>(null);
  const done = () => qc.invalidateQueries({ queryKey: ['admin', 'pipeline-skip'] });
  const add = useMutation({
    mutationFn: (v: { ticker: string; phases: string[]; reason: string | null }) =>
      api.put<Skip>(`/admin/pipeline-skip/${encodeURIComponent(v.ticker)}`, { phases: v.phases, reason: v.reason }),
    onSuccess: (_d, v) => {
      setMsg({ kind: 'success', text: `Added ${v.ticker} to pipeline skip list.` });
      setTicker('');
      setPhases([]);
      setReason('');
      return done();
    },
  });
  const remove = useMutation({
    mutationFn: (t: string) => api.delete<Removed>(`/admin/pipeline-skip/${encodeURIComponent(t)}`),
    onSuccess: (_d, t) => {
      setMsg({ kind: 'success', text: `Removed ${t} from pipeline skip list.` });
      return done();
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    const t = ticker.trim().toUpperCase();
    if (!t) return setMsg({ kind: 'warning', text: 'Enter a ticker.' });
    if (!TICKER.test(t)) return setMsg({ kind: 'warning', text: 'Enter a valid ticker (letters, digits, . - ^ =).' });
    if (phases.length === 0) return setMsg({ kind: 'warning', text: 'Select at least one phase.' });
    setMsg(null);
    add.mutate({ ticker: t, phases, reason: reason.trim() || null });
  }

  const rows = list.data ?? [];
  return (
    <Card className="rl-section">
      <div className="rl-head">
        <h2 className="card-title">Pipeline Skip</h2>
        {list.data && <Badge tone="neutral">{`${rows.length} tickers`}</Badge>}
      </div>
      <p className="muted">
        Tickers here are silently skipped in the listed pipeline phases (e.g. ETFs with no fundamentals data, or
        delisted tickers). <code>all</code> skips every phase — treated as complete for the day. Admin-only: this is
        shared pipeline configuration, not a personal list.
      </p>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <ErrorNotice error={add.error ?? remove.error} />
      {list.isLoading ? (
        <Spinner />
      ) : list.isError ? (
        <ErrorNotice error={list.error} />
      ) : rows.length === 0 ? (
        <Alert kind="success">No tickers currently skipped in the pipeline.</Alert>
      ) : (
        rows.map((r) => (
          <div className="rl-row skip" key={r.ticker}>
            <strong>{r.ticker}</strong>
            <span>{r.phases.join(', ') || '—'}</span>
            <span>{r.reason || '—'}</span>
            <ConfirmRemove ticker={r.ticker} disabled={remove.isPending} onConfirm={() => remove.mutate(r.ticker)} />
          </div>
        ))
      )}
      <form className="rl-form skip" onSubmit={submit} aria-label="Add pipeline skip">
        <input
          type="text"
          aria-label="Skip ticker"
          placeholder="IVV"
          maxLength={20}
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
        />
        <fieldset className="rl-phases" style={{ border: 0, margin: 0, padding: 0 }}>
          <legend className="sr-only">Phases</legend>
          {PHASES.map((p) => (
            <label key={p}>
              <input
                type="checkbox"
                checked={phases.includes(p)}
                onChange={(e) => setPhases((cur) => (e.target.checked ? [...cur, p] : cur.filter((x) => x !== p)))}
              />{' '}
              {p}
            </label>
          ))}
        </fieldset>
        <input
          type="text"
          aria-label="Skip reason"
          placeholder="Reason for skipping…"
          maxLength={200}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <button type="submit" className="btn primary" disabled={add.isPending}>
          Add
        </button>
      </form>
    </Card>
  );
}

export default function Page() {
  const { isAdmin } = useAuth();
  return (
    <>
      <PageHeader title="Restricted List Manager" />
      <MyRestricted />
      {isAdmin && <PipelineSkip />}
    </>
  );
}
