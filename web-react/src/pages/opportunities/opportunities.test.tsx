import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/auth/AuthProvider';
import Page, { opportunityScoreColor } from './index';

afterEach(() => vi.unstubAllGlobals());

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const OPP = {
  rank: 1,
  ticker: 'NVDA',
  call: 'BUY',
  opportunity_score: 72,
  recommendation: 'BUY',
  composite_score: 7.1,
  already_held: false,
  weight_pct: null,
  compliance_status: 'CLEARED',
  actionable: true,
  note: null,
  why: 'Strong <b>fundamentals</b>',
};
const CTX_ITEM = {
  ticker: 'NVDA',
  correlation: 0.456,
  top_sector: 'Technology',
  top_sector_before_pct: 30.1,
  top_sector_after_pct: 31.2,
  beta_vs_spy: 1.234,
  times_identified: 3,
  first_identified_date: '2026-11-01',
  first_composite_score: 6.0,
  current_composite_score: 7.1,
  score_change: 1.1,
};
const SIG = {
  ticker: 'AMD',
  tier: 'extended',
  score: 4,
  signals: ['vol_spike:3.1x', 'gap:4%'],
  on_my_watchlist: false,
};

const DEFAULT_OPPS = (url: string) => {
  const d = new URL(url, 'http://x').searchParams.get('date');
  return {
    as_of: d ?? '2026-12-02',
    latest: '2026-12-02',
    available_dates: ['2026-12-02', '2026-12-01'],
    items: d === '2026-12-01' ? [{ ...OPP, ticker: 'AMD', why: 'older pick' }] : [OPP],
    withheld: [],
  };
};

function setup(
  o: { opps?: unknown; ctx?: unknown; screener?: unknown; oppStatus?: number; onWrite?: () => Response } = {},
) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: { url: string; init?: RequestInit | undefined }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith('/auth/me')) return json({ email_masked: 'a', role: 'member', display_name: 'A' });
      if ((init?.method ?? 'GET') !== 'GET') return o.onWrite?.() ?? json({ added: ['NVDA'], warning: null, total: 1 });
      if (url.startsWith('/api/v1/opportunities/context')) return json(o.ctx ?? { items: [CTX_ITEM], watchlist: [] });
      if (url.startsWith('/api/v1/opportunities'))
        return o.oppStatus ? json({ title: 'x', status: o.oppStatus }, o.oppStatus) : json(o.opps ?? DEFAULT_OPPS(url));
      if (url.startsWith('/api/v1/screener'))
        return json(
          o.screener ?? { signal_date: '2026-12-02', has_universe: true, items: [SIG], next_cursor: null, total: 1 },
        );
      return json({}, 404);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <AuthProvider>
          <Page />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

describe('Opportunity Engine', () => {
  it('shows loading, then ranked picks with fit, history and plain-text why', async () => {
    setup();
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0);
    expect(await screen.findByText('1 ranked')).toBeInTheDocument();
    expect(screen.getByText('#1')).toBeInTheDocument();
    expect(screen.getByText('score 72')).toBeInTheDocument();
    expect(screen.getByText('corr 0.46')).toBeInTheDocument();
    expect(screen.getByText('Technology 30.10%→31.20%')).toBeInTheDocument();
    expect(screen.getByText('β 1.23')).toBeInTheDocument();
    expect(screen.getByText('3x in 30d')).toBeInTheDocument();
    expect(screen.getByText('score +1.10')).toBeInTheDocument();
    // model text is shown as text, never parsed as HTML
    expect(screen.getByText('Strong <b>fundamentals</b>')).toBeInTheDocument();
  });

  it('shows the empty state when nothing is scored', async () => {
    setup({ opps: { as_of: null, items: [], withheld: [] } });
    expect(await screen.findByText(/No opportunities scored yet today/)).toBeInTheDocument();
  });

  it('shows an error state', async () => {
    setup({ oppStatus: 500 });
    expect((await screen.findAllByRole('alert')).length).toBeGreaterThan(0);
  });

  it('keeps unknown fit / score as an em dash, never 0', async () => {
    setup({
      opps: { as_of: null, items: [{ ...OPP, opportunity_score: null, call: null }], withheld: [] },
      ctx: { items: [], watchlist: [] },
    });
    expect(await screen.findByText('portfolio-fit unavailable')).toBeInTheDocument();
    expect(screen.getByText('score —')).toBeInTheDocument();
  });

  it('adds to the watchlist with the CSRF header', async () => {
    const calls = setup();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Add NVDA to watchlist' }));
    expect(await screen.findByText('Added NVDA to watchlist.')).toBeInTheDocument();
    const post = calls.find((c) => c.init?.method === 'POST')!;
    expect(post.url).toBe('/api/v1/watchlist');
    expect((post.init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    expect(JSON.parse(String(post.init?.body))).toEqual({ tickers: ['NVDA'] });
  });

  it('disables the button for a ticker already on the list and at the cap', async () => {
    const full = Array.from({ length: 70 }, (_, i) => `T${i}`);
    setup({ ctx: { items: [CTX_ITEM], watchlist: full } });
    expect(await screen.findByText(/Watchlist is at capacity \(70\)/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Full' })[0]).toBeDisabled();
  });

  it('shows a 412/409 as "changed since you loaded it"', async () => {
    setup({ onWrite: () => json({ title: 'Conflict', status: 409 }, 409) });
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Add NVDA to watchlist' }));
    expect(await screen.findByText('This changed since you loaded it — reload')).toBeInTheDocument();
  });

  it('lists screener signals with definitions, filtered by tier', async () => {
    setup({
      screener: {
        signal_date: '2026-12-02',
        has_universe: true,
        next_cursor: null,
        total: 2,
        items: [SIG, { ticker: 'XYZ', tier: 'broad', score: 2, signals: ['momentum:1.2'], on_my_watchlist: false }],
      },
    });
    const user = userEvent.setup();
    expect(await screen.findByText('AMD')).toBeInTheDocument();
    expect(screen.getByText('score 4.00')).toBeInTheDocument();
    expect(screen.getByText('vol_spike:3.1x')).toHaveAttribute('title', expect.stringContaining('Fires at ≥2.5x'));
    await user.selectOptions(screen.getByLabelText('Tier'), 'Broad');
    expect(screen.queryByText('AMD')).toBeNull();
    expect(screen.getByText('XYZ')).toBeInTheDocument();
    expect(screen.getByText('Showing 1 of 1 matching filters.')).toBeInTheDocument();
  });

  it('explains a missing universe', async () => {
    setup({ screener: { signal_date: null, has_universe: false, items: [], next_cursor: null, total: 0 } });
    expect(await screen.findByText(/No universe data cached yet/)).toBeInTheDocument();
  });

  it('colours the score like the Streamlit page', () => {
    expect(opportunityScoreColor(80)).toBe('#059669');
    expect(opportunityScoreColor(55)).toBe('#D97706');
    expect(opportunityScoreColor(20)).toBe('#DC2626');
    expect(opportunityScoreColor(null)).toBe('#6B7280');
  });
});

describe('date picker', () => {
  it('shows what each pick rests on: panel scores, valuation, analysts, technical read, and a limited-data badge', async () => {
    setup({
      opps: {
        as_of: '2026-12-02',
        latest: '2026-12-02',
        available_dates: ['2026-12-02'],
        withheld: [],
        dropped: [],
        items: [
          {
            ...OPP,
            ticker: 'FULL',
            rank: 1,
            panel: [
              { key: 'fundamentals', label: 'Fundamentals', stance: 'BULLISH', score: 8, text: 'Strong growth.' },
              { key: 'valuation', label: 'Valuation', stance: 'NEUTRAL', score: 5, text: 'Fair.' },
              { key: 'research', label: 'Analyst research', stance: 'BULLISH', score: 7, text: 'Buy consensus.' },
            ],
            valuation: {
              label: 'UNDERVALUED',
              margin_of_safety_pct: 26,
              intrinsic_value: 140,
              current_price: 100,
              as_of: '2026-12-01',
            },
            analyst: { consensus: 'buy', num_analysts: 31, price_target_avg: 130, upside_to_mean_pct: 30 },
            flags: [
              {
                source: 'technical',
                flag: true,
                score: 3,
                summary: 'Downtrend.',
                trend: 'DOWNTREND',
                momentum: 'BEARISH',
                as_of: '2026-12-02',
              },
            ],
            data_gaps: [],
            limited_data: false,
          },
          {
            ...OPP,
            ticker: 'THIN',
            rank: 2,
            panel: [],
            flags: [],
            data_gaps: ['research', 'valuation', 'news'],
            limited_data: true,
          },
        ],
      },
    });
    const full = await screen.findByTestId('backing-FULL');
    expect(within(full).getByText('Undervalued · +26% margin of safety')).toBeInTheDocument();
    expect(within(full).getByText(/31 covering · target \+30%/)).toBeInTheDocument();
    expect(within(full).getByText(/Downtrend\.|DOWNTREND/)).toBeInTheDocument();
    expect(within(full).getByText('Research').closest('span')).toHaveAttribute(
      'title',
      expect.stringContaining('Buy consensus.'),
    );
    expect(within(full).queryByText('limited data')).not.toBeInTheDocument();
    const thin = screen.getByTestId('backing-THIN');
    expect(within(thin).getByText('no DCF yet')).toBeInTheDocument();
    expect(within(thin).getByText('Analysts: none stored')).toBeInTheDocument();
    expect(within(thin).getByText('limited data')).toHaveAttribute('title', expect.stringContaining('a DCF valuation'));
  });

  it('shows the company name beside the ticker, on the picks and on the screener list', async () => {
    setup({
      opps: {
        as_of: '2026-12-02',
        latest: '2026-12-02',
        available_dates: ['2026-12-02'],
        withheld: [],
        dropped: [],
        items: [{ ...OPP, ticker: 'NVDA', company_name: 'NVIDIA CORP', rank: 1 }],
      },
      screener: {
        signal_date: '2026-12-02',
        has_universe: true,
        total: 1,
        next_cursor: null,
        items: [{ ...SIG, company_name: 'ADVANCED MICRO DEVICES INC' }],
      },
    });
    expect(await screen.findByText('NVIDIA CORP')).toBeInTheDocument();
    expect(await screen.findByText('ADVANCED MICRO DEVICES INC')).toBeInTheDocument();
  });

  it('starts on the latest batch, steps to the previous one and says it is not the latest', async () => {
    const calls = setup();
    expect(await screen.findByText(/Strong/)).toBeInTheDocument();
    const date = screen.getByLabelText('Batch date') as HTMLInputElement;
    expect(date.value).toBe('2026-12-02');
    expect(date.max).toBe('2026-12-02');
    expect(date.min).toBe('2026-12-01');
    expect(screen.getByRole('button', { name: 'Next batch →' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Latest' })).toBeDisabled();

    await userEvent.click(screen.getByRole('button', { name: '← Previous batch' }));
    expect(await screen.findByText('older pick')).toBeInTheDocument();
    expect(screen.getByText(/Top Opportunities — 2026-12-01/)).toBeInTheDocument();
    expect(screen.getByText(/not the latest \(2026-12-02\)/)).toBeInTheDocument();
    expect(screen.getByText(/as they are now/)).toBeInTheDocument();
    // all three sections asked for that day
    for (const path of ['/api/v1/opportunities?', '/api/v1/opportunities/context?', '/api/v1/screener?']) {
      expect(calls.some((c) => c.url.startsWith(path) && c.url.includes('date=2026-12-01'))).toBe(true);
    }

    await userEvent.click(screen.getByRole('button', { name: 'Latest' }));
    expect(await screen.findByText(/Strong/)).toBeInTheDocument();
    expect(screen.queryByText(/not the latest/)).not.toBeInTheDocument();
  });
  it('shows how each pick relates to the previous batch, and what dropped out', async () => {
    setup({
      opps: {
        as_of: '2026-12-02',
        latest: '2026-12-02',
        previous: '2026-12-01',
        available_dates: ['2026-12-02', '2026-12-01'],
        items: [
          { ...OPP, ticker: 'AAA', rank: 1, trend: 'new', streak: 1, prev_rank: null, rank_change: null },
          { ...OPP, ticker: 'BBB', rank: 2, trend: 'continuing', streak: 3, prev_rank: 4, rank_change: 2 },
          {
            ...OPP,
            ticker: 'CCC',
            rank: 3,
            trend: 'returning',
            streak: 1,
            last_seen: '2026-11-20',
            prev_rank: null,
            rank_change: null,
          },
        ],
        withheld: [],
        dropped: [{ ticker: 'ZZZ', prev_rank: 2, now: 'no_longer_qualifies', recommendation: 'SELL' }],
      },
    });
    expect(await screen.findByText('NEW')).toBeInTheDocument();
    expect(screen.getByText('3 batches in a row')).toBeInTheDocument();
    expect(screen.getByText('▲ 2')).toBeInTheDocument();
    expect(screen.getByText(/returning · last seen 2026-11-20/)).toBeInTheDocument();
    const dropped = screen.getByTestId('dropped');
    expect(dropped).toHaveTextContent('Dropped since 2026-12-01');
    expect(dropped).toHaveTextContent('ZZZ (was #2, no longer a BUY/WATCH — now SELL)');
  });
});
