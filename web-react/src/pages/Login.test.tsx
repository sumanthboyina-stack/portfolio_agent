import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/auth/AuthProvider';
import { Login, safeNext } from './Login';
import { accessRequestSchema } from './RegisterDialog';

afterEach(() => vi.unstubAllGlobals());

function setup(path = '/login', register?: (body: unknown) => Response) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith('/auth/me')) return new Response('{}', { status: 401 });
      return register
        ? register(init?.body ? JSON.parse(String(init.body)) : undefined)
        : new Response('{"status":"accepted"}', { status: 202 });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <Login />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

describe('safeNext', () => {
  it.each(['//evil.example', 'https://evil.example', '/\\evil', 'evil', '', null])('rejects %s', (v) =>
    expect(safeNext(v)).toBe('/'),
  );
  it('keeps a relative path', () => expect(safeNext('/portfolio?tab=holdings')).toBe('/portfolio?tab=holdings'));
});

describe('Login page', () => {
  it('shows the hero, previews, features and footer', () => {
    setup();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Portfolio intelligence that reasons');
    expect(screen.getByText('Multi-signal scoring')).toBeInTheDocument();
    expect(screen.getByText("Today's Priorities")).toBeInTheDocument();
    expect(screen.getByText(/internal use only/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/api/v1/auth/login?next=%2F');
  });

  it('shows one fixed message for a refused sign-in', () => {
    setup('/login?error=not_invited');
    expect(screen.getByRole('alert')).toHaveTextContent("Your account isn't invited. Ask the admin.");
  });

  it('ignores an unknown error code', () => {
    setup('/login?error=<script>');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('validates the Register form, then posts to /public/access-requests', async () => {
    const calls = setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'First time user? Register' }));
    await user.click(screen.getByRole('button', { name: 'Request access' }));
    expect(await screen.findByText('Name is required.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Name'), 'Pat');
    await user.type(screen.getByLabelText('Email'), 'not-an-email');
    await user.click(screen.getByRole('button', { name: 'Request access' }));
    expect(await screen.findByText('Enter a valid email address.')).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Email'));
    await user.type(screen.getByLabelText('Email'), 'pat@example.test');
    await user.click(screen.getByRole('button', { name: 'Request access' }));
    expect(await screen.findByText(/Request sent/)).toBeInTheDocument();
    const post = calls.find((c) => c.url.endsWith('/public/access-requests'))!;
    expect((post.init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    expect(JSON.parse(String(post.init?.body))).toEqual({ name: 'Pat', email: 'pat@example.test', message: '' });
  });

  it('says "too many requests" on a 429 and nothing more specific', async () => {
    setup('/login', () => new Response('{"title":"Too Many Requests","status":429}', { status: 429 }));
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'First time user? Register' }));
    await user.type(screen.getByLabelText('Name'), 'Pat');
    await user.type(screen.getByLabelText('Email'), 'pat@example.test');
    await user.click(screen.getByRole('button', { name: 'Request access' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Too many requests. Try again later.'));
  });
});

describe('accessRequestSchema', () => {
  it('mirrors the server caps', () => {
    expect(accessRequestSchema.safeParse({ name: 'x'.repeat(101), email: 'a@b.co' }).success).toBe(false);
    expect(accessRequestSchema.safeParse({ name: 'x', email: 'a@b.co', message: 'm'.repeat(1001) }).success).toBe(
      false,
    );
    expect(accessRequestSchema.safeParse({ name: 'x', email: 'a@b.co' }).success).toBe(true);
  });
});

describe('data-handling disclosure', () => {
  it('is shown on the sign-in page, before any account exists, and names the third-party AI providers', async () => {
    setup();
    const box = await screen.findByTestId('data-handling');
    expect(box.textContent).toMatch(/third-party AI model providers/);
    expect(box.textContent).toMatch(/administrator/);
    expect(box.textContent).toMatch(/full account numbers/);
  });
});
