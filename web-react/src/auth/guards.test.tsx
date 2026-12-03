import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '@/App';
import { AuthProvider } from './AuthProvider';

// The guards are under test, not the pages: replace the page modules with a heading each (the pages have their own tests).
vi.mock('@/pages/dashboard', () => ({ default: () => <h1>Today</h1> }));
vi.mock('@/pages/database', () => ({ default: () => <h1>Database</h1> }));

function mockMe(role: 'admin' | 'member' | null) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (u: string) => {
      if (u.endsWith('/auth/me')) {
        return role
          ? new Response(JSON.stringify({ email_masked: 'a***@example.test', role, display_name: 'Alice' }), {
              status: 200,
            })
          : new Response(JSON.stringify({ title: 'Unauthorized', status: 401 }), { status: 401 });
      }
      return new Response('{}', { status: 200 });
    }),
  );
}

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
          <Routes>
            <Route path="/__never" element={null} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('route guards', () => {
  it('sends a signed-out visitor to /login', async () => {
    mockMe(null);
    renderAt('/portfolio');
    expect(await screen.findByRole('link', { name: 'Sign in' })).toHaveAttribute(
      'href',
      expect.stringContaining('/api/v1/auth/login?next=%2Fportfolio'),
    );
  });

  it('shows a member the app shell without admin links', async () => {
    mockMe('member');
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'Today' })).toBeInTheDocument();
    screen.getByRole('button', { name: 'Account menu' }).click();
    expect(await screen.findByRole('menuitem', { name: /Profile/ })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: /Restricted List/ })).toBeInTheDocument(); // a personal list: every member
    for (const hidden of ['Database', 'Schedule', 'Validation QA']) {
      expect(screen.queryByRole('menuitem', { name: new RegExp(hidden) })).toBeNull();
    }
  });

  it('shows an admin the admin links', async () => {
    mockMe('admin');
    renderAt('/');
    await screen.findByRole('heading', { name: 'Today' });
    screen.getByRole('button', { name: 'Account menu' }).click();
    for (const shown of ['Database', 'Restricted List', 'Schedule', 'Validation QA']) {
      expect(await screen.findByRole('menuitem', { name: new RegExp(shown) })).toBeInTheDocument();
    }
  });

  it('keeps a member out of an admin route (UI only; the API enforces)', async () => {
    mockMe('member');
    renderAt('/database');
    expect(await screen.findByRole('heading', { name: 'Today' })).toBeInTheDocument();
  });

  it('lets an admin open an admin route', async () => {
    mockMe('admin');
    renderAt('/database');
    expect(await screen.findByRole('heading', { name: 'Database' })).toBeInTheDocument();
  });
});
