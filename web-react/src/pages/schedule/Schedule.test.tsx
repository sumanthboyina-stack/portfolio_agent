import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Schedule, { describeJobError } from './index';
import { ApiError } from '@/api/errors';
import { buildProgress, phaseBadge, runDuration, runSummary, type Run } from './phases';

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

class FakeEventSource {
  static all: FakeEventSource[] = [];
  listeners = new Map<string, ((e: unknown) => void)[]>();
  closed = false;
  constructor(public url: string) {
    FakeEventSource.all.push(this);
  }
  addEventListener(name: string, fn: (e: unknown) => void) {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), fn]);
  }
  close() {
    this.closed = true;
  }
  emit(name: string, data?: string) {
    for (const fn of this.listeners.get(name) ?? []) fn({ data });
  }
}

const KINDS = [
  { kind: 'morning', title: 'Morning', description: 'Event detection' },
  { kind: 'intraday', title: 'Intraday', description: 'Event check' },
  { kind: 'evening', title: 'Evening', description: 'Validate' },
  { kind: 'weekly', title: 'Weekly Analysis', description: 'LLM' },
];
const job = (over: Record<string, unknown> = {}) => ({
  job_id: 'a'.repeat(32),
  kind: 'morning',
  status: 'running',
  requested_by_me: true,
  created_at: '2026-12-01T10:00:00+00:00',
  started_at: '2026-12-01T10:00:05+00:00',
  finished_at: null,
  exit_code: null,
  has_log: true,
  cancel_requested: false,
  ...over,
});
const RUN: Run = {
  run_id: 'r1',
  job_type: 'morning',
  status: 'completed',
  started_at: '2026-12-01T06:30:00',
  finished_at: '2026-12-01T06:41:10',
  total_tickers: 12,
  phases: [{ phase: 'news', status: 'done', total: 12, completed: 11, failed: 1, ticker: '', note: '' }],
  scored: [],
};

interface Opts {
  jobs?: unknown[];
  post?: (url: string, body: unknown) => Response;
  calls?: { url: string; method: string; body?: unknown }[];
}
function setup(o: Opts = {}) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      o.calls?.push({ url, method, body });
      if (method === 'POST') return o.post ? o.post(url, body) : json(job({ status: 'queued' }), 202);
      if (url.includes('/jobs/kinds')) return json(KINDS);
      if (url.startsWith('/api/v1/admin/jobs'))
        return json({ items: o.jobs ?? [], next_cursor: null, total: (o.jobs ?? []).length });
      if (url.includes('/schedule/overview'))
        return json({
          cadence: '5d: daily',
          last_runs: [
            {
              job_type: 'morning',
              started_at: '2026-12-01T06:30:00',
              finished_at: '2026-12-01T06:41:10',
              status: 'completed',
            },
          ],
          checkpoint: null,
        });
      if (url.includes('/schedule/runs')) return json([RUN]);
      return json({}, 404);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <Schedule />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  FakeEventSource.all = [];
  vi.stubGlobal('EventSource', FakeEventSource);
});
afterEach(() => vi.unstubAllGlobals());

describe('Schedule page', () => {
  it('renders job buttons per kind, the schedule cards, last run and history', async () => {
    setup();
    expect(await screen.findByRole('button', { name: /Morning/ })).toBeEnabled();
    expect(screen.getByRole('button', { name: /Evening/ })).toBeEnabled();
    expect(screen.getByRole('button', { name: /Weekly Analysis/ })).toBeEnabled();
    const card = await screen.findByTestId('sched-morning');
    expect(within(card).getByText('LATEST')).toBeInTheDocument();
    expect(within(card).getByText(/5d: daily/)).toBeInTheDocument();
    expect(await screen.findByText('No jobs yet. Run a job to get started.')).toBeInTheDocument();
    expect(await screen.findByText('Historical Runs (1 runs)')).toBeInTheDocument();
    expect(screen.getByText('News 11/12 (1 failed)')).toBeInTheDocument();
  });

  it('starts a job with the kind in the body only', async () => {
    const calls: { url: string; method: string; body?: unknown }[] = [];
    setup({ calls });
    await userEvent.click(await screen.findByRole('button', { name: /Evening/ }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST')).toMatchObject({
        url: '/api/v1/admin/jobs',
        body: { kind: 'evening' },
      }),
    );
  });

  it('disables the other buttons while a job runs and turns the running kind into Stop', async () => {
    const calls: { url: string; method: string; body?: unknown }[] = [];
    setup({ jobs: [job()], calls });
    const stop = await screen.findByRole('button', { name: /Stop Morning/ });
    expect(screen.getByRole('button', { name: /Evening/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /Weekly Analysis/ })).toBeDisabled();
    expect(screen.getByText(/Morning pipeline is running/)).toBeInTheDocument();
    await userEvent.click(stop);
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST')?.url).toBe(`/api/v1/admin/jobs/${'a'.repeat(32)}/cancel`),
    );
  });

  it('keeps the scheduled batches up front and tucks every other job into a collapsed "More jobs" section', async () => {
    setup();
    const more = (await screen.findByText(/More jobs \(/)).closest('details') as HTMLDetailsElement;
    expect(more.open).toBe(false);
    expect(more).toContainElement(screen.getByRole('button', { name: /Weekly Analysis/ }));
    expect(more).not.toContainElement(screen.getByRole('button', { name: /Morning/ }));
    expect(more).not.toContainElement(screen.getByRole('button', { name: /Intraday/ }));
    expect(more).not.toContainElement(screen.getByRole('button', { name: /Evening/ }));
  });

  it('opens "More jobs" by itself while one of its jobs is active, so its Stop button is reachable', async () => {
    setup({ jobs: [job({ status: 'running', kind: 'weekly' })] });
    const stop = await screen.findByRole('button', { name: /Stop Weekly Analysis/ });
    expect((stop.closest('details') as HTMLDetailsElement).open).toBe(true);
  });

  it('disables every start button while a job is queued', async () => {
    setup({ jobs: [job({ status: 'queued', kind: 'weekly' })] });
    expect(await screen.findByRole('button', { name: /Stop Weekly Analysis/ })).toBeEnabled();
    expect(screen.getByRole('button', { name: /Morning/ })).toBeDisabled();
    expect(screen.getByText(/Weekly Analysis pipeline is queued/)).toBeInTheDocument();
  });

  it.each([
    [
      409,
      { title: 'Conflict', detail: 'A job is already queued or running.' },
      {},
      'A job is already queued or running.',
    ],
    [
      429,
      { title: 'Too Many Requests' },
      { 'Retry-After': '1800' },
      'Job limit reached (5 per hour). Try again in 30 minutes.',
    ],
  ])('shows the %s answer from starting a job', async (status, body, headers, expected) => {
    setup({ post: () => json(body, status, { 'Content-Type': 'application/problem+json', ...headers }) });
    await userEvent.click(await screen.findByRole('button', { name: /Morning/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent(expected);
  });

  it('tails the log over EventSource: lines are plain text, auto-scroll follows, `end` stops the stream', async () => {
    setup({ jobs: [job()] });
    await waitFor(() => expect(FakeEventSource.all).toHaveLength(1));
    const es = FakeEventSource.all[0]!;
    expect(es.url).toBe(`/api/v1/admin/jobs/${'a'.repeat(32)}/log`);
    const pre = await screen.findByLabelText('Raw log output');
    Object.defineProperty(pre, 'scrollHeight', { value: 900, configurable: true });
    await act(async () => {
      es.emit('log', '── Phase 1: News');
      es.emit('log', '<img src=x onerror=alert(1)> done');
      await new Promise((r) => setTimeout(r, 80));
    });
    expect(pre.textContent).toContain('<img src=x onerror=alert(1)> done');
    expect(pre.querySelector('img')).toBeNull();
    expect(pre.scrollTop).toBe(900);
    expect(screen.getByText(/Phase 1 – News/)).toBeInTheDocument();
    expect(es.closed).toBe(false);
    await act(async () => es.emit('end', JSON.stringify({ status: 'succeeded', exit_code: 0 })));
    expect(es.closed).toBe(true);
    expect(screen.getByText('Ended: succeeded (exit 0)')).toBeInTheDocument();
  });

  it('shows a disconnect notice when the stream errors and does not reconnect', async () => {
    setup({ jobs: [job()] });
    await waitFor(() => expect(FakeEventSource.all).toHaveLength(1));
    await act(async () => FakeEventSource.all[0]!.emit('error'));
    expect(FakeEventSource.all[0]!.closed).toBe(true);
    expect(screen.getByText(/Log stream disconnected/)).toBeInTheDocument();
    expect(FakeEventSource.all).toHaveLength(1);
  });

  it('shows a finished job in the history and replays its log from the start', async () => {
    setup({ jobs: [job({ status: 'succeeded', finished_at: '2026-12-01T10:10:00+00:00', exit_code: 0 })] });
    await waitFor(() => expect(FakeEventSource.all.length).toBeGreaterThan(0));
    expect(FakeEventSource.all[0]!.url).toContain('?from_start=true');
    expect(await screen.findByText('Last Run Output')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Morning/ })).toBeEnabled();
  });
});

describe('describeJobError', () => {
  it('maps 409 and 429', () => {
    expect(describeJobError(new ApiError({ status: 409, title: 'x' }))).toBe('A job is already queued or running.');
    expect(describeJobError(new ApiError({ status: 429, title: 'x' }))).toBe(
      'Job limit reached (5 per hour). Try again later.',
    );
    expect(describeJobError(new ApiError({ status: 500, title: 'x' }))).toBeNull();
  });
});

describe('phase helpers', () => {
  it('builds per-phase bars like the Streamlit tracker', () => {
    const p = buildProgress(RUN);
    expect(p.empty).toBeNull();
    const news = p.rows.find((r) => r.key === 'news');
    expect(news).toMatchObject({ status: 'done', pct: 100, text: '11 saved, 1 failed' });
    expect(p.rows.find((r) => r.key === 'apex')).toMatchObject({
      status: 'skipped',
      text: 'Skipped — not needed this run',
    }); // finished run: pending -> skipped
    const running = buildProgress({
      ...RUN,
      status: 'running',
      phases: [
        { phase: 'news', status: 'running', total: 10, completed: 4, failed: 0, ticker: 'AAPL', note: 'batch 1/2' },
      ],
    });
    expect(running.rows[0]).toMatchObject({
      status: 'running',
      pct: 40,
      text: '4 / 10 complete · AAPL in progress · batch 1/2',
    });
    expect(running.rows[1]).toMatchObject({ status: 'pending', text: 'Waiting…' });
    expect(buildProgress({ ...RUN, status: 'running', total_tickers: 0, phases: [] }).empty).toBe('starting');
    expect(buildProgress({ ...RUN, total_tickers: 0, phases: [] }).empty).toBe('finished');
  });
  it('summaries, duration, badge', () => {
    expect(runSummary({ ...RUN, job_type: 'intraday', phases: [] })).toBe('Event check — no triggers');
    expect(
      runSummary({
        ...RUN,
        job_type: 'evening',
        scored: [
          { horizon_days: 5, n: 3 },
          { horizon_days: 250, n: 0 },
        ],
      }),
    ).toBe('Scored — 5d: 3');
    expect(runDuration('2026-12-01T06:30:00', '2026-12-01T06:41:10')).toBe('11m 10s');
    expect(runDuration(null, 'x')).toBe('—');
    expect(phaseBadge('...Phase 3 ...').label).toBe('Phase 3 – Fundamentals');
    expect(phaseBadge('').label).toBe('Starting…');
  });
});
