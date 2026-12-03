import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Alert, ErrorNotice, Spinner } from '@/components/ui';
import { Badge, ConfirmButton, Section, profileKeys } from './common';

type User = components['schemas']['UserOut'];
type Req = components['schemas']['AccessRequestOut'];
const EMAIL_RE = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;]+$/;
const OWNER_RE = /^[A-Za-z0-9_-]{3,40}$/;

/** Admin-only sections. The page hides them from members; the API (admin dependency) is what actually refuses a member. */
export function AdminSections({ flash }: { flash: (m: string) => void }) {
  return (
    <>
      <UsersSection flash={flash} />
      <RequestsSection flash={flash} />
    </>
  );
}

function UsersSection({ flash }: { flash: (m: string) => void }) {
  const qc = useQueryClient();
  const users = useQuery({ queryKey: profileKeys.users, queryFn: () => api.get<User[]>('/admin/users') });
  const refresh = () => qc.invalidateQueries({ queryKey: profileKeys.users });
  const [email, setEmail] = useState('');
  const [owner, setOwner] = useState('');
  const [role, setRole] = useState<'member' | 'admin'>('member');
  const [problem, setProblem] = useState<string | null>(null);
  const [toDisable, setToDisable] = useState('');
  const invite = useMutation({
    mutationFn: (v: { email: string; owner: string | null; role: string }) =>
      api.post<User>('/admin/users', { email: v.email, role: v.role, ...(v.owner ? { owner: v.owner } : {}) }),
    onSuccess: async (_u, v) => {
      setEmail('');
      setOwner('');
      await refresh();
      flash(`Invited ${v.email}.`);
    },
  });
  const disable = useMutation({
    mutationFn: (u: User) => api.post<User>(`/admin/users/${u.id}/disable`),
    onSuccess: async (_r, u) => {
      setToDisable('');
      await refresh();
      flash(`Disabled ${u.email}.`);
    },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return setProblem('Email is required.');
    if (!EMAIL_RE.test(email.trim())) return setProblem('Enter a valid email address.');
    if (owner.trim() && !OWNER_RE.test(owner.trim())) return setProblem('Owner must be 3–40 letters, digits, - or _.');
    setProblem(null);
    invite.mutate({ email: email.trim(), owner: owner.trim() || null, role });
  }
  const rows = users.data ?? [];
  const target = rows.find((u) => u.email === toDisable);
  return (
    <Section title="Users" badge={<Badge tone="primary">admin</Badge>} open>
      {users.isLoading ? (
        <Spinner />
      ) : users.isError ? (
        <ErrorNotice error={users.error} />
      ) : rows.length === 0 ? (
        <p className="muted">No invited users yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="table" aria-label="Users">
            <thead>
              <tr>
                <th>email</th>
                <th>owner</th>
                <th>role</th>
                <th>enabled</th>
                <th>status</th>
                <th>last_login_at</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td>{u.owner}</td>
                  <td>{u.role}</td>
                  <td>{String(u.enabled)}</td>
                  <td>{u.bound ? 'bound' : 'pending first login'}</td>
                  <td>{u.last_login_at ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="pf-grid c4" onSubmit={submit} aria-label="Invite user">
        <label className="pf-field">
          Email
          <input
            value={email}
            placeholder="name@example.com"
            maxLength={254}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="pf-field">
          Owner (optional)
          <input
            value={owner}
            placeholder="new owner id"
            maxLength={40}
            onChange={(e) => setOwner(e.target.value)}
            title="Leave empty to create a fresh owner. Naming an existing owner attaches this email to that owner's data."
          />
        </label>
        <label className="pf-field">
          Role
          <select value={role} onChange={(e) => setRole(e.target.value as 'member' | 'admin')}>
            <option>member</option>
            <option>admin</option>
          </select>
        </label>
        <div style={{ alignSelf: 'end' }}>
          <button type="submit" className="btn" disabled={invite.isPending}>
            Invite
          </button>
        </div>
      </form>
      {problem && <Alert>{problem}</Alert>}
      <ErrorNotice error={invite.error ?? disable.error} />
      {rows.length > 0 && (
        <div className="pf-inline">
          <label className="pf-field">
            Disable a user
            <select value={toDisable} onChange={(e) => setToDisable(e.target.value)}>
              <option value="" />
              {rows
                .filter((u) => u.enabled)
                .map((u) => (
                  <option key={u.id}>{u.email}</option>
                ))}
            </select>
          </label>
          {target && (
            <ConfirmButton
              label="Disable"
              question={`Disable ${target.email}?`}
              confirmLabel="Yes, disable"
              disabled={disable.isPending}
              onConfirm={() => disable.mutate(target)}
            />
          )}
        </div>
      )}
    </Section>
  );
}

function RequestsSection({ flash }: { flash: (m: string) => void }) {
  const qc = useQueryClient();
  const reqs = useQuery({
    queryKey: profileKeys.requests,
    queryFn: () => api.get<Req[]>('/admin/access-requests', { query: { status: 'pending' } }),
  });
  const refresh = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: profileKeys.requests }),
      qc.invalidateQueries({ queryKey: profileKeys.users }),
    ]);
  const [owners, setOwners] = useState<Record<number, string>>({});
  const [roles, setRoles] = useState<Record<number, 'member' | 'admin'>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const approve = useMutation({
    mutationFn: (r: Req) =>
      api.post<User>(`/admin/access-requests/${r.id}/approve`, {
        role: roles[r.id] ?? 'member',
        ...(owners[r.id]?.trim() ? { owner: owners[r.id]!.trim() } : {}),
      }),
    onSuccess: async (_u, r) => {
      await refresh();
      flash(`Approved ${r.email} — invited as ${roles[r.id] ?? 'member'}.`);
    },
  });
  const deny = useMutation({
    mutationFn: (r: Req) => api.post(`/admin/access-requests/${r.id}/reject`),
    onSuccess: async (_x, r) => {
      await refresh();
      flash(`Denied ${r.email}'s request.`);
    },
  });
  const rows = reqs.data ?? [];
  return (
    <Section
      title="Access Requests"
      badge={
        <Badge tone={rows.length ? 'warning' : 'primary'}>
          {rows.length ? `${rows.length} pending` : 'none pending'}
        </Badge>
      }
      open={rows.length > 0}
    >
      {reqs.isLoading ? (
        <Spinner />
      ) : reqs.isError ? (
        <ErrorNotice error={reqs.error} />
      ) : rows.length === 0 ? (
        <p className="muted">No pending requests from the landing page&apos;s &quot;Request an invite&quot; form.</p>
      ) : null}
      {problem && <Alert>{problem}</Alert>}
      <ErrorNotice error={approve.error ?? deny.error} />
      {rows.map((r) => (
        <div className="pf-row" key={r.id}>
          <span>
            <strong>{r.name}</strong> <span className="muted">{r.email}</span>
            <br />
            <span className="muted">{r.message || '—'}</span>
          </span>
          <span className="pf-inline">
            <input
              aria-label={`Owner for ${r.email}`}
              placeholder="owner (optional)"
              maxLength={40}
              value={owners[r.id] ?? ''}
              onChange={(e) => setOwners((o) => ({ ...o, [r.id]: e.target.value }))}
            />
            <select
              aria-label={`Role for ${r.email}`}
              value={roles[r.id] ?? 'member'}
              onChange={(e) => setRoles((o) => ({ ...o, [r.id]: e.target.value as 'member' | 'admin' }))}
            >
              <option>member</option>
              <option>admin</option>
            </select>
            <button
              className="btn small primary"
              disabled={approve.isPending}
              onClick={() => {
                const o = owners[r.id]?.trim();
                if (o && !OWNER_RE.test(o)) return setProblem('Owner must be 3–40 letters, digits, - or _.');
                setProblem(null);
                approve.mutate(r);
              }}
            >
              Approve
            </button>
            <ConfirmButton
              label="Deny"
              question={`Deny ${r.email}?`}
              confirmLabel="Yes, deny"
              disabled={deny.isPending}
              onConfirm={() => deny.mutate(r)}
            />
          </span>
        </div>
      ))}
    </Section>
  );
}
