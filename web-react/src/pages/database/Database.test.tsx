import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Database, { cellText, headerFor } from './index';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

function setup(o: { exists?: boolean; fail?: boolean; urls?: string[] } = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      o.urls?.push(url);
      if (url.includes('/database/dates')) return json({ exists: o.exists ?? true, count: 14, earliest: '2026-11-01' });
      if (url.includes('/database/counts'))
        return json({
          date_from: 'a',
          date_to: 'b',
          counts: { fundamentals: 2, news: 1, research: 0, predictions: 3, holdings: 7, validation_metrics: 0 },
        });
      if (url.includes('/queries/fundamentals')) {
        if (o.fail) return json({ title: 'x', status: 500 }, 500);
        return json({
          columns: ['ticker', 'fundamental_score', 'filing_type', 'summary'],
          rows: [
            ['MSFT', 8, '10-K', null],
            ['AAPL', 6, '10-Q', '<img src=x onerror=alert(1)>'],
          ],
          next_cursor: null,
          total: 2,
        });
      }
      if (url.includes('/queries/news')) return json({ columns: [], rows: [], next_cursor: null, total: 0 });
      if (url.includes('/queries/trigger_events'))
        return json({
          columns: ['id', 'ticker', 'severity', 'processed'],
          rows: [
            [1, 'MSFT', 3, 1],
            [2, 'AAPL', 2, 0],
          ],
          next_cursor: null,
          total: 2,
        });
      if (url.includes('/queries/trigger_breakdown_7d'))
        return json({ columns: ['trigger_type', 'cnt'], rows: [['news', 4]], next_cursor: null, total: 1 });
      return json({}, 404);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Database />
    </QueryClientProvider>,
  );
}
afterEach(() => vi.unstubAllGlobals());

describe('Database viewer', () => {
  it('renders a table with renamed headers, dashes for unknowns, counts in the tab labels', async () => {
    setup();
    const table = await screen.findByRole('table');
    expect(within(table).getByRole('columnheader', { name: 'Score' })).toBeInTheDocument();
    expect(within(table).getByRole('columnheader', { name: 'Filing' })).toBeInTheDocument();
    expect(within(table).getByText('MSFT')).toBeInTheDocument();
    expect(within(table).getAllByText('—').length).toBeGreaterThan(0);
    expect(await screen.findByRole('tab', { name: 'Fundamentals (2)' })).toBeInTheDocument();
    expect(screen.getByText('14 dates with data')).toBeInTheDocument();
    expect(screen.getByText('2 fundamentals · 1 news · 0 research · 3 predictions')).toBeInTheDocument();
  });

  it('shows untrusted cell text as text, and filters rows', async () => {
    setup();
    const table = await screen.findByRole('table');
    expect(table.querySelector('img')).toBeNull();
    expect(within(table).getByText('<img src=x onerror=alert(1)>')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Filter rows'), 'msft');
    expect(within(table).queryByText('AAPL')).toBeNull();
  });

  it('shows the empty message for a tab with no rows', async () => {
    setup();
    await userEvent.click(await screen.findByRole('tab', { name: 'News (1)' }));
    expect(await screen.findByText(/^No news between \d{4}-\d{2}-\d{2} and \d{4}-\d{2}-\d{2}\.$/)).toBeInTheDocument();
  });

  it('shows an error state when a query fails', async () => {
    setup({ fail: true });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('shows the not-found notice when the database file is missing', async () => {
    setup({ exists: false });
    expect(await screen.findByText(/Database not found/)).toBeInTheDocument();
  });

  it('events tab derives its tiles; holdings shows a count only and never requests raw holdings', async () => {
    const urls: string[] = [];
    setup({ urls });
    await userEvent.click(await screen.findByRole('tab', { name: 'Events' }));
    expect(await screen.findByText('Total Events')).toBeInTheDocument();
    expect(screen.getByText('50.0%')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Holdings (7)' }));
    expect(await screen.findByText(/shows only their count/)).toBeInTheDocument();
    await waitFor(() => expect(urls.some((u) => u.includes('/queries/holdings'))).toBe(false));
  });

  it('formats cells and headers', () => {
    expect(cellText(null)).toBe('—');
    expect(cellText(0)).toBe('0');
    expect(cellText(true)).toBe('Yes');
    expect(headerFor('brier_score')).toBe('Brier');
    expect(headerFor('some_new_col')).toBe('Some New Col');
  });
});
