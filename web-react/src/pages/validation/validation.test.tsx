import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { dist, outcomeLabel, rollingMean, spct } from './helpers';
import Validation from './index';

vi.mock('@/components/PlotlyChart', () => ({
  PlotlyChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));
afterEach(() => vi.unstubAllGlobals());

const cell = (key: string, display: string, verdict: string) => ({
  key,
  title: '',
  display,
  verdict,
  tooltip: `tip ${key}\nverdict meaning`,
  row_tooltip: `Q ${key}`,
});
const card = (h: number) => ({
  horizon_days: h,
  n_dates: 14,
  items: [
    cell('ranking', '+1.2 pts', 'Unproven'),
    cell('direction', '58%', 'Working'),
    cell('probabilities', '-3%', 'Not working'),
    cell('ranges', '50%', 'Info only'),
  ],
  by_recommendation: [
    { recommendation: 'BUY', mean_excess: 0.012, n: 10, n_dates: 5 },
    { recommendation: 'SELL', mean_excess: null, n: 0, n_dates: 0 },
  ],
  trend: [
    { date: '2026-11-01', value: 0.2 },
    { date: '2026-11-02', value: 0.1 },
  ],
});
const grp = (label: string, has: boolean) => ({
  label,
  description: `desc ${label}`,
  has_results: has,
  n_dates: has ? 14 : null,
  best_horizon: has ? 5 : null,
  tickers: has ? 3 : 0,
  level: has ? 'Early' : null,
  level_label: has ? 'still early' : null,
  error: null,
  note:
    !has && label === 'Watchlist'
      ? 'forecast weekly and on material news · results start about a week after the first forecast'
      : null,
  horizons: has ? [card(5)] : [],
});
const BOARD = {
  system_version: 'v1.0',
  lookback_days: 90,
  established_dates: 30,
  horizons: [5],
  chart_horizon: 5,
  all_prices: true,
  row_titles: [
    { key: 'ranking', title: 'Do BUY picks win?' },
    { key: 'direction', title: 'Is the direction right?' },
    { key: 'probabilities', title: 'Are the chances good?' },
    { key: 'ranges', title: 'Does it land in range?' },
  ],
  groups: [grp('Portfolio', true), grp('Watchlist', false), grp('Opportunities', true)],
};
const HIST = {
  items: [
    {
      key: 'a',
      date: '2026-11-02',
      group: 'Portfolio',
      ticker: 'NVDA',
      horizon_days: 5,
      predicted_direction: 'UP',
      start_price: 100,
      predicted_return_low: 1,
      predicted_return_high: 4,
      actual_return: -0.0063,
      distribution: { p_flat: 20, p_strong_up: 25, p_moderate_up: null },
      bucket: 'flat',
      outcome: 'wrong_small',
      conviction_score: 8,
      excess_return: -0.01,
      source: 'Champion',
    },
  ],
  next_cursor: null,
  total: 1,
};
const PLANS = {
  has_plans: true,
  best_horizon: 5,
  n_dates: 12,
  level: 'early',
  established_dates: 30,
  columns: [{ horizon_days: 5, label: '5-Day', tooltip: 'Plans with a 5-day time stop.' }],
  rows: [{ key: 'plan_edge', title: 'Does the model add edge?', items: [cell('plan_edge', '+2.0 pts', 'Unproven')] }],
  details: {
    edge_headline: '+2.0 pts',
    edge_reading: 'Indistinguishable from zero.',
    realized: '41.0%',
    simulator_said: '39.0%',
    edge_range: '-1.0 pts to +5.0 pts',
    edge_n: 40,
    reliability: [{ mean_pred: 0.2, realized: 0.25, n: 20, lo: 0.1, hi: 0.4 }],
    conviction: [{ band: '7-8', n: 25, target_pct: 41.2, range: '20% to 60%' }],
    blend: { status: 'insufficient', n: 40, min_n: 150, valid: false },
  },
};
const NOBANNER = { recommend: false, is_admin: false, detail: null, weeks_significant: 0, weeks_checked: 0 };

const ok = (b: unknown) => () =>
  new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } });
const problem = (s: number) => () =>
  new Response(JSON.stringify({ title: 'x', status: s }), {
    status: s,
    headers: { 'Content-Type': 'application/problem+json' },
  });

function setup(routes: Record<string, () => Response>) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: { url: string; method: string }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method ?? 'GET' });
      const key = Object.keys(routes)
        .sort((a, b) => b.length - a.length)
        .find((k) => url.startsWith(`/api/v1${k}`));
      return key ? (routes[key] as () => Response)() : new Response('{}', { status: 404 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <Validation />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}
const BASE = {
  '/validation-board': ok(BOARD),
  '/validation-board/cap-banner': ok(NOBANNER),
  '/validation-board/history': ok(HIST),
  '/validation-board/plans': ok(PLANS),
};

describe('Validation page', () => {
  it('loads, then shows group blocks, the checks grid with verdicts, and both charts', async () => {
    setup(BASE);
    expect(screen.getByRole('status')).toHaveTextContent('Scoring');
    expect(await screen.findByText('Do BUY picks win?')).toBeInTheDocument();
    expect(screen.getAllByText('14 forecast dates scored').length).toBe(2);
    expect(screen.getByText('no results yet')).toBeInTheDocument();
    expect(screen.getByText(/forecast weekly and on material news/)).toBeInTheDocument();
    expect(screen.getAllByText('5-Day calls · 3 tickers · still early').length).toBe(2);
    expect(screen.getByText(/5-Day · Portfolio/)).toBeInTheDocument();
    expect(screen.getAllByText('Working')[0]).toHaveStyle({ color: 'rgb(5, 150, 105)' });
    expect(screen.getAllByText('+1.2 pts')[0]?.closest('td')).toHaveAttribute('title', 'tip ranking\nverdict meaning');
    expect(screen.getByText('Average return vs SPY, by rating · 5-Day')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Average return versus SPY/ })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /Rolling relationship/ })).toBeInTheDocument();
    expect(screen.getByText(/System version/)).toHaveTextContent('v1.0');
  });

  it('has a look-back slider that re-scores for the chosen window when released, and can be reset', async () => {
    const calls = setup(BASE);
    const slider = (await screen.findByLabelText(/Look-back window/)) as HTMLInputElement;
    expect(slider.min).toBe('14');
    expect(slider.max).toBe('365');
    expect(slider.value).toBe('90');
    expect(calls.filter((c) => c.url.startsWith('/api/v1/validation-board?')).length).toBe(1);
    expect(calls[calls.findIndex((c) => c.url.startsWith('/api/v1/validation-board?'))]?.url).toContain(
      'lookback_days=90',
    );
    fireEvent.change(slider, { target: { value: '30' } });
    expect(screen.getByText('last 30 days')).toBeInTheDocument(); // the label follows the thumb ...
    expect(calls.some((c) => c.url.includes('lookback_days=30'))).toBe(false); // ... but nothing is re-scored yet
    fireEvent.pointerUp(slider);
    await waitFor(() => expect(calls.some((c) => c.url.includes('lookback_days=30'))).toBe(true));
    await userEvent.click(await screen.findByRole('button', { name: 'Reset to 90' }));
    await waitFor(() => expect((screen.getByLabelText(/Look-back window/) as HTMLInputElement).value).toBe('90'));
  });

  it('shows the empty state when nothing has been scored', async () => {
    setup({
      ...BASE,
      '/validation-board': ok({
        ...BOARD,
        horizons: [],
        chart_horizon: null,
        groups: BOARD.groups.map((g) => grp(g.label, false)),
      }),
    });
    expect(await screen.findByText(/No scored predictions yet/)).toBeInTheDocument();
  });

  it('shows an error state', async () => {
    setup({ ...BASE, '/validation-board': problem(500) });
    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong');
  });

  it('lazy-loads the prediction history with formatted rows and the wrong-only toggle', async () => {
    const calls = setup(BASE);
    const user = userEvent.setup();
    await screen.findByText('Do BUY picks win?');
    expect(calls.some((c) => c.url.includes('/history'))).toBe(false); // not fetched until opened
    await user.click(screen.getByText('Prediction history'));
    expect(await screen.findByText('$100.00')).toBeInTheDocument();
    expect(screen.getByText('+1.00% – +4.00%')).toBeInTheDocument();
    expect(screen.getByText('$101.00 – $104.00')).toBeInTheDocument();
    expect(screen.getByText('-0.63%')).toBeInTheDocument();
    expect(screen.getByText('$99.37')).toBeInTheDocument();
    expect(screen.getByText('→20% ▲▲25%')).toBeInTheDocument();
    expect(screen.getByText('Wrong Small')).toBeInTheDocument();
    expect(screen.getByText('1 of 1 evaluated predictions shown.')).toBeInTheDocument();
    await user.click(screen.getByLabelText('Wrong calls only'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('wrong_only=true'))).toBe(true));
  });

  it('Plans & Simulation shows the grid, details and blend note; an empty report says so', async () => {
    setup(BASE);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: 'Plans & Simulation' }));
    expect(
      await screen.findByText(
        '12 forecast dates scored so far (5-Day plans). Still early; firm conclusions need 30+ forecast dates.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Does the model add edge?', { exact: false })).toBeInTheDocument();
    expect(
      screen.getByText('Indistinguishable from zero. 95% range -1.0 pts to +5.0 pts · 40 plans.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Blended chance: not enough played-out plans yet (40 of 150).')).toBeInTheDocument();
    expect(screen.getByText('7-8')).toBeInTheDocument();
  });

  it('Plans empty state', async () => {
    setup({ ...BASE, '/validation-board/plans': ok({ has_plans: false, columns: [], rows: [] }) });
    await userEvent.setup().click(await screen.findByRole('tab', { name: 'Plans & Simulation' }));
    expect(await screen.findByText(/No plans have played out yet/)).toBeInTheDocument();
  });

  it('the cap banner appears only when recommended; only an admin gets the switch, which POSTs', async () => {
    const rec = { recommend: true, is_admin: true, detail: '5d: 10% vs 40%', weeks_significant: 2, weeks_checked: 4 };
    let switched = false;
    const calls = setup({
      ...BASE,
      '/validation-board/cap-banner': () => (switched ? ok(NOBANNER)() : ok(rec)()),
      '/validation-board/cap-mode': () => {
        switched = true;
        return ok(NOBANNER)();
      },
    });
    const user = userEvent.setup();
    expect(await screen.findByText(/Recommend sim_guardrail_mode = cap/)).toBeInTheDocument();
    expect(screen.getByText(/in 2 of the last 4 weekly reports \(5d: 10% vs 40%\)/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Switch to cap mode' }));
    expect(await screen.findByText(/sim_guardrail_mode is now cap/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === 'POST')?.url).toBe('/api/v1/validation-board/cap-mode');
  });

  it('a member sees the recommendation but no switch; a 409 on the switch says reload', async () => {
    setup({
      ...BASE,
      '/validation-board/cap-banner': ok({
        recommend: true,
        is_admin: false,
        detail: null,
        weeks_significant: 2,
        weeks_checked: 3,
      }),
    });
    expect(await screen.findByText(/Recommend sim_guardrail_mode = cap/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Switch to cap mode' })).toBeNull();
  });

  it('a 409 when switching says "This changed since you loaded it — reload"', async () => {
    setup({
      ...BASE,
      '/validation-board/cap-banner': ok({
        recommend: true,
        is_admin: true,
        detail: null,
        weeks_significant: 2,
        weeks_checked: 3,
      }),
      '/validation-board/cap-mode': problem(409),
    });
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Switch to cap mode' }));
    const b = await screen.findByText('This changed since you loaded it — reload');
    expect(
      within(b.closest('.banner') as HTMLElement).getByText('This changed since you loaded it — reload'),
    ).toBeInTheDocument();
  });
});

describe('helpers', () => {
  it('format like the Streamlit page', () => {
    expect(spct(-0.0063 * 100)).toBe('-0.63%');
    expect(spct(null)).toBe('—');
    expect(dist({ p_flat: 20.9, p_strong_up: null })).toBe('→20%');
    expect(dist({})).toBe('—');
    expect(outcomeLabel('strong_correct')).toBe('Strong Correct');
    expect(outcomeLabel(null)).toBe('—');
    expect(rollingMean([1, 3])).toEqual([1, 2]);
  });
});
