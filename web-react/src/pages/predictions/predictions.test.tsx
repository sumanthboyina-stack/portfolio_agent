import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { edgeIndicator, multiHorizonPattern, parseVerdict, retRange, scoreArrow } from './helpers';
import Predictions from './index';

vi.mock('@/components/PlotlyChart', () => ({
  PlotlyChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));

afterEach(() => vi.unstubAllGlobals());

const row = (o: Record<string, unknown>) => ({
  id: 1,
  ticker: 'KO',
  company_name: 'Coca-Cola',
  as_of_date: '2026-12-03',
  horizon_days: 5,
  recommendation: 'STRONG_BUY',
  prediction: 'BULLISH',
  confidence: 9,
  conviction_score: 9,
  composite_score: 7.2,
  predicted_return_low: -1.5,
  predicted_return_high: 4,
  fundamental_score: 7,
  valuation_score: 6,
  research_score: 8,
  macro_score: 5,
  news_score: 7,
  p_strong_down: 5,
  p_moderate_down: 10,
  p_flat: 20,
  p_moderate_up: 40,
  p_strong_up: 25,
  start_price: 100,
  pt_mean: 112,
  trigger_type: 'scheduled',
  risk_segment: 'large_cap',
  edge: { accuracy: 0.58, n: 64 },
  is_own_private: false,
  held: true,
  weight_pct: 7.19,
  restricted: false,
  restricted_reason: null,
  blackout: false,
  needs_pre_clearance: false,
  ...o,
});
const BOARD = {
  as_of_date: '2026-12-03',
  latest_as_of_date: '2026-12-03',
  opportunity_tickers: 1,
  strip: {
    has_predictions: true,
    last_run: '2026-12-03 19:09:40',
    system_version: 'v1.0',
    predictions_today: 4,
    coverage_today: 6,
    total_tickers: 8,
    matured: 56,
    brier_5d: 0.2,
  },
  rows: [
    row({ id: 1 }),
    row({ id: 2, horizon_days: 21, prediction: 'NEUTRAL' }),
    row({
      id: 3,
      ticker: 'NVDA',
      company_name: 'NVIDIA',
      recommendation: 'SELL',
      prediction: 'BEARISH',
      conviction_score: 9,
      held: false,
      restricted: true,
      restricted_reason: 'Employer rule',
      is_own_private: true,
      edge: { accuracy: 0.4, n: 30 },
    }),
    row({
      id: 4,
      ticker: 'AMD',
      company_name: '',
      recommendation: 'BUY',
      conviction_score: 5,
      edge: null,
      p_flat: null,
      p_strong_down: null,
      p_moderate_down: null,
      p_moderate_up: null,
      p_strong_up: null,
    }),
  ],
};
const DRILL = {
  ticker: 'KO',
  company_name: 'Coca-Cola',
  as_of_date: '2026-12-03',
  own_private_horizons: [21],
  valuation_label: 'FAIRLY_VALUED',
  panel: {
    chen_verdict: 'Strong margins (8/10) — earnings beat',
    malhotra_verdict: 'x (6/10) — DCF',
    key_debate: 'Valuation <i>versus</i> growth',
  },
  why_changed: {
    yesterday: { recommendation: 'HOLD', composite_score: 6, as_of_date: '2026-12-02' },
    today: { recommendation: 'STRONG_BUY', composite_score: 7.2, as_of_date: '2026-12-03' },
    breakdown: [{ source: 'News', contribution: 0.4, rationale: 'Good headlines' }],
    net_change: 0.4,
    weights_available: false,
  },
  history: [
    {
      as_of_date: '2026-12-02',
      horizon_days: 5,
      recommendation: 'HOLD',
      prediction: 'NEUTRAL',
      composite_score: 6,
      conviction_score: 6,
      evaluation_status: null,
      outcome: null,
    },
  ],
  rows: [
    {
      ...row({}),
      reasoning: 'Because <script>alert(1)</script>',
      model_name: 'seed-model',
      model_provider: 'seed',
      changed_from_previous: true,
      previous_prediction: 'HOLD',
      snapshot_fundamentals_score: 7,
      snapshot_news_score: 6,
    },
  ],
};

const ok = (b: unknown) => () =>
  new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } });
const problem = (s: number) => () =>
  new Response(JSON.stringify({ title: 'x', status: s }), {
    status: s,
    headers: { 'Content-Type': 'application/problem+json' },
  });

function setup(routes: Record<string, () => Response>, path = '/predictions') {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      calls.push(url);
      const key = Object.keys(routes)
        .sort((a, b) => b.length - a.length)
        .find((k) => url.startsWith(`/api/v1${k}`));
      return key ? (routes[key] as () => Response)() : new Response('{}', { status: 404 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Predictions />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

describe('Predictions page', () => {
  it('loads, then shows the strip, action items, grouped cards and personal badges', async () => {
    setup({ '/predictions-board': ok(BOARD) });
    expect(screen.getByRole('status')).toHaveTextContent('Loading predictions');
    expect(await screen.findByText('Predictions available for 2026-12-03')).toBeInTheDocument();
    expect(screen.getByText('6/8')).toBeInTheDocument();
    expect(screen.getByText('STRONG BUY (1)')).toBeInTheDocument(); // KO: two horizons = one ticker
    expect(screen.getByText('▲ STRONG BUY (2)')).toBeInTheDocument();
    expect(screen.getByText('4 rows · your holdings + watchlist')).toBeInTheDocument();
    expect(screen.getByText('Pattern: Near-term bullish, long-term uncertain')).toBeInTheDocument();
    expect(screen.getAllByText('held · 7.2% weight').length).toBeGreaterThan(0);
    expect(screen.getByText('restricted')).toHaveAttribute('title', 'Employer rule');
    expect(screen.getByText('your chat forecast')).toBeInTheDocument();
    expect(screen.getByText('⚠ no edge (5d segment 40.00%)')).toBeInTheDocument();
    expect(screen.getByText('ⓘ insufficient validation data')).toBeInTheDocument(); // AMD: unknown edge is not "good"
    expect(
      screen.getByText('1 trending-discovery ticker(s) analyzed for 2026-12-03', { exact: false }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /New opportunities, ranked/ })).toHaveAttribute('href', '/opportunities');
  });

  it('shows the empty states', async () => {
    setup({
      '/predictions-board': ok({
        ...BOARD,
        rows: [],
        opportunity_tickers: 0,
        strip: { ...BOARD.strip, has_predictions: false },
      }),
    });
    expect(await screen.findByText('No predictions for 2026-12-03')).toBeInTheDocument();
    expect(screen.getByText('No high-conviction STRONG BUY or STRONG SELL signals for this date.')).toBeInTheDocument();
    expect(screen.getByText('No predictions to display for the selected filters.')).toBeInTheDocument();
  });

  it('shows an error state', async () => {
    setup({ '/predictions-board': problem(500) });
    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong');
  });

  it('filters are sent to the API, never an owner', async () => {
    const calls = setup(
      { '/predictions-board': ok(BOARD) },
      '/predictions?h=21d&trigger=event&conv=5&low=1&date=2026-12-01',
    );
    await screen.findByText(/Predictions available/);
    const u = new URL(calls[0] as string, 'https://x');
    expect(Object.fromEntries(u.searchParams)).toEqual({
      as_of: '2026-12-01',
      horizon_days: '21',
      trigger: 'event',
      min_conviction: '5',
      hide_low_edge: 'true',
    });
  });

  it('a date range sends as_of and as_of_end, and can be switched back to one date', async () => {
    const calls = setup({ '/predictions-board': ok(BOARD) }, '/predictions?date=2026-12-01&to=2026-12-03');
    await screen.findByText(/Predictions available/);
    const u = new URL(calls[0] as string, 'https://x');
    expect(u.searchParams.get('as_of')).toBe('2026-12-01');
    expect(u.searchParams.get('as_of_end')).toBe('2026-12-03');
    expect(screen.getByLabelText('To')).toHaveValue('2026-12-03');
    await userEvent.setup().selectOptions(screen.getByLabelText('Date filter'), 'single');
    await waitFor(() => expect(screen.queryByLabelText('To')).toBeNull());
    await waitFor(() => expect(new URL(calls.at(-1) as string, 'https://x').searchParams.has('as_of_end')).toBe(false));
  });

  it('opens the drill-down and renders model text as text', async () => {
    setup({
      '/predictions-board/KO/prices': ok({
        available: false,
        dates: [],
        open: [],
        close: [],
        volume: [],
        sma20: [],
        sma50: [],
        sma200: [],
        rsi14: [],
      }),
      '/predictions-board/KO': ok(DRILL),
      '/predictions-board': ok(BOARD),
    });
    const user = userEvent.setup();
    await screen.findByText('STRONG BUY (1)');
    await user.click(screen.getAllByRole('button', { name: 'View details for KO' })[0] as HTMLElement);
    const drill = await screen.findByLabelText('Drill-down for KO');
    expect(await within(drill).findByText('Because <script>alert(1)</script>')).toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
    expect(within(drill).getByText('Valuation <i>versus</i> growth', { exact: false })).toBeInTheDocument();
    expect(within(drill).getByText('FAIRLY VALUED')).toBeInTheDocument();
    expect(within(drill).getByText(/You also have your own chat forecast on KO for 21d/)).toBeInTheDocument();
    expect(await within(drill).findByText('No price history available for KO.')).toBeInTheDocument();
    expect(within(drill).getByText('Net change: +0.40')).toBeInTheDocument();
    expect(within(drill).getByText(/Exact weight mix wasn't recorded/)).toBeInTheDocument();
    await user.click(within(drill).getByRole('button', { name: /Close/ }));
    await waitFor(() => expect(screen.queryByLabelText('Drill-down for KO')).toBeNull());
  });

  it('a missing drill-down says so and can be cleared', async () => {
    setup(
      { '/predictions-board/ZZ': problem(404), '/predictions-board': ok(BOARD) },
      '/predictions?ticker=ZZ&ddate=2026-12-03',
    );
    expect(await screen.findByText('No predictions found for ZZ on 2026-12-03.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Clear selection' })).toBeInTheDocument();
  });
});

describe('helpers', () => {
  it('formats like predictions_cards.py', () => {
    expect(retRange(-1.5, 4)).toBe('-1.50% to +4.00%');
    expect(retRange(null, 4)).toBe('—');
    expect(scoreArrow(8)).toBe('▲▲');
    expect(scoreArrow(4)).toBe('▼');
    expect(scoreArrow(null)).toBe('');
    expect(multiHorizonPattern([{ prediction: 'BULLISH' }, { prediction: 'NEUTRAL' }])).toBe(
      'Near-term bullish, long-term uncertain',
    );
    expect(edgeIndicator({ horizon_days: 5, edge: { accuracy: 0.6, n: 5 } }).text).toBe('⚠ insufficient data (n=5)');
    expect(edgeIndicator({ horizon_days: null, edge: null }).text).toBe('ⓘ no horizon data');
    expect(parseVerdict('Strong (8/10) — beat')).toEqual({ score: '8', text: 'Strong  beat'.replace('  ', ' ') });
  });
});
