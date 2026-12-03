import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Alert, ErrorNotice, Spinner } from '@/components/ui';
import {
  Badge,
  ConfirmButton,
  Section,
  dollars,
  getOptions,
  profileKeys,
  titleCase,
  type GoalT,
  type OptionsT,
  type ProfileT,
} from './common';

type Band = components['schemas']['BandOut'];
type Quiz = components['schemas']['QuizResultOut'];

const CLASSES = ['US_EQUITY', 'INTL_EQUITY', 'FIXED_INCOME', 'REAL_ESTATE', 'COMMODITY', 'CASH'] as const;
const CLASS_LABELS: Record<string, string> = {
  US_EQUITY: 'US stocks',
  INTL_EQUITY: 'International stocks',
  FIXED_INCOME: 'Bonds',
  REAL_ESTATE: 'Real estate',
  COMMODITY: 'Commodities',
  CASH: 'Cash',
};
const BAR_COLORS: Record<string, string> = {
  US_EQUITY: '#2563EB',
  INTL_EQUITY: '#7C3AED',
  FIXED_INCOME: '#059669',
  REAL_ESTATE: '#D97706',
  COMMODITY: '#B45309',
  CASH: '#6B7280',
};
const RISK = ['CONSERVATIVE', 'MODERATE', 'AGGRESSIVE'];
const GOAL_TYPES = ['EDUCATION', 'HOUSE', 'OTHER', 'RETIREMENT'] as const;
const SOURCE_NOTE: Record<string, string> = { DEFAULT: 'default', QUIZ: 'from your quiz', PICKED: 'your choice' };

export function AllocationBars({ bands }: { bands: Band[] }) {
  return (
    <div className="pf-bars">
      {CLASSES.map((c) => bands.find((b) => b.asset_class === c))
        .filter((b): b is Band => !!b && !(b.target === 0 && b.max === 0))
        .map((b) => (
          <div className="bar-row" key={b.asset_class}>
            <div className="lbl">{CLASS_LABELS[b.asset_class] ?? b.asset_class}</div>
            <div className="track">
              <div
                className="fill"
                style={{ width: `${b.target.toFixed(0)}%`, background: BAR_COLORS[b.asset_class] ?? '#2563EB' }}
              />
            </div>
            <div className="val">
              <b>{b.target.toFixed(0)}%</b>{' '}
              <span className="rng">
                ({b.min.toFixed(0)}–{b.max.toFixed(0)}%)
              </span>
            </div>
          </div>
        ))}
    </div>
  );
}

function useInvestorMutation<V>(
  fn: (v: V) => Promise<unknown>,
  message: (v: V, r: unknown) => string,
  flash: (m: string) => void,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (r, v) => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: profileKeys.profile }),
        qc.invalidateQueries({ queryKey: profileKeys.goals }),
      ]);
      flash(message(v, r));
    },
  });
}

export function InvestorSection({ profile, flash }: { profile: ProfileT; flash: (m: string) => void }) {
  const opts = useQuery({ queryKey: profileKeys.options, queryFn: getOptions });
  if (opts.isLoading) return <Spinner label="Loading investor profile…" />;
  if (opts.isError || !opts.data) return <ErrorNotice error={opts.error} />;
  return <InvestorBody profile={profile} options={opts.data} flash={flash} />;
}

function InvestorBody({
  profile,
  options,
  flash,
}: {
  profile: ProfileT;
  options: OptionsT;
  flash: (m: string) => void;
}) {
  const inv = profile.investor;
  const def = options.profiles.find((p) => p.key === inv.profile);
  const own = inv.emergency_reserve_source === 'USER';
  const customAlloc = options.allocation_source === 'CUSTOM';
  return (
    <>
      <div className="pf-title">
        <h2>Investor profile</h2>
        <Badge tone="neutral">optional · starts Moderate</Badge>
      </div>
      <section className="card" aria-label="Your profile">
        <div className="pf-cap">Your profile</div>
        <div style={{ margin: '6px 0 2px', fontSize: '1.15rem', fontWeight: 800 }}>
          {def?.display_name ?? titleCase(inv.profile)}{' '}
          <span style={{ fontWeight: 500, color: '#9CA3AF', fontSize: '0.9rem' }}>
            ({SOURCE_NOTE[inv.source] ?? ''})
          </span>{' '}
          {inv.above_cap && inv.above_cap_acknowledged && <Badge tone="warning">above your quiz result</Badge>}
        </div>
        <div style={{ fontSize: '0.85rem', color: '#4B5563', marginBottom: 10 }}>{def?.description}</div>
        <div className="pf-cap" style={{ marginBottom: 2 }}>
          Target allocation · {customAlloc ? 'your own allocation' : 'profile default'}
        </div>
        <AllocationBars bands={options.effective_allocation} />
      </section>
      <Reserve profile={profile} options={options} own={own} flash={flash} />
      <Quiz options={options} flash={flash} />
      <Pick profile={profile} options={options} flash={flash} />
      <CustomAllocation options={options} flash={flash} />
      <Limits profile={profile} options={options} flash={flash} />
      <Goals flash={flash} />
      <p className="muted" style={{ fontSize: '0.8rem' }}>
        APEX is an educational tool, not investment advice. Profiles, targets and reserves are starting points you can
        change — they do not take into account your full financial situation.
      </p>
    </>
  );
}

function Reserve({
  profile,
  options,
  own,
  flash,
}: {
  profile: ProfileT;
  options: OptionsT;
  own: boolean;
  flash: (m: string) => void;
}) {
  const cur = profile.investor.emergency_reserve_amount ?? options.default_emergency_reserve_amount;
  const [amount, setAmount] = useState(String(cur));
  const set = useInvestorMutation(
    (v: number | null) => api.post('/investor/reserve', { amount: v }),
    (v) =>
      v === null
        ? `Emergency reserve is back to the default (${dollars(options.default_emergency_reserve_amount)}).`
        : `Emergency reserve set to ${dollars(v)}.`,
    flash,
  );
  const n = Number(amount);
  return (
    <div className="pf-inline" role="group" aria-label="Emergency reserve">
      <label className="pf-field">
        Emergency cash reserve — {dollars(cur)} ({own ? 'your amount' : 'default'})
        <input
          type="number"
          min={0}
          step={100}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          title="Cash you want to keep available for emergencies, in dollars. Only cash in taxable and cash accounts counts toward it — money inside a 401(k) or IRA isn't available without penalties or taxes."
        />
      </label>
      <button
        className="btn"
        disabled={set.isPending || amount.trim() === '' || !Number.isFinite(n) || n < 0}
        onClick={() => set.mutate(n)}
      >
        Save reserve
      </button>
      {own && (
        <button className="btn" disabled={set.isPending} onClick={() => set.mutate(null)}>
          Reset to default ({dollars(options.default_emergency_reserve_amount)})
        </button>
      )}
      <ErrorNotice error={set.error} />
    </div>
  );
}

function Quiz({ options, flash }: { options: OptionsT; flash: (m: string) => void }) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const name = (k: string) => options.profiles.find((p) => p.key === k)?.display_name ?? k;
  const take = useInvestorMutation(
    () => api.post<Quiz>('/investor/quiz', { answers }),
    (_v, r) => {
      const q = r as Quiz;
      return (
        `Your answers point to ${name(q.profile)}` +
        (q.preference_profile && q.preference_profile !== q.profile
          ? ' — your time horizon is the limiting factor.'
          : '.')
      );
    },
    flash,
  );
  return (
    <Section title="Take the 3-question quiz" badge={<Badge tone="neutral">optional</Badge>}>
      <p className="muted">
        Skip any question — it counts as the middle answer. The first question sets a ceiling on what your situation can
        handle; the others show your comfort with risk. You get the more careful of the two.
      </p>
      {options.quiz.map((q) => (
        <fieldset className="pf-radio" key={q.id}>
          <legend>{q.text}</legend>
          {q.options.map((o) => (
            <label key={o.key} className="pf-check">
              <input
                type="radio"
                name={`quiz_${q.id}`}
                checked={answers[q.id] === o.key}
                onChange={() => setAnswers((a) => ({ ...a, [q.id]: o.key }))}
              />
              {o.label}
            </label>
          ))}
        </fieldset>
      ))}
      <div>
        <button className="btn primary" disabled={take.isPending} onClick={() => take.mutate(undefined)}>
          Score my answers
        </button>
      </div>
      <ErrorNotice error={take.error} />
    </Section>
  );
}

function Pick({ profile, options, flash }: { profile: ProfileT; options: OptionsT; flash: (m: string) => void }) {
  const inv = profile.investor;
  const [pick, setPick] = useState(inv.profile);
  const [ack, setAck] = useState(false);
  const def = options.profiles.find((p) => p.key === pick);
  const above = !!inv.cap_profile && RISK.indexOf(pick) > RISK.indexOf(inv.cap_profile);
  const capName = options.profiles.find((p) => p.key === inv.cap_profile)?.display_name ?? inv.cap_profile;
  const use = useInvestorMutation(
    () => api.post('/investor/profile', { profile: pick, acknowledge_above_cap: ack }),
    () => `Profile set to ${def?.display_name ?? pick}.`,
    flash,
  );
  return (
    <Section title="Pick a profile" badge={<Badge tone="neutral">skip the quiz</Badge>}>
      <fieldset className="pf-radio" style={{ flexDirection: 'row', gap: 16 }}>
        <legend className="sr-only">Profile</legend>
        {options.profiles.map((p) => (
          <label key={p.key} className="pf-check">
            <input type="radio" name="pick_profile" checked={pick === p.key} onChange={() => setPick(p.key)} />
            {p.display_name}
          </label>
        ))}
      </fieldset>
      <p className="muted">{def?.description}</p>
      {above && (
        <>
          <Alert kind="warning">
            {def?.display_name} is riskier than the {capName} your time horizon suggested.
          </Alert>
          <label className="pf-check">
            <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I understand — use it
            anyway
          </label>
        </>
      )}
      <div>
        <button className="btn" disabled={use.isPending || (above && !ack)} onClick={() => use.mutate(undefined)}>
          Use this profile
        </button>
      </div>
      <ErrorNotice error={use.error} />
    </Section>
  );
}

function CustomAllocation({ options, flash }: { options: OptionsT; flash: (m: string) => void }) {
  const base = options.effective_allocation;
  const init = () =>
    Object.fromEntries(
      CLASSES.map((c) => {
        const b = base.find((x) => x.asset_class === c);
        return [c, { target: String(b?.target ?? 0), min: String(b?.min ?? 0), max: String(b?.max ?? 0) }];
      }),
    );
  const [vals, setVals] = useState<Record<string, { target: string; min: string; max: string }>>(init);
  const total = CLASSES.reduce((s, c) => s + (Number(vals[c]?.target) || 0), 0);
  const save = useInvestorMutation(
    () => {
      const bands: Record<string, { target: number; min: number; max: number }> = {};
      for (const c of CLASSES) {
        const v = vals[c];
        if (v && (Number(v.target) || Number(v.max)))
          bands[c] = { target: Number(v.target) || 0, min: Number(v.min) || 0, max: Number(v.max) || 0 };
      }
      return api.put('/investor/allocation', { bands });
    },
    () => 'Custom allocation saved.',
    flash,
  );
  const clear = useInvestorMutation(
    () => api.delete('/investor/allocation'),
    () => "Back to the profile's target allocation.",
    flash,
  );
  const set = (c: string, k: 'target' | 'min' | 'max', v: string) =>
    setVals((o) => ({ ...o, [c]: { ...(o[c] ?? { target: '0', min: '0', max: '0' }), [k]: v } }));
  return (
    <Section title="Custom target allocation" badge={<Badge tone="neutral">optional</Badge>}>
      <p className="muted">
        Replace the profile&apos;s targets with your own. Targets must add up to 100%, and each band must contain its
        target.
      </p>
      <div className="pf-alloc">
        <strong>Asset class</strong>
        <strong>Target %</strong>
        <strong>Min %</strong>
        <strong>Max %</strong>
        {CLASSES.map((c) => (
          <div key={c} style={{ display: 'contents' }}>
            <span>{CLASS_LABELS[c]}</span>
            {(['target', 'min', 'max'] as const).map((k) => (
              <input
                key={k}
                type="number"
                min={0}
                max={100}
                step={1}
                aria-label={`${CLASS_LABELS[c]} ${k}`}
                value={vals[c]?.[k] ?? '0'}
                onChange={(e) => set(c, k, e.target.value)}
              />
            ))}
          </div>
        ))}
      </div>
      <p className="muted">Targets add up to {Number(total.toFixed(6))}%.</p>
      <div className="pf-inline">
        <button className="btn primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
          Save my allocation
        </button>
        {options.allocation_source === 'CUSTOM' && (
          <button className="btn" disabled={clear.isPending} onClick={() => clear.mutate(undefined)}>
            Use profile default
          </button>
        )}
      </div>
      <ErrorNotice error={save.error ?? clear.error} />
    </Section>
  );
}

function Limits({ profile, options, flash }: { profile: ProfileT; options: OptionsT; flash: (m: string) => void }) {
  const ps = options.profiles.find((p) => p.key === profile.investor.profile);
  const [choice, setChoice] = useState<'profile' | 'custom'>(profile.limits_source === 'custom' ? 'custom' : 'profile');
  const g = (v: number) => `${Number(v.toFixed(6))}%`;
  const rows: [string, number | undefined, number][] = [
    ['Max sector', ps?.max_sector_pct, profile.max_sector_pct],
    ['Max issuer', ps?.max_issuer_pct, profile.max_issuer_pct],
    ['Max position', ps?.max_position_pct, profile.max_post_trade_position_pct * 100],
    ['Max share of new cash per candidate', ps?.max_candidate_pct_of_cash, profile.max_per_candidate_pct_of_cash * 100],
  ];
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: async () => {
      // The row version this page loaded: a stale page gets a 412 ("changed since you loaded it"), never a silent overwrite.
      const version =
        qc.getQueryData<OptionsT>(profileKeys.options)?.profile_version ?? (await getOptions()).profile_version;
      return api.patch('/profile', { limits_source: choice }, { version });
    },
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: profileKeys.profile }),
        qc.invalidateQueries({ queryKey: profileKeys.options }),
      ]);
      flash('Limits source updated.');
    },
  });
  return (
    <Section title="Concentration limits" badge={<Badge tone="neutral">{`using ${profile.limits_source}`}</Badge>}>
      <table className="table">
        <thead>
          <tr>
            <th>Limit</th>
            <th>{ps?.display_name} profile</th>
            <th>Your own numbers</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([n, p, c]) => (
            <tr key={n}>
              <td>{n}</td>
              <td>{p === undefined ? '—' : g(p)}</td>
              <td>{g(c)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <fieldset className="pf-radio" style={{ flexDirection: 'row', gap: 16 }}>
        <legend className="sr-only">Use</legend>
        <label className="pf-check">
          <input
            type="radio"
            name="limits_source"
            checked={choice === 'profile'}
            onChange={() => setChoice('profile')}
          />{' '}
          My profile&apos;s limits
        </label>
        <label className="pf-check">
          <input type="radio" name="limits_source" checked={choice === 'custom'} onChange={() => setChoice('custom')} />{' '}
          My own numbers
        </label>
      </fieldset>
      <div>
        <button className="btn" disabled={save.isPending} onClick={() => save.mutate()}>
          Save limits source
        </button>
      </div>
      <ErrorNotice error={save.error} />
    </Section>
  );
}

function Goals({ flash }: { flash: (m: string) => void }) {
  const goals = useQuery({ queryKey: profileKeys.goals, queryFn: () => api.get<GoalT[]>('/goals') });
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: profileKeys.goals });
  const [gtype, setGtype] = useState<(typeof GOAL_TYPES)[number]>('EDUCATION');
  const [name, setName] = useState('');
  const [amt, setAmt] = useState('');
  const [by, setBy] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const add = useMutation({
    mutationFn: () =>
      api.post<GoalT>('/goals', {
        goal_type: gtype,
        name: name.trim(),
        target_amount: Number(amt) || null,
        target_date: by || null,
      }),
    onSuccess: () => {
      setName('');
      setAmt('');
      setBy('');
      return refresh();
    },
  });
  const done = useMutation({
    mutationFn: (g: GoalT) => api.patch<GoalT>(`/goals/${g.id}`, { status: 'DONE' }, { version: g.version }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (g: GoalT) => api.delete(`/goals/${g.id}`, { version: g.version }),
    onSuccess: async () => {
      await refresh();
      flash('Goal removed.');
    },
  });
  const rows = goals.data ?? [];
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setProblem('Enter a goal name.');
    setProblem(null);
    add.mutate();
  }
  return (
    <Section title="Goals" badge={<Badge tone="neutral">{rows.length ? `${rows.length} saved` : 'optional'}</Badge>}>
      <p className="muted">Optional notes about what the money is for. Nothing depends on them yet.</p>
      {goals.isLoading ? (
        <Spinner />
      ) : goals.isError ? (
        <ErrorNotice error={goals.error} />
      ) : rows.length === 0 ? (
        <p className="muted">No goals yet.</p>
      ) : null}
      {rows.map((g) => (
        <div className="pf-row" key={g.id}>
          <span>
            <strong>{g.name}</strong> · {titleCase(g.goal_type)}
            {g.target_amount ? ` · ${dollars(g.target_amount)}` : ''}
            {g.target_date ? ` · by ${g.target_date}` : ''}
            {g.status === 'DONE' ? ' · done' : ''}
          </span>
          <span className="pf-inline">
            {g.status === 'ACTIVE' && (
              <button className="btn small" disabled={done.isPending} onClick={() => done.mutate(g)}>
                Done
              </button>
            )}
            <ConfirmButton
              label="Remove"
              question={`Remove ${g.name}?`}
              confirmLabel="Yes, remove"
              disabled={remove.isPending}
              onConfirm={() => remove.mutate(g)}
            />
          </span>
        </div>
      ))}
      <ErrorNotice error={done.error ?? remove.error ?? add.error} />
      {problem && <Alert>{problem}</Alert>}
      <form className="pf-grid c4" onSubmit={submit} aria-label="Add goal">
        <label className="pf-field">
          Type
          <select value={gtype} onChange={(e) => setGtype(e.target.value as (typeof GOAL_TYPES)[number])}>
            {GOAL_TYPES.map((t) => (
              <option key={t} value={t}>
                {titleCase(t)}
              </option>
            ))}
          </select>
        </label>
        <label className="pf-field">
          Name
          <input
            value={name}
            maxLength={120}
            placeholder="e.g. House down payment"
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="pf-field">
          Target ($, optional)
          <input type="number" min={0} step={1000} value={amt} onChange={(e) => setAmt(e.target.value)} />
        </label>
        <label className="pf-field">
          By (optional)
          <input type="date" value={by} onChange={(e) => setBy(e.target.value)} />
        </label>
        <div>
          <button type="submit" className="btn" disabled={add.isPending}>
            Add goal
          </button>
        </div>
      </form>
    </Section>
  );
}
