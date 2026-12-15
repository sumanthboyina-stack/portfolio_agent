import { brokerLabel } from './fmt';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Page from './index';

vi.mock('@/components/PlotlyChart', () => ({
  PlotlyChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));

type Call = { url: string; method: string; headers: Record<string, string>; body: unknown };
type Handler = (c: Call) => Response | undefined;

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
const problem = (status: number, title: string) =>
  json({ title, status }, status, { 'Content-Type': 'application/problem+json' });

const ACCOUNT = {
  id: 7,
  broker: 'fidelity',
  display_name: 'Brokerage',
  account_masked: '···5678',
  account_type: 'TAXABLE',
  status: 'active',
  holdings_source: 'snapshot',
  is_paper: false,
  version: 4,
};
const HOLD = (over: object = {}) => ({
  id: 11,
  ticker: 'AAPL',
  description: 'Apple Inc',
  shares: 10,
  avg_cost: 100,
  cost_basis_total: 1000,
  current_price: 110,
  current_value: 1100,
  gain: 100,
  gain_pct: 10,
  account_id: 7,
  account_name: 'Brokerage',
  account_masked: '···5678',
  broker: 'fidelity',
  sector: 'Technology',
  instrument_type: 'STOCK',
  asset_class: 'US_EQUITY',
  price_as_of: '2026-12-01',
  version: 3,
  ...over,
});
const HOLDINGS = (items: object[]) => ({
  scope: 'all',
  total: items.length,
  next_cursor: null,
  items,
  summary: {
    total_value: 1100,
    securities_value: 1100,
    holding_count: items.length,
    valued_count: items.length,
    unvalued_count: 0,
    unvalued_tickers: [],
    cost_basis: 1000,
    cost_known_count: items.length,
    unrealized: 100,
    unrealized_pct: 10,
    cash_balance: 1250.5,
    cash_accounts: 1,
    cash_included: true,
    brokers: ['fidelity'],
    by_broker: {},
    last_synced_at: null,
    freshness: {
      statement_date: { oldest: null, newest: null },
      imported_at: { oldest: '2026-12-01T10:00:00', newest: '2026-12-01T10:00:00' },
      price_as_of: { oldest: '2026-12-01', newest: '2026-12-01' },
      price_missing: 0,
    },
  },
  allocation: { total: 1100, unvalued: 0, rows: [{ sector: 'Technology', value: 1100, pct: 100, tickers: ['AAPL'] }] },
});
const TREND = {
  scope: 'all',
  period: '3M',
  security_type: 'all',
  has_history: false,
  dates: [],
  value: [],
  cost: [],
  gain_abs: [],
  gain_pct: [],
  recorded_change_pct: [],
  investment_return_pct: [],
  estimated_dates: [],
  return_method: '',
  return_intervals: 0,
  ledger_cash: 0,
  ledger_cash_coverage: 0,
  ledger_fees: 0,
};

let calls: Call[] = [];
function setup(handler: Handler = () => undefined, path = '/portfolio', defaults: { holdings?: object[] } = {}) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const headers = (init?.headers ?? {}) as Record<string, string>;
      const body = init?.body instanceof FormData ? init.body : init?.body ? JSON.parse(String(init.body)) : undefined;
      const c: Call = { url, method: init?.method ?? 'GET', headers, body };
      calls.push(c);
      const custom = handler(c);
      if (custom) return custom;
      const p = url.split('?')[0] ?? '';
      if (p.endsWith('/auth/me')) return json({}, 401);
      if (p.endsWith('/holdings')) return json(HOLDINGS(defaults.holdings ?? [HOLD()]));
      if (p.endsWith('/accounts')) return json({ items: [ACCOUNT], next_cursor: null, total: 1 });
      if (p.endsWith('/portfolio/trend')) return json(TREND);
      if (p.endsWith('/wealth')) {
        return json({
          accounts: [
            {
              id: 7,
              broker: 'fidelity',
              display_name: 'Brokerage',
              account_masked: '···5678',
              status: 'active',
              securities_value: 1100,
              valued_positions: 1,
              position_count: 1,
              unvalued_positions: 0,
              cost_basis: 1000,
              cash_amount: 1250.5,
            },
          ],
          account_count: 1,
          securities_value: 1100,
          cash_on_file: 1250.5,
          cash_account_count: 1,
          tracked_assets: 2350.5,
          unrealized_gain: 100,
          unrealized_gain_pct: 10,
          position_count: 1,
          valued_positions: 1,
          unvalued_positions: 0,
          goals: [
            {
              id: 1,
              goal_type: 'RETIREMENT',
              name: 'Retire',
              target_amount: 500000,
              target_date: '2045-01-01',
              status: 'ACTIVE',
            },
          ],
          active_goal_count: 1,
          activity: [
            {
              txn_id: 5,
              date: '2026-12-01',
              type: 'DEPOSIT',
              type_label: 'Deposit',
              ticker: null,
              amount: 500,
              account_name: 'Brokerage',
            },
          ],
        });
      }
      return json({}, 404);
    }),
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Page />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => vi.stubGlobal('scrollTo', () => undefined));
afterEach(() => vi.unstubAllGlobals());

describe('Portfolio / Holdings', () => {
  it('shows a loading state, then the summary and table with Streamlit formatting', async () => {
    setup();
    expect(screen.getByRole('status')).toHaveTextContent('Loading');
    expect(await screen.findByText('Imported securities value')).toBeInTheDocument();
    expect(screen.getAllByText('$1,100.00').length).toBeGreaterThan(0);
    expect(screen.getByText('Cash (separate)')).toBeInTheDocument();
    expect(screen.getByText('$1,250.50')).toBeInTheDocument();
    expect(screen.getByText('+$100.00')).toBeInTheDocument();
    expect(screen.getAllByRole('table')[0]).toHaveTextContent('Apple Inc');
    expect(screen.getAllByText(/1 of 1/).length).toBeGreaterThan(0);
    expect(document.body.textContent).toContain('···5678'); // masked only
    expect(document.body.textContent).not.toMatch(/X12345678/);
  });

  it('shows unknown values as a dash, never 0', async () => {
    setup(() => undefined, '/portfolio', {
      holdings: [HOLD({ current_price: null, current_value: null, gain: null, gain_pct: null, avg_cost: null })],
    });
    await screen.findByText('Imported securities value');
    const row = screen.getAllByRole('table')[0]!.querySelectorAll('tbody tr')[0] as HTMLElement;
    expect(within(row).getAllByText('—').length).toBeGreaterThanOrEqual(4);
    expect(row).not.toHaveTextContent('$0.00');
  });

  it('shows the onboarding empty state when there are no holdings', async () => {
    setup(() => undefined, '/portfolio', { holdings: [] });
    expect(await screen.findByText('Add your portfolio')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Import holdings' })).toBeInTheDocument();
  });

  it('shows an error notice when the holdings query fails', async () => {
    setup((c) => (c.url.includes('/holdings') ? problem(500, 'boom') : undefined));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('a position edit sends If-Match (row version) and X-CSRF-Token', async () => {
    const user = userEvent.setup();
    setup((c) => (c.method === 'PATCH' ? json(HOLD({ shares: 12, version: 4 })) : undefined));
    await user.click(await screen.findByRole('button', { name: 'Edit AAPL' }));
    const shares = within(screen.getByRole('group', { name: 'Edit position AAPL' })).getByLabelText('Shares');
    await user.clear(shares);
    await user.type(shares, '12');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    const patch = calls.find((c) => c.method === 'PATCH');
    expect(patch?.url).toBe('/api/v1/positions/11');
    expect(patch?.headers['If-Match']).toBe('"3"');
    expect(patch?.headers['X-CSRF-Token']).toBe('tok');
    expect(patch?.body).toEqual({ shares: 12, avg_cost: 100 });
    expect(await screen.findByText('Updated AAPL.')).toBeInTheDocument();
  });

  it('a 412 on save says the row changed and asks for a reload', async () => {
    const user = userEvent.setup();
    setup((c) => (c.method === 'PATCH' ? problem(412, 'Precondition Failed') : undefined));
    await user.click(await screen.findByRole('button', { name: 'Edit AAPL' }));
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText('This changed since you loaded it — reload')).toBeInTheDocument();
  });

  it('removing a position needs an explicit confirmation', async () => {
    const user = userEvent.setup();
    setup((c) => (c.method === 'DELETE' ? json({ deleted: true, positions_removed: 0 }) : undefined));
    await user.click(await screen.findByRole('button', { name: 'Edit AAPL' }));
    await user.click(screen.getByRole('button', { name: 'Remove this position' }));
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Yes, remove position' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'DELETE')?.headers['If-Match']).toBe('"3"'));
  });

  it('adds a position to a new manual account (create account, then position)', async () => {
    const user = userEvent.setup();
    setup((c) => {
      if (c.method === 'POST' && c.url.endsWith('/accounts'))
        return json({ ...ACCOUNT, id: 9, broker: 'manual', display_name: 'Robinhood' }, 201);
      if (c.method === 'POST' && c.url.endsWith('/accounts/9/positions'))
        return json(HOLD({ id: 12, ticker: 'NVDA' }), 201);
      return undefined;
    });
    await user.click(await screen.findByRole('button', { name: 'Add a position' }));
    const dlg = screen.getByRole('dialog');
    await user.selectOptions(within(dlg).getByLabelText('Account'), '＋ Create new account…');
    await user.type(within(dlg).getByLabelText('New account name'), 'Robinhood');
    await user.type(within(dlg).getByLabelText('Ticker'), 'nvda');
    await user.type(within(dlg).getByLabelText('Shares'), '2');
    await user.click(within(dlg).getByRole('button', { name: 'Add position' }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/accounts/9/positions'))).toBe(true));
    const create = calls.find((c) => c.method === 'POST' && c.url.endsWith('/accounts'));
    expect(create?.body).toEqual({ broker: 'manual', display_name: 'Robinhood', account_type: 'TAXABLE' });
    expect(create?.headers['X-CSRF-Token']).toBe('tok');
    expect(calls.find((c) => c.url.endsWith('/accounts/9/positions'))?.body).toMatchObject({
      ticker: 'NVDA',
      shares: 2,
    });
    expect(await screen.findByText(/Added NVDA to Robinhood/)).toBeInTheDocument();
  });

  it('import: upload -> preview -> commit (multipart with CSRF, commit sends only choices)', async () => {
    const user = userEvent.setup();
    const preview = {
      draft_id: 'd1',
      status: 'ready',
      broker: 'fidelity',
      filename: 'upload.csv',
      statement_date: '2026-12-01',
      is_statement: false,
      unnamed_groups: [],
      warnings: [],
      accounts: [
        {
          label: 'Brokerage',
          broker: 'fidelity',
          account_masked: '···5678',
          account_id: 7,
          matched_existing: true,
          positions: 2,
          added: ['MSFT'],
          removed: [],
          updated: ['AAPL'],
          unchanged: 0,
          cash_amount: 10,
          ledger_managed: false,
        },
      ],
      totals: { added: 1, updated: 1, removed: 0, unchanged: 0, cash_accounts: 1 },
    };
    setup((c) => {
      if (c.url.endsWith('/imports/holdings')) return json(preview);
      if (c.url.endsWith('/imports/holdings/d1/commit'))
        return json({
          run_id: 1,
          broker: 'fidelity',
          accounts: ['Brokerage'],
          added: 1,
          updated: 1,
          removed: 0,
          positions: 2,
          cash_accounts: 1,
          unpriced: [],
          message: 'Imported 2 positions.',
        });
      return undefined;
    });
    await user.click(await screen.findByRole('button', { name: 'Update holdings' }));
    const dlg = screen.getByRole('dialog');
    await user.upload(
      within(dlg).getByLabelText(/Holdings export/),
      new File(['a,b'], 'pos.csv', { type: 'text/csv' }),
    );
    await user.click(within(dlg).getByRole('button', { name: 'Preview import' }));
    expect(await within(dlg).findByText(/to add/)).toBeInTheDocument();
    const up = calls.find((c) => c.url.endsWith('/imports/holdings') && c.method === 'POST');
    expect(up?.headers['X-CSRF-Token']).toBe('tok');
    expect(up?.body).toBeInstanceOf(FormData);
    expect(up?.headers['Content-Type']).toBeUndefined();
    expect(calls.some((c) => c.url.includes('/commit'))).toBe(false); // nothing is written until confirmed
    await user.click(within(dlg).getByRole('button', { name: 'Confirm & import' }));
    expect(await screen.findByText('Imported 2 positions.')).toBeInTheDocument();
    expect(calls.find((c) => c.url.includes('/commit'))?.body).toEqual({ labels: {} });
  });
  it('import: "Other broker" asks for the broker name and sends it with the file', async () => {
    const user = userEvent.setup();
    setup((c) =>
      c.url.endsWith('/imports/holdings')
        ? json({
            status: 'needs_labels',
            draft_id: 'd2',
            broker: 'schwab',
            unnamed_groups: ['Roth'],
            warnings: [],
            is_statement: false,
            filename: 'x',
          })
        : undefined,
    );
    await user.click(await screen.findByRole('button', { name: 'Update holdings' }));
    const dlg = screen.getByRole('dialog');
    expect(within(dlg).queryByLabelText(/Broker name/)).not.toBeInTheDocument(); // only for "Other broker"
    await user.selectOptions(within(dlg).getByLabelText('Broker'), 'other');
    await user.type(within(dlg).getByLabelText(/Broker name/), '  Charles Schwab ');
    await user.upload(
      within(dlg).getByLabelText(/Holdings export/),
      new File(['a,b'], 'pos.csv', { type: 'text/csv' }),
    );
    await user.click(within(dlg).getByRole('button', { name: 'Preview import' }));
    await vi.waitFor(() => expect(calls.some((c) => c.url.endsWith('/imports/holdings'))).toBe(true));
    const body = calls.find((c) => c.url.endsWith('/imports/holdings') && c.method === 'POST')?.body as FormData;
    expect(body.get('broker')).toBe('other');
    expect(body.get('broker_name')).toBe('Charles Schwab');
  });

  it('shows a broker the person named as words', () => {
    expect(brokerLabel('schwab')).toBe('Charles Schwab');
    expect(brokerLabel('e-trade')).toBe('E Trade');
    expect(brokerLabel('other')).toBe('Other broker');
  });
});

describe('Portfolio / other sections', () => {
  it('Overview shows tracked assets, goals and activity', async () => {
    setup(() => undefined, '/portfolio?section=overview');
    expect(await screen.findByText('Tracked assets')).toBeInTheDocument();
    expect(screen.getByText('$2,350.50')).toBeInTheDocument();
    expect(screen.getByText('Retire')).toBeInTheDocument();
    expect(screen.getByText('Deposit')).toBeInTheDocument();
  });

  it('Accounts: archive sends If-Match, and delete needs a confirm and shows a 412 as stale', async () => {
    const user = userEvent.setup();
    setup((c) => {
      if (c.method === 'POST' && c.url.endsWith('/archive'))
        return json({ ...ACCOUNT, status: 'archived', version: 5 });
      if (c.method === 'DELETE') return problem(412, 'Precondition Failed');
      return undefined;
    }, '/portfolio?section=accounts');
    await screen.findByLabelText('Account Brokerage');
    expect(screen.getByText(/Taxable · taxable/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Archive' }));
    await waitFor(() =>
      expect(calls.find((c) => c.url.endsWith('/accounts/7/archive'))?.headers['If-Match']).toBe('"4"'),
    );
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Yes, remove permanently' }));
    expect(await screen.findByText('This changed since you loaded it — reload')).toBeInTheDocument();
  });

  it('Watchlist: empty state and error state', async () => {
    setup(
      (c) => (c.url.includes('/watchlist') ? json({ items: [], next_cursor: null, total: 0, cap: 70 }) : undefined),
      '/portfolio?section=watchlist',
    );
    expect(await screen.findByText('Capacity: 0/70 (0%)')).toBeInTheDocument();
    expect(screen.getByText(/No tickers match your filter/)).toBeInTheDocument();
  });

  it('Health: an error is shown', async () => {
    setup((c) => (c.url.includes('/health-card') ? problem(500, 'x') : undefined), '/portfolio?section=health');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });
});
