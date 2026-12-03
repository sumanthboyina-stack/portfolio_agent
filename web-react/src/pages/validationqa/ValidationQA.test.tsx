import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ValidationQA, { fmtAcc, fmtSkill, sampleBanner } from './index';
import { brierFig, rollingMean, scatterFig, returnsFig } from './charts';

vi.mock('@/components/PlotlyChart', () => ({
  PlotlyChart: ({ label, data }: { label: string; data: unknown[] }) => (
    <div role="img" aria-label={label} data-traces={data.length} />
  ),
}));

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const pt = (date: string, h: number, over: Record<string, unknown> = {}) => ({
  date,
  horizon_days: h,
  brier_score: 0.2,
  log_loss: 0.6,
  outcome: 'strong_correct',
  actual_return: 0.03,
  predicted_return_low: 0.01,
  predicted_return_high: 0.05,
  conviction_score: 7,
  ...over,
});
const POINTS = [
  pt('2026-11-01', 5),
  pt('2026-11-02', 5),
  pt('2026-11-03', 5, { outcome: 'wrong_minor' }),
  pt('2026-11-01', 21),
];

function setup(o: { calN?: number; empty?: boolean; fail?: string; urls?: string[] } = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      o.urls?.push(url);
      if (o.fail && url.includes(o.fail)) return json({ title: 'x', status: 500 }, 500);
      if (url.includes('/validation-qa/meta'))
        return json({ system_version: 'v2.3', model_tiers: ['All models', 'Higher reasoning'] });
      if (url.includes('/validation-qa/trends'))
        return json(
          o.empty
            ? { points: [], rolling: [], volume: [] }
            : { points: POINTS, rolling: [], volume: [{ date: '2026-11-01', horizon_days: 5, n: 3 }] },
        );
      if (url.includes('/validation-qa/calibration'))
        return json({
          n: o.calN ?? 120,
          brier: 0.19,
          log_loss: null,
          reliability: [{ bin_label: '0.5-0.6', mean_stated: 0.55, actual_hit_rate: 0.5, n: 40 }],
          buckets: [{ label: '50-60%', n: 40, correct: 20, hit_rate: '50.0%' }],
          conviction: [{ label: '5-6', mid: 5.5, accuracy: 0.6, n: 10 }],
          brier_values: [0.2, 0.3],
          log_loss_values: [],
        });
      if (url.includes('/validation-qa/postmortems'))
        return json({
          active_patterns: [],
          reports: [
            {
              report_date: '2026-11-29',
              period: 'weekly',
              summary: 'Hello <img src=x onerror=alert(1)> **bold**',
              patterns: ['<b>raw</b>'],
              suggestions: [],
              segment_flags: [],
              candidate_guardrails: [],
              wrong_count: 4,
            },
          ],
        });
      if (url.includes('/validation-qa/versions'))
        return json([{ version: 'v2.3', horizon_days: 5, n: 10, dir_acc: 0.5, mean_excess: null }]);
      if (url.includes('/validation-qa/roles')) return json({ by_role: [], head_to_head: [] });
      if (url.includes('/validation-qa/instrument-types')) return json({ by_type: [], baselines: [] });
      if (url.includes('/validation-qa/outcomes'))
        return json({ segment: 'All', lookback_days: 90, evaluated: 0, outcomes: [], returns_by_recommendation: [] });
      return json({}, 404);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ValidationQA />
    </QueryClientProvider>,
  );
}
afterEach(() => vi.unstubAllGlobals());

describe('Validation QA page', () => {
  it('shows the version caption, the trend charts and the deferred-tabs note', async () => {
    setup();
    expect(await screen.findByText(/System version: v2\.3/)).toBeInTheDocument();
    expect(await screen.findByRole('img', { name: 'Brier score rolling average by horizon' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Prediction volume by horizon' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Predicted return midpoint against actual return' })).toBeInTheDocument();
    expect(screen.getByText('Showing 4 of 4 evaluated predictions')).toBeInTheDocument();
    expect(screen.getByText(/Not yet on this page/)).toBeInTheDocument();
  });

  it('sends the filters as query params and refetches when they change', async () => {
    const urls: string[] = [];
    setup({ urls });
    await screen.findByRole('img', { name: 'Brier score rolling average by horizon' });
    expect(
      urls.some(
        (u) =>
          u.includes('/validation-qa/trends') &&
          u.includes('lookback_days=90') &&
          u.includes('roles=champion') &&
          u.includes('segment=All'),
      ),
    ).toBe(true);
    await userEvent.selectOptions(screen.getByLabelText('Lookback period'), '365');
    await userEvent.selectOptions(screen.getByLabelText('Prediction roles'), 'legacy');
    await waitFor(() =>
      expect(
        urls.some((u) => u.includes('/trends') && u.includes('lookback_days=365') && u.includes('roles=legacy')),
      ).toBe(true),
    );
  });

  it('shows the empty state for trends', async () => {
    setup({ empty: true });
    expect(await screen.findByText(/No evaluated predictions with Brier\/log-loss values yet/)).toBeInTheDocument();
  });

  it('shows an error when a tab query fails', async () => {
    setup({ fail: '/validation-qa/trends' });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('calibration tab: n banner, band legend, bucket table, charts, histogram only with values', async () => {
    setup();
    await userEvent.click(await screen.findByRole('tab', { name: 'Confidence Calibration' }));
    expect(
      await screen.findByText('120 predictions — overall Brier/log-loss meaningful; calibration bins sparse.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Barely beats coin flip')).toBeInTheDocument();
    const table = screen.getByRole('table');
    expect(within(table).getByText('50.0%')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Reliability diagram' })).toBeInTheDocument();
    expect(
      screen.getByText('Insufficient data — needs predictions across at least 2 conviction buckets.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Brier score distribution' })).toBeInTheDocument();
    expect(screen.queryByRole('img', { name: 'Log-loss distribution' })).toBeNull();
    expect(screen.getByText('Log-loss').nextElementSibling?.textContent).toBe('—');
  });

  it('post-mortem text from the model is neutralised', async () => {
    setup();
    await userEvent.click(await screen.findByRole('tab', { name: 'Post-mortems' }));
    expect(await screen.findByText('Weekly — 2026-11-29')).toBeInTheDocument();
    expect(document.querySelector('img[onerror]')).toBeNull();
    expect(document.querySelector('[onerror]')).toBeNull();
    expect(screen.getByText('<b>raw</b>')).toBeInTheDocument(); // list items render as text, not markup
    expect(screen.getByText('Analyzed 4 wrong predictions.')).toBeInTheDocument();
    expect(screen.getByText(/No recurring failure pattern has cleared the bar yet/)).toBeInTheDocument();
  });

  it('versions table shows dashes for unknown values and the single-version note', async () => {
    setup();
    await userEvent.click(await screen.findByRole('tab', { name: 'Versions' }));
    expect(await screen.findByText(/Only one system version in history/)).toBeInTheDocument();
    const row = screen.getByRole('row', { name: /v2\.3/ });
    expect(within(row).getByText('50.0%')).toBeInTheDocument();
    expect(within(row).getByText('—')).toBeInTheDocument();
  });

  it('roles, instrument types and outcomes show their empty states', async () => {
    setup();
    await userEvent.click(await screen.findByRole('tab', { name: 'Roles' }));
    expect(await screen.findByText('No evaluated predictions in this scope yet.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Instrument types' }));
    expect(await screen.findByText('No evaluated predictions yet.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Outcomes' }));
    expect((await screen.findAllByText('No evaluated predictions yet.')).length).toBeGreaterThan(0);
  });
});

describe('Validation QA helpers', () => {
  it('formats unknowns as a dash, never zero', () => {
    expect(fmtAcc(null)).toBe('—');
    expect(fmtAcc(0)).toBe('0.0%');
    expect(fmtSkill(undefined)).toBe('—');
    expect(fmtSkill(0.05)).toBe('+5.0%');
    expect(fmtSkill(-0.02)).toBe('-2.0%');
  });
  it('banner thresholds are 30 / 100 / 300', () => {
    expect(sampleBanner(29).text).toMatch(/completely unreliable/);
    expect(sampleBanner(30).text).toMatch(/rough direction/);
    expect(sampleBanner(100).kind).toBe('info');
    expect(sampleBanner(300).kind).toBe('success');
  });
  it('rolling mean needs 2 points, like pandas min_periods=2', () => {
    expect(rollingMean([1, 3, 5, 7], 2)).toEqual([null, 2, 4, 6]);
  });
  it('charts: one rolling line per horizon with 3+ points; scatter skips rows lacking a value; unknown return draws no bar', () => {
    const f = brierFig({
      points: POINTS as never,
      rolling: [],
      horizons: [5, 21],
      window: 10,
      showPoints: false,
      showAggregate: false,
    });
    expect(f.data).toHaveLength(1);
    expect(scatterFig([pt('2026-11-01', 5, { actual_return: null }) as never])).toBeNull();
    const r = returnsFig([{ recommendation: 'BUY', avg_return: null, n: 0, streak_n: 0 }]);
    expect((r.data[0] as { y: unknown[] }).y).toEqual([null]);
  });
});
