import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Alert, ErrorNotice, Spinner } from '@/components/ui';
import { Badge, ConfirmButton, Section, profileKeys, type ContactT, type NotifT } from './common';

type PushOut = components['schemas']['PushSetupOut'];
type PrefsOut = NotifT['preferences'];

const PUSH_STEPS = [
  'Install the ntfy app (iPhone: App Store · Android: Google Play or F-Droid).',
  'In the app tap + and choose Subscribe to topic.',
  'Enter your topic exactly as shown.',
  'Back here, press Send test, and when it appears on your phone press I got it.',
];
const EMAIL_RE = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;]+$/;

function badgeFor(c: ContactT): { label: string; tone: 'success' | 'warning' | 'neutral' } {
  if (c.opted_out) return { label: 'Opted out', tone: 'neutral' };
  return c.verified ? { label: 'Verified', tone: 'success' } : { label: 'Not verified yet', tone: 'warning' };
}

/** Same rule as notifications_view.summary_line: a channel is "on" only with a verified, opted-in contact AND at least one alert routed to it. */
export function summaryLine(n: NotifT): string {
  const routed = (ch: string) => n.grid.some((r) => r.cells.some((c) => c.channel === ch && c.enabled));
  const parts = (['EMAIL', 'PUSH'] as const).map((ch) => {
    const label = ch === 'EMAIL' ? 'Email' : 'Push';
    const mine = n.contacts.filter((c) => c.channel === ch);
    if (mine.length === 0) return `${label} not set up`;
    if (mine.some((c) => c.verified && !c.opted_out))
      return routed(ch) ? `${label} on` : `${label} ready, no alerts routed`;
    if (mine.some((c) => c.verified)) return `${label} opted out`;
    return `${label} not verified`;
  });
  return `${parts.join(' · ')} · severity ≥ ${n.preferences.min_severity_threshold ?? '—'}`;
}

export function NotificationsSection({ flash }: { flash: (m: string) => void }) {
  const q = useQuery({ queryKey: profileKeys.notifications, queryFn: () => api.get<NotifT>('/notifications') });
  if (q.isLoading)
    return (
      <Section title="Notifications" open>
        <Spinner label="Loading notifications…" />
      </Section>
    );
  if (q.isError || !q.data)
    return (
      <Section title="Notifications" open>
        <ErrorNotice error={q.error} />
      </Section>
    );
  return <Body n={q.data} flash={flash} />;
}

function Body({ n, flash }: { n: NotifT; flash: (m: string) => void }) {
  const qc = useQueryClient();
  const [push, setPush] = useState<PushOut | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: profileKeys.profile });
  const act = <V,>(fn: (v: V) => Promise<unknown>, ok: string | ((r: unknown) => string | null)) =>
    // eslint-disable-next-line react-hooks/rules-of-hooks -- called unconditionally, in a fixed order, from this component only
    useMutation({
      mutationFn: fn,
      onSuccess: async (r) => {
        await refresh();
        const m = typeof ok === 'function' ? ok(r) : ok;
        if (m) flash(m);
      },
    });
  const optIn = act((id: number) => api.post(`/notifications/contacts/${id}/opt-in`), 'Opted back in.');
  const optOut = act((id: number) => api.post(`/notifications/contacts/${id}/opt-out`), 'Opted out.');
  const remove = act((id: number) => api.delete(`/notifications/contacts/${id}`), 'Removed.');
  const sendCode = act(
    (id: number) => api.post(`/notifications/contacts/${id}/verification`),
    () => {
      setInfo('Code sent. It is valid for a few minutes.');
      return null;
    },
  );
  const verify = act(
    (v: { id: number; code: string }) =>
      api.post(`/notifications/contacts/${v.id}/verification/confirm`, { code: v.code }),
    'Address verified.',
  );
  const addAlt = act(
    (address: string) => api.post('/notifications/contacts', { channel: 'EMAIL', address }),
    'Alternate email added — now verify it.',
  );
  const setupPush = act(
    () => api.post<PushOut>('/notifications/push/setup'),
    (r) => {
      setPush(r as PushOut);
      return 'Phone push set up — follow the steps below.';
    },
  );
  const regen = act(
    () => api.post<PushOut>('/notifications/push/regenerate'),
    (r) => {
      setPush(r as PushOut);
      return 'New topic created — subscribe to it and verify again.';
    },
  );
  const confirmPush = act(() => api.post('/notifications/push/confirm'), 'Phone push verified.');
  const test = act(
    (channel: 'EMAIL' | 'PUSH') => api.post('/notifications/test', { channel }),
    (r) => {
      void r;
      setInfo('Test sent. For push, press “I got it” once it arrives.');
      return null;
    },
  );
  const err =
    optIn.error ??
    optOut.error ??
    remove.error ??
    sendCode.error ??
    verify.error ??
    addAlt.error ??
    setupPush.error ??
    regen.error ??
    confirmPush.error ??
    test.error;

  const people = n.contacts.filter((c) => c.kind !== 'TOPIC');
  const pushRow = n.contacts.find((c) => c.kind === 'TOPIC');
  const [codes, setCodes] = useState<Record<number, string>>({});
  const [alt, setAlt] = useState('');
  const [altProblem, setAltProblem] = useState<string | null>(null);
  const hasAlt = n.contacts.some((c) => c.kind === 'ALTERNATE');
  const notes = n.grid.flatMap((r) =>
    r.cells.filter((c) => c.editable && c.enabled && c.note).map((c) => `${r.label} — ${c.label}: ${c.note}`),
  );

  return (
    <Section title="Notifications" badge={<Badge tone="primary">{summaryLine(n)}</Badge>}>
      <p className="muted">
        Choose where alerts reach you and which kinds you want. Alerts are informational — they never tell you to trade
        — and phone push is always the short form with no amounts.
      </p>
      {info && <Alert kind="success">{info}</Alert>}
      <ErrorNotice error={err} />

      <strong>Where to reach me</strong>
      {people.map((c) => {
        const b = badgeFor(c);
        return (
          <div key={c.id}>
            <div className="pf-row">
              <span>
                <strong>{c.title}</strong> · {c.masked}
              </span>
              <Badge tone={b.tone}>{b.label}</Badge>
              <span className="pf-inline">
                {c.opted_out ? (
                  <button className="btn small" onClick={() => optIn.mutate(c.id)}>
                    Opt back in
                  </button>
                ) : (
                  <button
                    className="btn small"
                    title="Stop messages to this address (you can opt back in)."
                    onClick={() => optOut.mutate(c.id)}
                  >
                    Opt out
                  </button>
                )}
                {c.can_remove && (
                  <ConfirmButton
                    label="Remove"
                    question={`Remove ${c.title}?`}
                    confirmLabel="Yes, remove"
                    onConfirm={() => remove.mutate(c.id)}
                  />
                )}
              </span>
            </div>
            {c.can_verify_by_code && (
              <div className="pf-inline" style={{ marginTop: 8 }}>
                <label className="pf-field">
                  6-digit code from the email we sent
                  <input
                    inputMode="numeric"
                    maxLength={6}
                    value={codes[c.id] ?? ''}
                    onChange={(e) => setCodes((o) => ({ ...o, [c.id]: e.target.value }))}
                  />
                </label>
                <button
                  className="btn small"
                  title="Emails a code to this address (one per minute)."
                  onClick={() => sendCode.mutate(c.id)}
                >
                  Send code
                </button>
                <button
                  className="btn small primary"
                  onClick={() => verify.mutate({ id: c.id, code: (codes[c.id] ?? '').trim() })}
                >
                  Verify
                </button>
              </div>
            )}
          </div>
        );
      })}
      {!hasAlt && (
        <form
          className="pf-inline"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (!EMAIL_RE.test(alt.trim())) return setAltProblem('Enter a valid email address.');
            setAltProblem(null);
            addAlt.mutate(alt.trim(), { onSuccess: () => setAlt('') });
          }}
        >
          <label className="pf-field">
            Add one alternate email
            <input
              value={alt}
              placeholder="name@example.com"
              maxLength={254}
              onChange={(e) => setAlt(e.target.value)}
              title="You can have one extra address. It receives nothing until you verify it with a code."
            />
          </label>
          <button type="submit" className="btn small">
            Add email
          </button>
          {altProblem && <Alert>{altProblem}</Alert>}
        </form>
      )}

      <strong>Phone push</strong>
      {!pushRow ? (
        <>
          <p className="muted">Get short alerts on your phone through the free ntfy app.</p>
          <div>
            <button className="btn small" onClick={() => setupPush.mutate(undefined)}>
              Set up phone push
            </button>
          </div>
        </>
      ) : (
        <>
          <div>
            <Badge tone={badgeFor(pushRow).tone}>{badgeFor(pushRow).label}</Badge>
          </div>
          <details open={!pushRow.verified}>
            <summary>Show my topic and setup steps</summary>
            <ol>
              {PUSH_STEPS.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ol>
            {push ? (
              <p>
                <code className="pf-code" data-testid="push-topic">
                  {push.topic}
                </code>
              </p>
            ) : (
              <p className="muted">
                For your safety the topic is shown only when it is created. Press “Replace topic” to get a new one.
              </p>
            )}
            <Alert kind="warning">
              Your topic works like a password: anyone who knows it can read your pushes. Don&apos;t share it. Push
              messages never contain amounts or position sizes.
            </Alert>
          </details>
          <div className="pf-inline">
            {pushRow.opted_out ? (
              <button className="btn small" onClick={() => optIn.mutate(pushRow.id)}>
                Opt back in
              </button>
            ) : (
              <button className="btn small" onClick={() => optOut.mutate(pushRow.id)}>
                Opt out
              </button>
            )}
            {!pushRow.verified && (
              <button
                className="btn small primary"
                title="Press after the test notification appears on your phone."
                onClick={() => confirmPush.mutate(undefined)}
              >
                I got it
              </button>
            )}
            <ConfirmButton
              label="Replace topic"
              question="The old topic stops working. Replace it?"
              confirmLabel="Yes, replace"
              onConfirm={() => regen.mutate(undefined)}
            />
          </div>
        </>
      )}

      <Routing key={JSON.stringify(n.grid)} n={n} flash={flash} notes={notes} />
      <Preferences key={JSON.stringify(n.preferences)} p={n.preferences} flash={flash} />

      <strong>Send a test</strong>
      <div className="pf-inline">
        <button
          className="btn small"
          disabled={!n.can_test['EMAIL']}
          title={n.can_test['EMAIL'] ? '' : "Email isn't switched on yet — ask an administrator."}
          onClick={() => test.mutate('EMAIL')}
        >
          Send test email
        </button>
        <button
          className="btn small"
          disabled={!(n.can_test['PUSH'] && pushRow)}
          title={pushRow ? '' : 'Set up phone push first.'}
          onClick={() => test.mutate('PUSH')}
        >
          Send test push
        </button>
        <span className="muted">WhatsApp and SMS are not available yet.</span>
      </div>

      <strong>My recent notifications</strong>
      {n.recent.length === 0 ? (
        <p className="muted">Nothing yet. Alerts you are sent, held or skipped will be listed here.</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>When</th>
                <th>Type</th>
                <th>Channel</th>
                <th>Status</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {n.recent.map((r, i) => (
                <tr key={i}>
                  <td>{r.when}</td>
                  <td>{r.type}</td>
                  <td>{r.channel}</td>
                  <td>{r.status}</td>
                  <td>{r.message ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

function Routing({ n, flash, notes }: { n: NotifT; flash: (m: string) => void; notes: string[] }) {
  const qc = useQueryClient();
  const key = (cat: string, ch: string) => `${cat}|${ch}`;
  const [sel, setSel] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(n.grid.flatMap((r) => r.cells.map((c) => [key(r.category, c.channel), c.enabled]))),
  );
  const [none, setNone] = useState(false);
  const save = useMutation({
    mutationFn: async () => {
      const changes = n.grid.flatMap((r) =>
        r.cells
          .filter((c) => c.editable && sel[key(r.category, c.channel)] !== c.enabled)
          .map((c) => ({ category: r.category, channel: c.channel, enabled: !!sel[key(r.category, c.channel)] })),
      );
      for (const ch of changes) await api.post('/notifications/routing', ch);
      return changes.length;
    },
    onSuccess: async (count) => {
      if (count === 0) return setNone(true);
      setNone(false);
      await qc.invalidateQueries({ queryKey: profileKeys.profile });
      flash('Routing saved.');
    },
  });
  const head = n.grid[0]?.cells ?? [];
  return (
    <>
      <strong>Which alerts go where</strong>
      <div className="pf-routing" role="group" aria-label="Alert routing">
        <span className="h">Alert type</span>
        {head.map((c) => (
          <span key={c.channel} className="h">
            {c.label}
            {c.note === 'Coming later' ? ' · coming later' : ''}
          </span>
        ))}
        {n.grid.map((r) => (
          <div key={r.category} style={{ display: 'contents' }}>
            <span>{r.label}</span>
            {r.cells.map((c) => (
              <input
                key={c.channel}
                type="checkbox"
                aria-label={`${r.label} — ${c.label}`}
                title={c.note || undefined}
                checked={!!sel[key(r.category, c.channel)]}
                disabled={!c.editable}
                onChange={(e) => setSel((o) => ({ ...o, [key(r.category, c.channel)]: e.target.checked }))}
              />
            ))}
          </div>
        ))}
      </div>
      <div>
        <button className="btn primary" disabled={save.isPending} onClick={() => save.mutate()}>
          Save routing
        </button>
      </div>
      {none && <Alert kind="info">Nothing changed.</Alert>}
      <ErrorNotice error={save.error} />
      {notes.length > 0 && (
        <details>
          <summary>Why some switched-on alerts won&apos;t arrive yet</summary>
          <ul>
            {notes.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function Preferences({ p, flash }: { p: PrefsOut; flash: (m: string) => void }) {
  const qc = useQueryClient();
  const [level, setLevel] = useState(p.content_level === 'DETAILED' ? 'DETAILED' : 'BRIEF');
  const [digest, setDigest] = useState(p.digest_time ?? '07:30');
  const [qs, setQs] = useState(p.quiet_hours_start ?? '');
  const [qe, setQe] = useState(p.quiet_hours_end ?? '');
  const [mode, setMode] = useState(p.quiet_hours_mode === 'SUPPRESS' ? 'SUPPRESS' : 'DEFER');
  const [sev, setSev] = useState(String(p.min_severity_threshold ?? 3));
  const [useConv, setUseConv] = useState(p.min_conviction_threshold != null);
  const [conv, setConv] = useState(String(p.min_conviction_threshold ?? 6));
  const [problems, setProblems] = useState<string[]>([]);
  const save = useMutation({
    mutationFn: () =>
      api.post('/notifications/preferences', {
        content_level: level,
        quiet_hours_mode: mode,
        digest_time: digest || null,
        quiet_hours_start: qs || null,
        quiet_hours_end: qe || null,
        min_severity_threshold: Number(sev),
        min_conviction_threshold: useConv ? Number(conv) : null,
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: profileKeys.profile });
      flash('Preferences saved.');
    },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    const out: string[] = [];
    if (!!qs !== !!qe) out.push('Quiet hours need both a start and an end time (or neither).');
    if (!(Number(sev) >= 1 && Number(sev) <= 5)) out.push('Minimum severity must be between 1 and 5.');
    if (useConv && !(Number(conv) >= 0 && Number(conv) <= 10)) out.push('Minimum conviction must be between 0 and 10.');
    setProblems(out);
    if (out.length === 0) save.mutate();
  }
  return (
    <>
      <strong>How and when</strong>
      <form onSubmit={submit} className="pf-sec-body" style={{ padding: 0 }} aria-label="Notification preferences">
        <div className="pf-grid c2">
          <fieldset
            className="pf-radio"
            title="Phone push is always brief. Detailed email may include amounts and account names."
          >
            <legend>Message detail</legend>
            <label className="pf-check">
              <input type="radio" name="level" checked={level === 'BRIEF'} onChange={() => setLevel('BRIEF')} /> Brief
              (no amounts)
            </label>
            <label className="pf-check">
              <input type="radio" name="level" checked={level === 'DETAILED'} onChange={() => setLevel('DETAILED')} />{' '}
              Detailed (email only)
            </label>
          </fieldset>
          <label className="pf-field">
            Daily digest time
            <input type="time" step={900} value={digest} onChange={(e) => setDigest(e.target.value)} />
            <span className="pf-help">
              In your profile timezone. The digest is an email and is off until you switch it on above.
            </span>
          </label>
        </div>
        <div className="pf-grid c3">
          <label className="pf-field">
            Quiet hours start
            <input type="time" step={900} value={qs} onChange={(e) => setQs(e.target.value)} />
          </label>
          <label className="pf-field">
            Quiet hours end
            <input
              type="time"
              step={900}
              value={qe}
              onChange={(e) => setQe(e.target.value)}
              title="A start later than the end spans midnight (e.g. 22:00 → 07:00)."
            />
          </label>
          <fieldset className="pf-radio">
            <legend>Alerts that arrive in quiet hours</legend>
            <label className="pf-check">
              <input type="radio" name="mode" checked={mode === 'DEFER'} onChange={() => setMode('DEFER')} /> Hold until
              they end
            </label>
            <label className="pf-check">
              <input type="radio" name="mode" checked={mode === 'SUPPRESS'} onChange={() => setMode('SUPPRESS')} /> Drop
              them
            </label>
          </fieldset>
        </div>
        <div className="pf-grid c3">
          <label className="pf-field">
            Minimum severity (1–5)
            <input type="number" min={1} max={5} step={1} value={sev} onChange={(e) => setSev(e.target.value)} />
          </label>
          <label className="pf-check">
            <input type="checkbox" checked={useConv} onChange={(e) => setUseConv(e.target.checked)} /> Apply a
            conviction floor
          </label>
          <label className="pf-field">
            Minimum conviction (0–10)
            <input
              type="number"
              min={0}
              max={10}
              step={1}
              value={conv}
              onChange={(e) => setConv(e.target.value)}
              title="Only enforced when a conviction is known and the box is ticked."
            />
          </label>
        </div>
        {problems.map((m) => (
          <Alert key={m}>{m}</Alert>
        ))}
        <ErrorNotice error={save.error} />
        <div>
          <button type="submit" className="btn primary" disabled={save.isPending}>
            Save preferences
          </button>
        </div>
      </form>
    </>
  );
}
