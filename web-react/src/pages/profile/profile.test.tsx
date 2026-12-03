import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/auth/AuthProvider';
import Page from './index';

afterEach(() => vi.unstubAllGlobals());

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const band = (asset_class: string, target: number, min: number, max: number) => ({ asset_class, target, min, max });
const PROFILE = {
  display_name: 'Alice',
  base_currency: 'USD',
  timezone: 'America/Chicago',
  max_sector_pct: 25,
  max_issuer_pct: 15,
  max_per_candidate_pct_of_cash: 0.4,
  max_post_trade_position_pct: 0.15,
  limits_source: 'custom',
  sector_exclusions: ['Energy'],
  employer: null,
  pre_clearance_required: true,
  blackout_start: '2026-12-01',
  blackout_end: null,
  preferred_horizons: ['5d', '21d'],
  investor: {
    profile: 'MODERATE',
    source: 'DEFAULT',
    is_default: true,
    cap_profile: null,
    above_cap: false,
    above_cap_acknowledged: false,
    emergency_reserve_amount: 3000,
    emergency_reserve_source: 'DEFAULT',
  },
};
const OPTIONS = {
  profiles: ['CONSERVATIVE', 'MODERATE', 'AGGRESSIVE'].map((k, i) => ({
    key: k,
    display_name: k[0] + k.slice(1).toLowerCase(),
    description: `${k} description`,
    max_sector_pct: 20 + i,
    max_issuer_pct: 10,
    max_position_pct: 8,
    max_candidate_pct_of_cash: 30,
    allocation: [band('US_EQUITY', 60, 50, 70)],
  })),
  quiz: [
    {
      id: 'q1',
      text: 'How long?',
      options: [
        { key: 'a', label: 'Short' },
        { key: 'b', label: 'Long' },
      ],
    },
  ],
  default_emergency_reserve_amount: 3000,
  effective_allocation: [band('US_EQUITY', 60, 50, 70), band('CASH', 40, 30, 50)],
  allocation_source: 'PROFILE',
  effective_max_sector_pct: 25,
  effective_max_issuer_pct: 15,
  effective_max_position_pct: 15,
  effective_max_candidate_pct_of_cash: 40,
  profile_version: 3,
  updated_at: '2026-12-02T15:30:00+00:00',
  disclaimer_accepted_at: null,
};
const grid = [
  {
    category: 'MATERIAL',
    label: 'Material events',
    cells: [
      { channel: 'EMAIL', label: 'Email', enabled: false, editable: true, note: '' },
      { channel: 'PUSH', label: 'Push', enabled: false, editable: true, note: '' },
      { channel: 'SMS', label: 'SMS', enabled: false, editable: false, note: 'Coming later' },
    ],
  },
];
const NOTIF = {
  contacts: [
    {
      id: 1,
      kind: 'LOGIN',
      channel: 'EMAIL',
      title: 'Sign-in email',
      masked: 'a***@example.test',
      badge: 'Verified',
      verified: true,
      opted_out: false,
      can_remove: false,
      can_verify_by_code: false,
      can_confirm_push: false,
    },
  ],
  grid,
  preferences: {
    min_severity_threshold: 3,
    min_conviction_threshold: null,
    quiet_hours_start: null,
    quiet_hours_end: null,
    content_level: 'BRIEF',
    quiet_hours_mode: 'DEFER',
    digest_time: '07:30',
  },
  can_test: { EMAIL: true, PUSH: false },
  recent: [],
};
const GOAL = {
  id: 9,
  goal_type: 'HOUSE',
  name: 'Down payment',
  target_amount: 50000,
  target_date: null,
  status: 'ACTIVE',
  version: 4,
};

interface Opts {
  role?: 'admin' | 'member';
  profileStatus?: number;
  goals?: unknown[];
  recent?: unknown[];
  write?: (method: string, url: string) => Response | undefined;
}
function setup(o: Opts = {}) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const calls: { url: string; method: string; init?: RequestInit | undefined }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      calls.push({ url, method, init });
      if (url.endsWith('/auth/me')) return json({ email_masked: 'a', role: o.role ?? 'member', display_name: 'A' });
      if (method !== 'GET') return o.write?.(method, url) ?? json({ ok: true, status: 'saved' });
      if (url.startsWith('/api/v1/profile'))
        return o.profileStatus ? json({ title: 'x', status: o.profileStatus }, o.profileStatus) : json(PROFILE);
      if (url.startsWith('/api/v1/investor/options')) return json(OPTIONS);
      if (url.startsWith('/api/v1/notifications')) return json({ ...NOTIF, recent: o.recent ?? [] });
      if (url.startsWith('/api/v1/goals')) return json(o.goals ?? []);
      if (url.startsWith('/api/v1/admin/users'))
        return json([
          {
            id: 1,
            email: 'admin@example.test',
            owner: 'dev-admin',
            role: 'admin',
            enabled: true,
            bound: true,
            last_login_at: null,
            created_at: null,
          },
          {
            id: 2,
            email: 'bob@example.test',
            owner: 'u_1',
            role: 'member',
            enabled: true,
            bound: false,
            last_login_at: null,
            created_at: null,
          },
        ]);
      if (url.startsWith('/api/v1/admin/access-requests'))
        return json([
          { id: 5, name: 'Pat', email: 'pat@example.test', message: 'please', status: 'pending', created_at: null },
        ]);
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
const hdr = (c: { init?: RequestInit | undefined }) => c.init?.headers as Record<string, string>;

describe('Profile page', () => {
  it('shows loading, then the status strip, investor profile and form', async () => {
    setup();
    expect(screen.getByRole('status')).toHaveTextContent('Loading');
    expect(await screen.findByText('Required')).toBeInTheDocument();
    expect(screen.getByText('2026-12-01 → open')).toBeInTheDocument();
    expect(screen.getByText('Dec 02, 2026 09:30 CST')).toBeInTheDocument();
    expect(await screen.findByText('(default)')).toBeInTheDocument();
    expect(screen.getAllByText('MODERATE description').length).toBeGreaterThan(0);
    expect(screen.getByLabelText('Display name')).toHaveValue('Alice');
    expect(screen.getByText(/Emergency cash reserve — \$3,000 \(default\)/)).toBeInTheDocument();
  });

  it('shows empty states for goals and recent notifications', async () => {
    setup();
    expect(await screen.findByText('No goals yet.')).toBeInTheDocument();
    expect(await screen.findByText(/Nothing yet. Alerts you are sent/)).toBeInTheDocument();
  });

  it('shows an error state', async () => {
    setup({ profileStatus: 500 });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('saves the profile with CSRF and If-Match, omitting nothing it did not lock', async () => {
    const calls = setup();
    const user = userEvent.setup();
    await screen.findByLabelText('Display name');
    await user.clear(screen.getByLabelText('Display name'));
    await user.type(screen.getByLabelText('Display name'), 'Alice B');
    await user.click(screen.getByRole('button', { name: 'Save profile' }));
    expect(await screen.findByText('Profile saved.')).toBeInTheDocument();
    const patch = calls.find((c) => c.method === 'PATCH' && c.url === '/api/v1/profile')!;
    expect(hdr(patch)['X-CSRF-Token']).toBe('tok');
    expect(hdr(patch)['If-Match']).toBe('"3"');
    const body = JSON.parse(String(patch.init?.body));
    expect(body.display_name).toBe('Alice B');
    expect(body.blackout_end).toBeNull();
    expect(body.max_sector_pct).toBe(25);
    expect(body.preferred_horizons).toEqual(['5d', '21d']);
  });

  it('validates before writing', async () => {
    const calls = setup();
    const user = userEvent.setup();
    await screen.findByLabelText('Display name');
    await user.clear(screen.getByLabelText('Base currency'));
    await user.type(screen.getByLabelText('Base currency'), 'US');
    await user.click(screen.getByRole('button', { name: 'Save profile' }));
    expect(await screen.findByText('Base currency must be a 3-letter ISO code (e.g. USD).')).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('shows a 412 on save as "changed since you loaded it"', async () => {
    setup({ write: () => json({ title: 'Precondition Failed', status: 412 }, 412) });
    const user = userEvent.setup();
    await screen.findByLabelText('Display name');
    await user.click(screen.getByRole('button', { name: 'Save profile' }));
    expect(await screen.findByText('This changed since you loaded it — reload')).toBeInTheDocument();
  });

  it('marks a goal done with its own row version, and confirms before removing', async () => {
    const calls = setup({ goals: [GOAL] });
    const user = userEvent.setup();
    await screen.findByText('Down payment');
    await user.click(screen.getByRole('button', { name: 'Done' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH' && c.url === '/api/v1/goals/9')).toBe(true));
    expect(hdr(calls.find((c) => c.url === '/api/v1/goals/9')!)['If-Match']).toBe('"4"');
    await user.click(screen.getByRole('button', { name: 'Remove' }));
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Yes, remove' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.url === '/api/v1/goals/9')).toBe(true));
  });

  it('saves the emergency reserve', async () => {
    const calls = setup();
    const user = userEvent.setup();
    const input = await screen.findByLabelText(/Emergency cash reserve/);
    await user.clear(input);
    await user.type(input, '5000');
    await user.click(screen.getByRole('button', { name: 'Save reserve' }));
    expect(await screen.findByText('Emergency reserve set to $5,000.')).toBeInTheDocument();
    const post = calls.find((c) => c.url === '/api/v1/investor/reserve')!;
    expect(JSON.parse(String(post.init?.body))).toEqual({ amount: 5000 });
    expect(hdr(post)['X-CSRF-Token']).toBe('tok');
  });

  it('shows contacts masked as returned and saves routing changes', async () => {
    const calls = setup();
    const user = userEvent.setup();
    expect(await screen.findByText('a***@example.test', { exact: false })).toBeInTheDocument();
    await user.click(screen.getByLabelText('Material events — Email'));
    await user.click(screen.getByRole('button', { name: 'Save routing' }));
    expect(await screen.findByText('Routing saved.')).toBeInTheDocument();
    const post = calls.find((c) => c.url === '/api/v1/notifications/routing')!;
    expect(JSON.parse(String(post.init?.body))).toEqual({ category: 'MATERIAL', channel: 'EMAIL', enabled: true });
  });

  it('hides the admin sections from members and never calls the admin API', async () => {
    const calls = setup({ role: 'member' });
    await screen.findByLabelText('Display name');
    expect(screen.queryByText('Users')).toBeNull();
    expect(screen.queryByText('Access Requests')).toBeNull();
    expect(calls.some((c) => c.url.includes('/admin/'))).toBe(false);
  });

  it('shows users and access requests to admins, invites and approves', async () => {
    const calls = setup({ role: 'admin' });
    const user = userEvent.setup();
    expect(await screen.findByText('Users')).toBeInTheDocument();
    expect(await screen.findByText('pending first login')).toBeInTheDocument();
    expect(await screen.findByText('1 pending')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Email'), 'new@example.test');
    await user.click(screen.getByRole('button', { name: 'Invite' }));
    expect(await screen.findByText('Invited new@example.test.')).toBeInTheDocument();
    const inv = calls.find((c) => c.method === 'POST' && c.url === '/api/v1/admin/users')!;
    expect(JSON.parse(String(inv.init?.body))).toEqual({ email: 'new@example.test', role: 'member' });
    await user.click(screen.getByRole('button', { name: 'Approve' }));
    expect(await screen.findByText('Approved pat@example.test — invited as member.')).toBeInTheDocument();
    expect(calls.some((c) => c.url === '/api/v1/admin/access-requests/5/approve')).toBe(true);
  });
});
