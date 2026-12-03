import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Unsubscribe } from './Unsubscribe';

afterEach(() => vi.unstubAllGlobals());

function setup(path: string, valid: boolean, ok = true) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === 'POST'
      ? new Response(JSON.stringify({ ok }), { status: 200 })
      : new Response(JSON.stringify({ valid }), { status: 200 }),
  );
  vi.stubGlobal('fetch', fetchMock);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Unsubscribe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe('Unsubscribe page', () => {
  it('asks for one click, and only then opts out', async () => {
    const f = setup('/unsubscribe?token=abc.def', true);
    const btn = await screen.findByRole('button', { name: 'Yes, stop these emails' });
    expect(f.mock.calls.some((c) => c[1]?.method === 'POST')).toBe(false); // loading the page never opts out
    await vi.waitFor(() => expect(btn).toBeEnabled());
    await userEvent.click(btn);
    expect(await screen.findByText(/Done — you won't get APEX emails/)).toBeInTheDocument();
  });
  it('says the same thing for a missing token and an invalid one', async () => {
    setup('/unsubscribe', false);
    expect(await screen.findByRole('alert')).toHaveTextContent("This link isn't valid, or it has expired.");
  });
  it('invalid token: same message', async () => {
    setup('/unsubscribe?token=garbage', false);
    expect(await screen.findByRole('alert')).toHaveTextContent("This link isn't valid, or it has expired.");
  });
  it('a refused confirm shows the same message', async () => {
    setup('/unsubscribe?token=abc', true, false);
    await vi.waitFor(async () =>
      expect(await screen.findByRole('button', { name: 'Yes, stop these emails' })).toBeEnabled(),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Yes, stop these emails' }));
    expect(await screen.findByRole('alert')).toHaveTextContent("This link isn't valid");
  });
});
