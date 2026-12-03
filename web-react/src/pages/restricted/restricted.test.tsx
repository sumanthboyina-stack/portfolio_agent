import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/auth/AuthProvider';
import Page from './index';

afterEach(() => vi.unstubAllGlobals());

interface Call {
  url: string;
  init?: RequestInit | undefined;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function setup(opts: {
  role?: 'admin' | 'member';
  list?: unknown[] | 'error';
  skip?: unknown[];
  onWrite?: (url: string, init?: RequestInit) => Response | undefined;
}) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      const method = init?.method ?? 'GET';
      if (url.endsWith('/auth/me'))
        return json({ email_masked: 'a***', role: opts.role ?? 'member', display_name: 'A' });
      if (method !== 'GET') return opts.onWrite?.(url, init) ?? json({ removed: 1 });
      if (url.endsWith('/admin/pipeline-skip')) return json(opts.skip ?? []);
      if (url.endsWith('/restricted')) {
        return opts.list === 'error' ? json({ title: 'Boom', status: 500 }, 500) : json(opts.list ?? []);
      }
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

const ROWS = [
  { ticker: 'NVDA', reason: 'insider', added_at: '2026-12-01' },
  { ticker: 'AMD', reason: null, added_at: null },
];

describe('Restricted List page', () => {
  it('shows a loading state, then the list with an unknown reason as an em dash', async () => {
    setup({ list: ROWS });
    expect(screen.getByRole('status')).toHaveTextContent('Loading');
    expect(await screen.findByText('NVDA')).toBeInTheDocument();
    expect(screen.getByText('2 blocked')).toBeInTheDocument();
    expect(screen.getByText('insider')).toBeInTheDocument();
    expect(screen.getByText('—')).toBeInTheDocument();
  });

  it('shows the empty state', async () => {
    setup({ list: [] });
    expect(await screen.findByText('No tickers currently restricted.')).toBeInTheDocument();
    expect(screen.getByText('0 blocked')).toBeInTheDocument();
  });

  it('shows an error state', async () => {
    setup({ list: 'error' });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('adds a ticker with the CSRF header and an uppercased body', async () => {
    const calls = setup({ list: [], onWrite: () => json({ ticker: 'XYZ', reason: 'r', added_at: null }, 201) });
    const user = userEvent.setup();
    await screen.findByText('No tickers currently restricted.');
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(screen.getByText('Enter a ticker.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Ticker'), 'xyz');
    await user.type(screen.getByLabelText('Reason'), 'r');
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(await screen.findByText('Added XYZ to your restricted list.')).toBeInTheDocument();
    const post = calls.find((c) => c.init?.method === 'POST')!;
    expect(post.url).toBe('/api/v1/restricted');
    expect((post.init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    expect(JSON.parse(String(post.init?.body))).toEqual({ ticker: 'XYZ', reason: 'r' });
  });

  it('asks for confirmation before removing, then deletes with the CSRF header', async () => {
    const calls = setup({ list: ROWS });
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Remove NVDA' }));
    expect(calls.some((c) => c.init?.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Yes, remove' }));
    await waitFor(() => expect(calls.some((c) => c.init?.method === 'DELETE')).toBe(true));
    const del = calls.find((c) => c.init?.method === 'DELETE')!;
    expect(del.url).toBe('/api/v1/restricted/NVDA');
    expect((del.init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    expect(await screen.findByText('Removed NVDA from your restricted list.')).toBeInTheDocument();
  });

  it('says "changed since you loaded it" on a 412', async () => {
    setup({ list: ROWS, onWrite: () => json({ title: 'Precondition Failed', status: 412 }, 412) });
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Remove NVDA' }));
    await user.click(screen.getByRole('button', { name: 'Yes, remove' }));
    expect(await screen.findByText('This changed since you loaded it — reload')).toBeInTheDocument();
  });

  it('hides Pipeline Skip from members and never asks for it', async () => {
    const calls = setup({ role: 'member', list: [] });
    await screen.findByText('No tickers currently restricted.');
    expect(screen.queryByText('Pipeline Skip')).toBeNull();
    expect(calls.some((c) => c.url.includes('pipeline-skip'))).toBe(false);
  });

  it('shows Pipeline Skip to admins and sets a row with PUT', async () => {
    const calls = setup({
      role: 'admin',
      list: [],
      skip: [{ ticker: 'IVV', phases: ['news', 'research'], reason: null }],
      onWrite: () => json({ ticker: 'SPY', phases: ['all'], reason: null }),
    });
    const user = userEvent.setup();
    expect(await screen.findByText('Pipeline Skip')).toBeInTheDocument();
    expect(await screen.findByText('news, research')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Skip ticker'), 'spy');
    await user.click(screen.getAllByRole('button', { name: 'Add' })[1]!);
    expect(screen.getByText('Select at least one phase.')).toBeInTheDocument();
    await user.click(screen.getByLabelText('all'));
    await user.click(screen.getAllByRole('button', { name: 'Add' })[1]!);
    expect(await screen.findByText('Added SPY to pipeline skip list.')).toBeInTheDocument();
    const put = calls.find((c) => c.init?.method === 'PUT')!;
    expect(put.url).toBe('/api/v1/admin/pipeline-skip/SPY');
    expect(JSON.parse(String(put.init?.body))).toEqual({ phases: ['all'], reason: null });
  });
});
