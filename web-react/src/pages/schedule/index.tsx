import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import type { PageOf } from '@/api/usePaged';
import { Icon } from '@/components/Icon';
import { Alert, Card, DataTable, EmptyState, ErrorNotice, PageHeader, Spinner, type Column } from '@/components/ui';
import { useJobLog } from './logStream';
import {
  batchBanner,
  batchLabel,
  buildProgress,
  KIND_ICON,
  phaseBadge,
  PHASE_META,
  runDuration,
  runStatusLabel,
  runSummary,
  SCHEDULE_DEF,
  STATUS_COLOR,
  toLocal,
  type Run,
} from './phases';
import './schedule.css';

type Job = components['schemas']['JobOut'];
type Kind = components['schemas']['KindOut'];
type Overview = components['schemas']['ScheduleOverview'];

const ACTIVE = ['queued', 'running'];
/** The three scheduled batches stay one click away; every other job lives in the collapsed "More jobs" section. */
const PRIMARY_KINDS = ['morning', 'intraday', 'evening'];
const SEVERITY: Record<string, string> = {
  succeeded: '#059669',
  failed: '#DC2626',
  cancelled: '#6B7280',
  running: '#3B82F6',
  queued: '#D97706',
};

function wait(s: number): string {
  if (s < 90) return `${Math.ceil(s)} seconds`;
  if (s < 5400) return `${Math.ceil(s / 60)} minutes`;
  return `${Math.ceil(s / 3600)} hours`;
}
/** 409 = a job is already queued / running; 429 = the trigger limit; anything else goes through the shared notice. */
export function describeJobError(e: unknown): string | null {
  if (e instanceof ApiError && e.status === 409) return 'A job is already queued or running.';
  if (e instanceof ApiError && e.status === 429)
    return `Job limit reached (5 per hour). ${e.retryAfter ? `Try again in ${wait(e.retryAfter)}.` : 'Try again later.'}`;
  return null;
}

export function ProgressView({ run }: { run: Run }) {
  const prog = useMemo(() => buildProgress(run), [run]);
  if (prog.empty === 'finished') return <p className="muted caption">Run finished — no phase data recorded.</p>;
  if (prog.empty === 'starting') return <p className="muted caption">Job starting up…</p>;
  return (
    <div className="sched-progress" aria-label="Pipeline progress">
      <div className="sched-banner">{batchBanner(run.job_type, run.total_tickers)}</div>
      <ol className="sched-dots">
        {prog.rows.map((r) => (
          <li key={r.key} style={{ color: STATUS_COLOR[r.status] }}>
            <span
              className="sched-dot"
              style={{ background: STATUS_COLOR[r.status], boxShadow: `0 0 0 3px ${STATUS_COLOR[r.status]}33` }}
            />
            <span>
              <Icon name={PHASE_META[r.key]?.icon ?? 'circle'} size={13} /> {PHASE_META[r.key]?.label ?? r.key}
            </span>
          </li>
        ))}
      </ol>
      <div className="sched-bars">
        {prog.rows.map((r) => (
          <div className="sched-bar-row" key={r.key}>
            <div className="sched-bar-label" style={{ color: STATUS_COLOR[r.status] }}>
              {PHASE_META[r.key]?.num} <Icon name={PHASE_META[r.key]?.icon ?? 'circle'} size={14} />{' '}
              {PHASE_META[r.key]?.label ?? r.key}
            </div>
            <div
              className="sched-bar-track"
              role="progressbar"
              aria-valuenow={r.pct}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={PHASE_META[r.key]?.label ?? r.key}
            >
              <div className="sched-bar-fill" style={{ width: `${r.pct}%`, background: STATUS_COLOR[r.status] }} />
            </div>
            <div className="sched-bar-text">{r.text}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function LogViewer({ jobId, fromStart, live }: { jobId: string; fromStart: boolean; live: boolean }) {
  const { lines, omitted, status, end } = useJobLog(jobId, fromStart);
  const box = useRef<HTMLPreElement | null>(null);
  const [auto, setAuto] = useState(true);
  useEffect(() => {
    const el = box.current;
    if (auto && el) el.scrollTop = el.scrollHeight;
  }, [lines, auto]);
  const text = (omitted > 0 ? `[… ${omitted} earlier lines omitted …]\n` : '') + lines.join('\n');
  const badge = phaseBadge(text);
  return (
    <div>
      <div className="sched-log-head">
        {live ? (
          <span className="muted">
            <Icon name={badge.icon} size={13} /> {badge.label} · {lines.length + omitted} lines
          </span>
        ) : (
          <span className="muted">{lines.length + omitted} lines</span>
        )}
        <span className="muted" role="status">
          {status === 'connecting' && 'Connecting…'}
          {status === 'live' && 'Streaming…'}
          {status === 'ended' &&
            `Ended: ${end?.status ?? 'finished'}${end?.exit_code != null ? ` (exit ${end.exit_code})` : ''}`}
          {status === 'error' && 'Log stream disconnected. Reload to read it again.'}
        </span>
        <label className="sched-auto">
          <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Auto-scroll
        </label>
      </div>
      <pre
        ref={box}
        className="sched-log"
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable log must be reachable by keyboard
        tabIndex={0}
        aria-label="Raw log output"
        onScroll={(e) => {
          const el = e.currentTarget;
          setAuto(el.scrollHeight - el.scrollTop - el.clientHeight < 40);
        }}
      >
        {text}
      </pre>
    </div>
  );
}

export default function Schedule() {
  const qc = useQueryClient();
  const [viewId, setViewId] = useState<string | null>(null);
  const [fromStart, setFromStart] = useState(false);
  const [runIdx, setRunIdx] = useState(0);
  const [actionError, setActionError] = useState<unknown>(null);
  const [moreOpen, setMoreOpen] = useState(false);

  const kinds = useQuery({ queryKey: ['admin', 'job-kinds'], queryFn: () => api.get<Kind[]>('/admin/jobs/kinds') });
  const jobs = useQuery({
    queryKey: ['admin', 'jobs'],
    queryFn: () => api.get<PageOf<Job>>('/admin/jobs', { query: { limit: 40 } }),
    refetchInterval: (q) => (q.state.data?.items.some((j) => ACTIVE.includes(j.status)) ? 3000 : false),
  });
  const active = jobs.data?.items.find((j) => ACTIVE.includes(j.status)) ?? null;
  const overview = useQuery({
    queryKey: ['admin', 'schedule-overview'],
    queryFn: () => api.get<Overview>('/admin/schedule/overview'),
  });
  const runs = useQuery({
    queryKey: ['admin', 'schedule-runs'],
    queryFn: () => api.get<Run[]>('/admin/schedule/runs', { query: { limit: 40 } }),
    refetchInterval: active ? 3000 : false,
  });

  // When the active job ends, the history / last-run cards must catch up.
  const wasActive = useRef(false);
  useEffect(() => {
    if (wasActive.current && !active) {
      void qc.invalidateQueries({ queryKey: ['admin', 'schedule-overview'] });
      void qc.invalidateQueries({ queryKey: ['admin', 'schedule-runs'] });
    }
    wasActive.current = active !== null;
  }, [active, qc]);

  const start = useMutation({
    mutationFn: (kind: string) => api.post<Job>('/admin/jobs', { kind }),
    onMutate: () => setActionError(null),
    onSuccess: (j) => {
      setViewId(j.job_id);
      setFromStart(true);
    },
    onError: (e) => setActionError(e),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['admin', 'jobs'] }),
  });
  const stop = useMutation({
    mutationFn: (id: string) => api.post<Job>(`/admin/jobs/${id}/cancel`),
    onMutate: () => setActionError(null),
    onError: (e) => setActionError(e),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['admin', 'jobs'] }),
  });

  const kindTitle = (k: string) => kinds.data?.find((x) => x.kind === k)?.title ?? k;
  const items = jobs.data?.items ?? [];
  // The viewer shows the chosen job, else the running one, else the newest job that has a log.
  const shown = items.find((j) => j.job_id === viewId) ?? active ?? items.find((j) => j.has_log) ?? null;
  const shownLive = shown !== null && ACTIVE.includes(shown.status);
  const runList = runs.data ?? [];
  const latestRun = runList[0];
  const lastBy = new Map((overview.data?.last_runs ?? []).map((r) => [r.job_type, r]));
  const latestJt =
    [...lastBy.values()].sort((a, b) => (b.started_at ?? '').localeCompare(a.started_at ?? ''))[0]?.job_type ?? null;
  const errText = describeJobError(actionError);

  const jobCols: Column<Job>[] = [
    { key: 'kind', header: 'Job', render: (j) => kindTitle(j.kind) },
    { key: 'created', header: 'Queued', render: (j) => toLocal(j.created_at, true) },
    { key: 'dur', header: 'Duration', render: (j) => runDuration(j.started_at, j.finished_at) },
    {
      key: 'status',
      header: 'Status',
      render: (j) => (
        <span style={{ color: SEVERITY[j.status], fontWeight: 600 }}>
          {j.status.charAt(0).toUpperCase() + j.status.slice(1)}
          {j.cancel_requested && j.status !== 'cancelled' ? ' (stopping)' : ''}
          {j.exit_code !== null && j.exit_code !== 0 ? ` · exit ${j.exit_code}` : ''}
        </span>
      ),
    },
    { key: 'by', header: 'Started by', render: (j) => (j.requested_by_me ? 'You' : 'Another admin') },
    {
      key: 'log',
      header: 'Log',
      render: (j) =>
        j.has_log ? (
          <button
            className="btn"
            onClick={() => {
              setViewId(j.job_id);
              setFromStart(true);
            }}
          >
            View log
          </button>
        ) : (
          <span className="muted">—</span>
        ),
    },
  ];
  const runCols: Column<Run>[] = [
    { key: 'batch', header: 'Batch', render: (r) => batchLabel(r.job_type) },
    { key: 'started', header: 'Started', render: (r) => toLocal(r.started_at, true) },
    { key: 'dur', header: 'Duration', render: (r) => runDuration(r.started_at, r.finished_at) },
    { key: 'sum', header: 'Summary', render: (r) => runSummary(r) },
    { key: 'status', header: 'Status', render: (r) => runStatusLabel(r.status) },
  ];

  const renderKind = (k: Kind) => {
    const thisRunning = active?.kind === k.kind;
    const otherRunning = active !== null && !thisRunning;
    return thisRunning && active ? (
      <button
        key={k.kind}
        className="btn danger"
        title="Click to stop this job"
        disabled={stop.isPending || active.cancel_requested}
        onClick={() => stop.mutate(active.job_id)}
      >
        <Icon name="stop" size={16} /> Stop {k.title}
      </button>
    ) : (
      <button
        key={k.kind}
        className="btn"
        title={k.description}
        disabled={otherRunning || start.isPending || jobs.isLoading}
        onClick={() => start.mutate(k.kind)}
      >
        <Icon name={KIND_ICON[k.kind] ?? 'play_arrow'} size={16} /> {k.title}
      </button>
    );
  };
  const moreKinds = (kinds.data ?? []).filter((k) => !PRIMARY_KINDS.includes(k.kind));
  const moreActive = active !== null && moreKinds.some((k) => k.kind === active.kind);

  return (
    <div className="sched">
      <PageHeader
        title="Pipeline Schedule & Logs"
        subtitle="Monitor daily runs, trigger manual jobs, and stream live output"
        actions={
          <button
            className="btn"
            onClick={() => {
              void qc.invalidateQueries({ queryKey: ['admin'] });
            }}
          >
            <Icon name="refresh" size={16} /> Refresh
          </button>
        }
      />

      <Card title="Run Controls">
        {kinds.isLoading && <Spinner />}
        {kinds.isError && <ErrorNotice error={kinds.error} />}
        <div className="sched-controls">
          {(kinds.data ?? []).filter((k) => PRIMARY_KINDS.includes(k.kind)).map(renderKind)}
        </div>
        {moreKinds.length > 0 && (
          <details
            className="sched-more"
            open={moreOpen || moreActive}
            onToggle={(e) => setMoreOpen(e.currentTarget.open)}
          >
            <summary>More jobs ({moreKinds.length})</summary>
            <div className="sched-controls">{moreKinds.map(renderKind)}</div>
          </details>
        )}
        <p className="muted caption">
          Running job turns into Stop. Other buttons disable while a job is active. A job runs in the worker process;
          queued jobs start when it picks them up.
        </p>
        {errText ? <Alert kind="error">{errText}</Alert> : <ErrorNotice error={actionError} />}
      </Card>

      {overview.isError && <ErrorNotice error={overview.error} />}
      <div className="sched-cards">
        {SCHEDULE_DEF.map((d) => {
          const lr = lastBy.get(d.job);
          const isLatest = d.job === latestJt && !active;
          const completed = lr?.status === 'completed';
          const errored = lr?.status === 'error';
          const col = completed ? '#059669' : errored ? '#DC2626' : '#D97706';
          const tone = isLatest ? (completed ? 'ok' : errored ? 'bad' : 'warn') : '';
          return (
            <div key={d.job} className={`sched-card ${tone}`} data-testid={`sched-${d.job}`}>
              <Icon name={d.icon} size={20} />
              <div className="sched-card-title">
                <strong>{d.name}</strong>
                {isLatest && <span className="sched-badge">{errored ? 'FAILED' : 'LATEST'}</span>}
              </div>
              <div className="muted sched-timing">
                <Icon name="schedule" size={12} /> {d.timing}
              </div>
              <p>
                {d.desc}
                {d.job === 'morning' ? (overview.data?.cadence ?? '') : ''}
              </p>
              <div className="sched-last">
                <div className="sched-last-label">Last Run</div>
                {lr ? (
                  <div style={{ color: col, fontWeight: 700, fontSize: '0.72rem' }}>
                    <span className="sched-dot-sm" style={{ background: col }} /> {toLocal(lr.started_at)}
                  </div>
                ) : (
                  <div className="muted" style={{ fontSize: '0.72rem' }}>
                    never run
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {active && (
        <div className="sched-running" role="status">
          <Icon name="autorenew" size={22} />
          <div>
            <strong>
              {kindTitle(active.kind)} pipeline is {active.status === 'queued' ? 'queued' : 'running'}
            </strong>
            <p>
              Job {active.job_id.slice(0, 8)} · {active.requested_by_me ? 'started by you' : 'started by another admin'}
            </p>
          </div>
        </div>
      )}

      {shown && (
        <Card title={shownLive ? 'Live Output' : 'Last Run Output'}>
          <p className="muted caption">
            {shownLive
              ? 'Streaming live (server-sent events)'
              : `${kindTitle(shown.kind)} · ${toLocal(shown.created_at, true)}`}
          </p>
          {latestRun && latestRun.status === 'running' && shownLive && <ProgressView run={latestRun} />}
          <LogViewer
            key={`${shown.job_id}-${fromStart}`}
            jobId={shown.job_id}
            fromStart={fromStart || !shownLive}
            live={shownLive}
          />
        </Card>
      )}

      {overview.data?.checkpoint && (
        <Card title="Saved Checkpoint">
          <p className="muted caption">
            Saved at: {overview.data.checkpoint.saved_at} · Run date: {overview.data.checkpoint.run_date}
          </p>
          {overview.data.checkpoint.phases.map((p) => (
            <div className="sched-cp" key={p.phase}>
              <strong>{p.phase.charAt(0).toUpperCase() + p.phase.slice(1)}</strong>: {p.pending_count} tickers pending —{' '}
              {p.pending.slice(0, 10).join(', ')}
              {p.pending_count > 10 ? '…' : ''}
              <br />
              <span className="sched-cp-err">Error: {p.error}</span>
            </div>
          ))}
        </Card>
      )}

      <Card title="Job History">
        {jobs.isLoading && <Spinner />}
        {jobs.isError && <ErrorNotice error={jobs.error} />}
        {jobs.data && (
          <DataTable
            rows={items}
            columns={jobCols}
            rowKey={(j) => j.job_id}
            empty="No jobs yet. Run a job to get started."
          />
        )}
      </Card>

      <Card title={`Historical Runs (${runList.length} runs)`}>
        {runs.isLoading && <Spinner />}
        {runs.isError && <ErrorNotice error={runs.error} />}
        {runs.data && runList.length === 0 && (
          <EmptyState>No pipeline runs found yet. Run a job to get started.</EmptyState>
        )}
        {runList.length > 0 && (
          <>
            <DataTable rows={runList} columns={runCols} rowKey={(r) => r.run_id} />
            <p>
              <strong>View a past run:</strong>
            </p>
            <label className="sr-only" htmlFor="hist-sel">
              Select run
            </label>
            <select id="hist-sel" value={runIdx} onChange={(e) => setRunIdx(Number(e.target.value))}>
              {runList.map((r, i) => (
                <option key={r.run_id} value={i}>
                  {toLocal(r.started_at, true)} [{batchLabel(r.job_type)}] {runStatusLabel(r.status)}
                </option>
              ))}
            </select>
            {runList[runIdx] && <ProgressView run={runList[runIdx]} />}
          </>
        )}
      </Card>
    </div>
  );
}
