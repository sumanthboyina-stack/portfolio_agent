import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api } from '@/api/client';
import { useAuth } from '@/auth/AuthProvider';
import { Alert, Card, ErrorNotice, PageHeader, Spinner } from '@/components/ui';
import { AdminSections } from './admin';
import {
  Badge,
  Section,
  fmtTs,
  getOptions,
  getProfile,
  profileKeys,
  type NotifT,
  type OptionsT,
  type ProfileT,
} from './common';
import { InvestorSection } from './investor';
import { NotificationsSection, summaryLine } from './notifications';
import './profile.css';

const GICS = [
  'Communication Services',
  'Consumer Discretionary',
  'Consumer Staples',
  'Energy',
  'Financials',
  'Health Care',
  'Industrials',
  'Information Technology',
  'Materials',
  'Real Estate',
  'Utilities',
];
const HORIZONS: [string, string][] = [
  ['5d', '5 trading days'],
  ['21d', '~1 month'],
  ['63d', '~1 quarter'],
  ['250d', '~1 year'],
];

function todayIn(tz: string): string {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: tz }).format(new Date());
  } catch {
    return new Date().toISOString().slice(0, 10);
  }
}

function validTimezone(tz: string): boolean {
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: tz });
    return /^[A-Za-z0-9_+\-/]+$/.test(tz);
  } catch {
    return false;
  }
}

function StatusStrip({ p, updatedAt }: { p: ProfileT; updatedAt: string | null | undefined }) {
  const notif = useQuery({ queryKey: profileKeys.notifications, queryFn: () => api.get<NotifT>('/notifications') });
  const s = p.blackout_start;
  const e = p.blackout_end;
  const today = todayIn(p.timezone);
  const inWindow = !!(s || e) && (!s || today >= s) && (!e || today <= e);
  return (
    <div className="pf-strip">
      <Card>
        <div className="pf-cap">Pre-clearance</div>
        <div className="pf-val">
          {p.pre_clearance_required ? <Badge tone="success">Required</Badge> : <Badge tone="warning">Disabled</Badge>}
        </div>
      </Card>
      <Card>
        <div className="pf-cap">Blackout window</div>
        <div className="pf-val">
          {s || e ? `${s ?? 'open'} → ${e ?? 'open'}` : 'none'} {inWindow && <Badge tone="warning">active today</Badge>}
        </div>
      </Card>
      <Card>
        <div className="pf-cap">Notifications</div>
        <div className="pf-val">{notif.data ? summaryLine(notif.data) : '—'}</div>
      </Card>
      <Card>
        <div className="pf-cap">Last saved</div>
        <div className="pf-val">{fmtTs(updatedAt, p.timezone)}</div>
      </Card>
    </div>
  );
}

function ProfileForm({ p, o, flash }: { p: ProfileT; o: OptionsT; flash: (m: string) => void }) {
  const qc = useQueryClient();
  const locked = p.limits_source === 'profile';
  const [displayName, setDisplayName] = useState(p.display_name ?? '');
  const [currency, setCurrency] = useState(p.base_currency);
  const [tz, setTz] = useState(p.timezone);
  const [maxSector, setMaxSector] = useState(String(locked ? o.effective_max_sector_pct : p.max_sector_pct));
  const [maxIssuer, setMaxIssuer] = useState(String(locked ? o.effective_max_issuer_pct : p.max_issuer_pct));
  const [maxCand, setMaxCand] = useState(
    String(locked ? o.effective_max_candidate_pct_of_cash / 100 : p.max_per_candidate_pct_of_cash),
  );
  const [maxPost, setMaxPost] = useState(
    String(locked ? o.effective_max_position_pct / 100 : p.max_post_trade_position_pct),
  );
  const [excl, setExcl] = useState<string[]>(p.sector_exclusions ?? []);
  const [custom, setCustom] = useState('');
  const [employer, setEmployer] = useState(p.employer ?? '');
  const [preClr, setPreClr] = useState(!!p.pre_clearance_required);
  const [bStart, setBStart] = useState(p.blackout_start ?? '');
  const [bEnd, setBEnd] = useState(p.blackout_end ?? '');
  const [disc, setDisc] = useState(!!o.disclaimer_accepted_at);
  const [horizons, setHorizons] = useState<string[]>(
    (p.preferred_horizons ?? []).length ? p.preferred_horizons! : HORIZONS.map(([h]) => h),
  );
  const [problems, setProblems] = useState<string[]>([]);

  const save = useMutation({
    mutationFn: async () => {
      const body: Record<string, unknown> = {
        display_name: displayName.trim() || null,
        base_currency: currency.trim().toUpperCase(),
        timezone: tz.trim(),
        sector_exclusions: excl,
        employer: employer.trim() || null,
        pre_clearance_required: preClr,
        blackout_start: bStart || null,
        blackout_end: bEnd || null,
        preferred_horizons: horizons,
      };
      if (!locked) {
        // While the limits come from the investor profile the inputs are read-only: the user's stored numbers are left untouched.
        Object.assign(body, {
          max_sector_pct: Number(maxSector),
          max_issuer_pct: Number(maxIssuer),
          max_per_candidate_pct_of_cash: Number(maxCand),
          max_post_trade_position_pct: Number(maxPost),
        });
      }
      await api.patch('/profile', body, { version: o.profile_version });
      if (disc !== !!o.disclaimer_accepted_at) {
        const fresh = await getOptions(); // the PATCH bumped the row version
        await api.post('/profile/disclaimer', { accepted: disc }, { version: fresh.profile_version });
      }
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: profileKeys.profile });
      flash('Profile saved.');
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    const out: string[] = [];
    if (!locked) {
      for (const [label, v] of [
        ['Max sector %', maxSector],
        ['Max issuer %', maxIssuer],
      ] as const) {
        if (!(Number(v) >= 0 && Number(v) <= 100)) out.push(`${label} must be between 0 and 100 (got ${v}).`);
      }
      for (const [label, v] of [
        ['Max per-candidate share of new cash', maxCand],
        ['Max post-trade position', maxPost],
      ] as const) {
        if (!(Number(v) >= 0 && Number(v) <= 1)) out.push(`${label} must be a fraction between 0 and 1 (got ${v}).`);
      }
    }
    if (!/^[A-Za-z]{3}$/.test(currency.trim())) out.push('Base currency must be a 3-letter ISO code (e.g. USD).');
    if (!validTimezone(tz.trim())) out.push(`Unknown timezone '${tz}' (use an IANA name like America/Chicago).`);
    if (bStart && bEnd && bStart > bEnd) out.push('Blackout start must be on or before blackout end.');
    if (horizons.length === 0) out.push('Select at least one prediction horizon.');
    setProblems(out);
    if (out.length === 0) save.mutate();
  }

  const sectorOptions = [...new Set([...GICS, ...excl])].sort();
  const num = (label: string, v: string, set: (s: string) => void, step: number, help: string, disabled: boolean) => (
    <label className="pf-field">
      {label}
      <input
        type="number"
        min={0}
        step={step}
        value={v}
        disabled={disabled}
        onChange={(e) => set(e.target.value)}
        title={help}
      />
    </label>
  );
  return (
    <form onSubmit={submit} aria-label="Profile form">
      <Section title="Identity" badge={<Badge tone="neutral">display · currency · timezone</Badge>} open>
        <div className="pf-grid c3">
          <label className="pf-field">
            Display name
            <input
              value={displayName}
              placeholder="Your name"
              maxLength={200}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </label>
          <label className="pf-field">
            Base currency
            <input
              value={currency}
              maxLength={3}
              onChange={(e) => setCurrency(e.target.value)}
              title="3-letter ISO code used for reporting"
            />
          </label>
          <label className="pf-field">
            Timezone
            <input
              value={tz}
              maxLength={60}
              onChange={(e) => setTz(e.target.value)}
              title="IANA name, e.g. America/Chicago — used for blackout dates and quiet hours"
            />
          </label>
        </div>
      </Section>
      <Section title="Mandate Limits" badge={<Badge tone="neutral">used by the portfolio optimizer</Badge>}>
        <p className="muted">
          Concentration thresholds are percentages of total portfolio value; cash caps are fractions. The defaults (25 /
          15 / 0.40 / 0.15) match the optimizer&apos;s built-in fallbacks.
        </p>
        {locked && (
          <Alert kind="info">
            These are your profile&apos;s limits (read-only). To set your own, choose “My own numbers” under Investor
            profile → Concentration limits.
          </Alert>
        )}
        <div className="pf-grid c4">
          {num(
            'Max sector concentration (%)',
            maxSector,
            setMaxSector,
            1,
            'Holdings pushing a sector past this share are flagged for trimming and penalised as top-up candidates.',
            locked,
          )}
          {num(
            'Max issuer concentration (%)',
            maxIssuer,
            setMaxIssuer,
            1,
            'Same as sector, but for a single issuer across share classes.',
            locked,
          )}
          {num(
            'Max share of new cash per candidate',
            maxCand,
            setMaxCand,
            0.05,
            'Fraction 0–1. 0.40 = no single allocation exceeds 40% of the new cash.',
            locked,
          )}
          {num(
            'Max post-trade position',
            maxPost,
            setMaxPost,
            0.01,
            'Fraction 0–1 of post-trade total value any one position may reach.',
            locked,
          )}
        </div>
        <fieldset className="pf-radio" style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 14 }}>
          <legend>
            Sector exclusions{' '}
            <span className="pf-help">Sectors you never want recommended. Type to add a custom name.</span>
          </legend>
          {sectorOptions.map((s) => (
            <label key={s} className="pf-check">
              <input
                type="checkbox"
                checked={excl.includes(s)}
                onChange={(e) => setExcl((c) => (e.target.checked ? [...c, s] : c.filter((x) => x !== s)))}
              />{' '}
              {s}
            </label>
          ))}
        </fieldset>
        <div className="pf-inline">
          <input
            aria-label="Custom sector"
            placeholder="Custom sector"
            maxLength={60}
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
          />
          <button
            type="button"
            className="btn small"
            onClick={() => {
              const v = custom.trim();
              if (v && !excl.includes(v)) setExcl((c) => [...c, v]);
              setCustom('');
            }}
          >
            Add sector
          </button>
        </div>
      </Section>
      <Section title="Compliance" badge={<Badge tone="neutral">clearance agent</Badge>}>
        <div className="pf-grid c2">
          <label className="pf-field">
            Employer
            <input
              value={employer}
              placeholder="Optional"
              maxLength={200}
              onChange={(e) => setEmployer(e.target.value)}
            />
          </label>
          <label
            className="pf-check"
            title="When off, the clearance step is skipped for `--agent clearance` and inside the full pipeline."
          >
            <input type="checkbox" role="switch" checked={preClr} onChange={(e) => setPreClr(e.target.checked)} />{' '}
            Pre-trade clearance required
          </label>
        </div>
        <div className="pf-grid c3">
          <label className="pf-field">
            Blackout start
            <input
              type="date"
              value={bStart}
              onChange={(e) => setBStart(e.target.value)}
              title="Inclusive. Leave empty for no blackout."
            />
          </label>
          <label className="pf-field">
            Blackout end
            <input
              type="date"
              value={bEnd}
              onChange={(e) => setBEnd(e.target.value)}
              title="Inclusive. Leave empty for an open-ended window."
            />
          </label>
          <label className="pf-check" title={`Accepted: ${fmtTs(o.disclaimer_accepted_at, p.timezone)}`}>
            <input type="checkbox" checked={disc} onChange={(e) => setDisc(e.target.checked)} /> I have read and accept
            the disclaimer
          </label>
        </div>
      </Section>
      <Section title="Prediction Horizons" badge={<Badge tone="neutral">generation filter</Badge>}>
        <fieldset className="pf-radio" style={{ flexDirection: 'row', gap: 16 }}>
          <legend>
            Preferred horizons{' '}
            <span className="pf-help">
              Only these horizons get per-horizon weights and predictions. Weighting math is unchanged.
            </span>
          </legend>
          {HORIZONS.map(([h, help]) => (
            <label key={h} className="pf-check">
              <input
                type="checkbox"
                checked={horizons.includes(h)}
                onChange={(e) => setHorizons((c) => (e.target.checked ? [...c, h] : c.filter((x) => x !== h)))}
              />{' '}
              {h} · {help}
            </label>
          ))}
        </fieldset>
      </Section>
      {problems.map((m) => (
        <Alert key={m}>{m}</Alert>
      ))}
      <ErrorNotice error={save.error} />
      <div style={{ marginTop: 10 }}>
        <button type="submit" className="btn primary" disabled={save.isPending}>
          Save profile
        </button>
      </div>
    </form>
  );
}

export default function Page() {
  const { isAdmin } = useAuth();
  const profile = useQuery({ queryKey: profileKeys.profile, queryFn: getProfile });
  const options = useQuery({ queryKey: profileKeys.options, queryFn: getOptions });
  const [msg, setMsg] = useState<string | null>(null);
  const top = useRef<HTMLDivElement | null>(null);
  const flash = (m: string) => setMsg(m);
  useEffect(() => {
    if (msg) top.current?.scrollIntoView?.({ block: 'start' });
  }, [msg]);
  return (
    <>
      <PageHeader title="Profile" subtitle="Identity, mandate limits, compliance, notifications and horizons" />
      <div ref={top}>{msg && <Alert kind="success">{msg}</Alert>}</div>
      {profile.isLoading || options.isLoading ? (
        <Spinner />
      ) : profile.isError || options.isError || !profile.data || !options.data ? (
        <ErrorNotice error={profile.error ?? options.error} />
      ) : (
        <>
          <StatusStrip p={profile.data} updatedAt={options.data.updated_at} />
          <InvestorSection profile={profile.data} flash={flash} />
          {/* keyed by the row version: after a save (or a reload) the form restarts from what the server now holds */}
          <ProfileForm key={options.data.profile_version} p={profile.data} o={options.data} flash={flash} />
          <NotificationsSection flash={flash} />
          {isAdmin && (
            <>
              <hr />
              <AdminSections flash={flash} />
            </>
          )}
        </>
      )}
    </>
  );
}
