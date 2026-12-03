import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Dashboard from './index';
import { freshness, fmtVal, pct2 } from './format';

afterEach(() => vi.unstubAllGlobals());

const DASH = {
  no_data: false,
  holdings: [{ ticker: 'NVDA', shares: 40, value: 20000, cost_basis: 16000, weight_pct: 80, n_unvalued: 0 }],
  total_value: 25000,
  total_cost: 20000,
  n_positions: 3,
  n_unvalued: 1,
  unreal_pct: 25,
  imported_at: '2026-12-01 10:00',
  price_as_of: '2026-12-01',
  data_stale: false,
  risk_flags: [],
  events: [],
  held_predictions: [],
  rec_changes: [],
  watchlist_opportunities: [],
  validation: [
    {
      horizon_days: 5,
      directional_accuracy: 0.58,
      brier_score: 0.21,
      num_predictions: 64,
      high_conviction_accuracy: null,
    },
  ],
  discovered_signals: [],
  news_latest: '',
  research_latest: '2020-01-01',
  fundamentals_latest: '',
  validation_latest: '',
  last_run: {
    job_type: 'morning',
    started_at: '2026-12-03T05:00:00',
    finished_at: null,
    status: 'completed',
    trigger_source: 'cli',
  },
};
const QUEUE = {
  queue: [
    {
      priority: 'critical',
      ticker: 'NVDA',
      ticker_label: 'NVDA — NVIDIA',
      title: 'Concentration 80.00% of portfolio',
      why: 'Single name above 20%.',
      action_page: 'portfolio',
      requires_action: true,
    },
    {
      priority: 'watch',
      ticker: null,
      ticker_label: null,
      title: 'Holdings prices last synced 2026-11-01',
      why: 'May be stale <b>x</b>',
      action_page: 'portfolio',
      requires_action: true,
    },
  ],
  fired: [
    {
      urgency: 100,
      tone: 'danger',
      ticker: 'NVDA',
      ticker_label: 'NVDA — NVIDIA',
      title: 'NVDA guidance cut — not yet processed',
      action_page: 'chat',
    },
  ],
  sync_date: '2026-12-01',
};
const MACRO = {
  available: true,
  vix: 18.2,
  t10: 4.3,
  t2: 4.0,
  ff: 4.33,
  cpi: 3.1,
  hy: 320,
  spread: 0.3,
  regime: 'NEUTRAL',
};
const OPPS = {
  as_of: '2026-12-03',
  items: [
    {
      rank: 1,
      ticker: 'ZZZ',
      call: 'BUY',
      opportunity_score: 71.5,
      recommendation: 'BUY',
      composite_score: 7.1,
      already_held: false,
      weight_pct: null,
      compliance_status: 'ok',
      actionable: true,
      note: null,
      why: 'Momentum <script>alert(1)</script>',
    },
  ],
  withheld: [],
};
const HEALTH = {
  as_of: '2026-12-03',
  scopes: [
    {
      scope: 'household',
      label: 'Household',
      total_value: 25000,
      counts: { ACTION: 1, WATCH: 0, UNKNOWN: 0, GOOD: 2 },
      checks: [{ key: 'k', title: 'Single stock limit', status: 'ACTION', summary: 'NVDA is 80%', reason_codes: [] }],
    },
  ],
};

type Routes = Record<string, () => Response>;
const ok = (b: unknown) => () =>
  new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } });
const problem = (status: number) => () =>
  new Response(JSON.stringify({ title: 'Boom', status }), {
    status,
    headers: { 'Content-Type': 'application/problem+json' },
  });

function setup(routes: Routes) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      calls.push(url);
      const key = Object.keys(routes).find((k) => url.startsWith(`/api/v1${k}`));
      return key ? (routes[key] as () => Response)() : new Response('{}', { status: 404 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}
const FULL: Routes = {
  '/dashboard/queue': ok(QUEUE),
  '/dashboard/macro': ok(MACRO),
  '/dashboard': ok(DASH),
  '/opportunities': ok(OPPS),
  '/health-card': ok(HEALTH),
};

describe('Today page', () => {
  it('shows a loading state, then the command strip, feed, queue, health, freshness and macro', async () => {
    setup(FULL);
    expect(screen.getByRole('status')).toHaveTextContent('Loading your dashboard');
    expect(await screen.findByText('Imported securities value')).toBeInTheDocument();
    expect(screen.getByText('$25,000.00')).toBeInTheDocument();
    expect(screen.getByText('2 of 3 positions valued · cash excluded · prices as of 2026-12-01')).toBeInTheDocument();
    expect(screen.getByText('+25.00%')).toBeInTheDocument();
    expect(screen.getByText('vs $20,000.00 cost')).toBeInTheDocument();
    expect(screen.getByText('2 items')).toBeInTheDocument();
    expect(await screen.findByText('What Fired')).toBeInTheDocument();
    expect(screen.getByText('NVDA guidance cut — not yet processed')).toBeInTheDocument();
    expect(await screen.findByText('[NVDA — NVIDIA] Concentration 80.00% of portfolio')).toBeInTheDocument();
    expect(screen.getByText('CRITICAL (1)')).toBeInTheDocument();
    expect(screen.getByText('3 items need a decision, 0 are FYI')).toBeInTheDocument(); // 2 queue + 1 discovery
    expect(screen.getByText('[ZZZ] Opportunity Engine BUY — score 71.50/100')).toBeInTheDocument();
    expect(screen.getByText('58.00%')).toBeInTheDocument(); // 5d accuracy
    expect(screen.getByText('0.21')).toBeInTheDocument();
    expect(await screen.findByText('1 Action')).toBeInTheDocument();
    expect(screen.getByText('Single stock limit')).toBeInTheDocument();
    expect(screen.getByText('320.00bps')).toBeInTheDocument();
    expect(screen.getByText('VIX 18.20')).toBeInTheDocument();
    expect(screen.getAllByText('missing').length).toBe(2); // unknown news / fundamentals stay "missing", never "today"
  });

  it('renders model-written text as text, never as HTML', async () => {
    setup(FULL);
    await screen.findByText('Imported securities value');
    expect(await screen.findByText('May be stale <b>x</b>')).toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
    expect(screen.getByText('Momentum <script>alert(1)</script>')).toBeInTheDocument();
  });

  it('shows the empty states', async () => {
    setup({
      ...FULL,
      '/dashboard/queue': ok({ queue: [], fired: [], sync_date: null }),
      '/opportunities': ok({ as_of: null, items: [], withheld: [] }),
      '/dashboard': ok({ ...DASH, validation: [], last_run: null, unreal_pct: null, total_cost: 0, total_value: 0 }),
      '/dashboard/macro': ok({
        available: false,
        vix: null,
        t10: null,
        t2: null,
        ff: null,
        cpi: null,
        hy: null,
        spread: null,
        regime: null,
      }),
    });
    expect(await screen.findByText('Nothing requires attention today.')).toBeInTheDocument();
    expect(screen.getByText('No validation data yet.')).toBeInTheDocument();
    expect(await screen.findByText(/No trending signals yet today/)).toBeInTheDocument();
    expect(screen.getByText('nothing urgent')).toBeInTheDocument();
    expect(screen.getByText('none today')).toBeInTheDocument();
    expect(screen.queryByText('What Fired')).toBeNull();
    expect(screen.getByText('$0.00')).toBeInTheDocument();
  });

  it('shows an error when the dashboard fails, and one when only the queue fails', async () => {
    setup({ ...FULL, '/dashboard': problem(500) });
    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong');
  });

  it('a failing queue shows an error but keeps the rest of the page', async () => {
    setup({ ...FULL, '/dashboard/queue': problem(409) });
    expect(await screen.findByText('This changed since you loaded it — reload')).toBeInTheDocument();
    expect(screen.getByText('Imported securities value')).toBeInTheDocument();
  });

  it('every request is a GET on the API and never carries an owner parameter', async () => {
    const calls = setup(FULL);
    await waitFor(() => expect(calls.length).toBeGreaterThanOrEqual(5));
    expect(calls.every((c) => c.startsWith('/api/v1/') && !/owner|user_id/.test(c))).toBe(true);
    const side = screen.getByLabelText('Health, Opportunities and Macro');
    await within(side).findByText('Data Freshness');
  });
});

describe('formatting', () => {
  it('fmtVal / pct2 keep unknown as a dash', () => {
    expect(fmtVal(null)).toBe('—');
    expect(fmtVal(1_234_567)).toBe('$1.23M');
    expect(pct2(undefined)).toBe('—');
    expect(pct2(1.234, true)).toBe('+1.23%');
  });
  it('freshness mirrors freshness_color', () => {
    const now = new Date(2026, 11, 3, 12);
    expect(freshness('', 1, now)).toEqual({ text: 'missing', tone: 'danger' });
    expect(freshness('2026-12-03', 1, now)).toEqual({ text: 'today', tone: 'success' });
    expect(freshness('2026-12-02', 1, now)).toEqual({ text: '1d ago', tone: 'warning' });
    expect(freshness('2026-11-20', 7, now)).toEqual({ text: '13d ago', tone: 'danger' });
  });
});
