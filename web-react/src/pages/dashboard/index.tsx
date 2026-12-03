import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { Icon } from '@/components/Icon';
import { ErrorNotice, PageHeader } from '@/components/ui';
import { money } from '@/lib/format';
import './dashboard.css';
import { accuracyTone, brierTone, fmtVal, freshness, pct2, PAGE_LINK, type Tone } from './format';

type S = components['schemas'];
type Dash = S['DashboardResponse'];
type Queue = S['QueueResponse'];
type Macro = S['MacroResponse'];
type Opps = S['OpportunitiesResponse'];
type Health = S['HealthCardResponse'];
type QueueItem = S['QueueItem'];

const get =
  <T,>(path: string) =>
  () =>
    api.get<T>(path);
const STALE = 60_000;

function Loading({ what }: { what: string }) {
  return (
    <p className="muted" role="status">
      Loading {what}…
    </p>
  );
}

function Dot({ tone }: { tone: Tone }) {
  return <span className={`dot tone-${tone}`} aria-hidden="true" />;
}

function PageLink({ page }: { page: string }) {
  const l = PAGE_LINK[page];
  return l ? <Link to={l.to}>→ {l.label}</Link> : null;
}

// ── Command strip ───────────────────────────────────────────────────────────

function Tile({ label, value, tone, sub }: { label: string; value: React.ReactNode; tone?: Tone; sub?: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className={`tile-value${tone ? ` tone-${tone}` : ''}`}>{value}</div>
      {sub && <div className="tile-sub">{sub}</div>}
    </div>
  );
}

function CommandStrip({
  d,
  q,
  macro,
  nDiscovery,
}: {
  d: Dash;
  q: Queue | undefined;
  macro: Macro | undefined;
  nDiscovery: number;
}) {
  const queue = q?.queue ?? [];
  const nCritical = queue.filter((i) => i.priority === 'critical').length;
  const nWatch = queue.filter((i) => i.priority === 'watch').length;
  const run = d.last_run;
  const runTone: Tone = run?.status === 'completed' ? 'success' : run?.status === 'error' ? 'danger' : 'warning';
  const runIcon = run?.status === 'completed' ? 'check_circle' : run?.status === 'error' ? 'cancel' : 'hourglass_empty';
  const regime = macro?.regime ?? '—';
  const regimeTone: Tone =
    regime === 'HIGH VOL' || regime === 'INVERTED' ? 'danger' : regime === 'RISK-ON' ? 'success' : 'warning';
  const reviewTone: Tone = nCritical > 0 ? 'danger' : nWatch > 0 ? 'warning' : 'success';
  const reviewSub = (nCritical ? `${nCritical} critical` : '') + (nWatch ? `, ${nWatch} watch` : '');
  const upr = d.unreal_pct;
  const uprTone: Tone = (upr ?? 0) >= 0 ? 'success' : 'danger';
  return (
    <div className="strip" aria-label="Command strip">
      <Tile
        label="Imported securities value"
        value={fmtVal(d.total_value)}
        sub={`${d.n_positions - d.n_unvalued} of ${d.n_positions} positions valued · cash excluded${d.price_as_of ? ` · prices as of ${d.price_as_of}` : ''}`}
      />
      <Tile
        label="Unrealized P&L"
        value={pct2(upr, true)}
        tone={uprTone}
        sub={d.total_cost ? `vs ${money(d.total_cost)} cost` : ''}
      />
      <Tile
        label="Review Queue"
        value={`${nCritical + nWatch} items`}
        tone={reviewTone}
        sub={reviewSub || 'nothing urgent'}
      />
      <Tile
        label="New Discoveries"
        value={String(nDiscovery)}
        tone={nDiscovery > 0 ? 'purple' : 'neutral'}
        sub={nDiscovery > 0 ? `${nDiscovery} BUY/STRONG_BUY` : 'none today'}
      />
      <Tile label="Regime" value={regime} tone={regimeTone} sub={macro?.vix ? `VIX ${macro.vix.toFixed(2)}` : ''} />
      <Tile
        label="Last Run"
        value={
          run ? (
            <>
              <Icon name={runIcon} size={13} />
              {(run.started_at ?? '').slice(0, 16).replace('T', ' ')}
            </>
          ) : (
            '—'
          )
        }
        tone={runTone}
        sub={run?.job_type ? run.job_type.charAt(0).toUpperCase() + run.job_type.slice(1) : ''}
      />
    </div>
  );
}

// ── What Fired ──────────────────────────────────────────────────────────────

function Fired({ q }: { q: Queue }) {
  if (q.fired.length === 0) return null;
  return (
    <details className="card section" open>
      <summary>
        <Icon name="bolt" size={16} /> What Fired
        <span className="badge-note">{q.fired.length} item(s), ranked by urgency</span>
      </summary>
      <div>
        {q.fired.map((f, i) => (
          <div className="fired-row" key={`${f.ticker}-${i}`}>
            <Dot tone={f.tone} />
            <span className="tk">{f.ticker_label ?? f.ticker ?? '—'}</span>
            <span className="tt">{f.title}</span>
            <PageLink page={f.action_page} />
          </div>
        ))}
      </div>
    </details>
  );
}

// ── Portfolio health card ───────────────────────────────────────────────────

const HEALTH_LABEL: Record<string, string> = { ACTION: 'Action', WATCH: 'Watch', UNKNOWN: 'Unknown', GOOD: 'Good' };
const HEALTH_TONE: Record<string, Tone> = { ACTION: 'danger', WATCH: 'warning', UNKNOWN: 'neutral', GOOD: 'success' };
const HEALTH_EXPLAIN: Record<string, string> = {
  ACTION: 'over a limit or far outside a band',
  WATCH: 'close to a limit or outside a band',
  UNKNOWN: 'not enough data to judge — never counted as good',
  GOOD: 'inside your limits',
};

function HealthCard() {
  const h = useQuery({ queryKey: ['health-card'], queryFn: get<Health>('/health-card'), staleTime: STALE });
  if (h.isLoading) return <Loading what="portfolio health" />;
  if (h.isError) return null; // the home page must load even if the checkup cannot (same as the Streamlit card)
  const hh = h.data?.scopes.find((s) => s.scope === 'household') ?? h.data?.scopes[0];
  if (!hh) return null;
  const counts = hh.counts ?? {};
  const top = (hh.checks ?? []).filter((c) => c.status === 'ACTION').slice(0, 3);
  const nA = counts['ACTION'] ?? 0;
  const nW = counts['WATCH'] ?? 0;
  return (
    <details className="card section" open>
      <summary>
        <Icon name="monitor_heart" size={16} /> Portfolio Health
        <span className="badge-note">
          {nA} action · {nW} watch
        </span>
      </summary>
      <div style={{ marginBottom: 8 }}>
        {['ACTION', 'WATCH', 'UNKNOWN', 'GOOD'].map((s) => {
          const n = counts[s] ?? 0;
          return (
            <span
              key={s}
              className={`health-chip${n ? ` tone-${HEALTH_TONE[s]}` : ''}`}
              style={{ background: n ? undefined : 'var(--neutral-light)', color: n ? undefined : 'var(--text-muted)' }}
              title={HEALTH_EXPLAIN[s]}
            >
              {n} {HEALTH_LABEL[s]}
            </span>
          );
        })}
      </div>
      {top.map((c) => (
        <div className="check" key={c.key}>
          <div className="t">{c.title}</div>
          <div className="s">{c.summary}</div>
        </div>
      ))}
      {top.length === 0 && (
        <p className="muted">
          {(counts['UNKNOWN'] ?? 0) === 0
            ? 'Nothing needs action right now.'
            : 'Nothing needs action, but some checks have too little data to judge.'}
        </p>
      )}
      <div style={{ fontSize: '0.78rem', marginTop: 6 }}>
        <Link to="/portfolio">→ Full checkup</Link>
      </div>
    </details>
  );
}

// ── Attention queue ─────────────────────────────────────────────────────────

const GROUP_STYLE: Record<string, { tone: Tone; label: string }> = {
  critical: { tone: 'danger', label: 'CRITICAL' },
  watch: { tone: 'warning', label: 'WATCH' },
  opportunity: { tone: 'success', label: 'PORTFOLIO · ADD SIGNAL' },
  discovery: { tone: 'purple', label: 'NEW OPPORTUNITIES · TRENDING' },
};

type DisplayItem = Pick<QueueItem, 'ticker_label' | 'title' | 'why' | 'action_page' | 'requires_action'> & {
  key: string;
};

function QueueGroup({ kind, items, openFirstOnly }: { kind: string; items: DisplayItem[]; openFirstOnly?: boolean }) {
  const st = GROUP_STYLE[kind] as { tone: Tone; label: string };
  return (
    <>
      <div className={`qgroup tone-${st.tone}`}>
        <Dot tone={st.tone} /> {st.label} ({items.length})
      </div>
      {items.map((it, idx) => (
        <details className="qitem" key={it.key} open={openFirstOnly ? idx === 0 : kind === 'critical'}>
          <summary>
            {it.ticker_label ? `[${it.ticker_label}] ` : ''}
            {it.title}
          </summary>
          <div className="qbody">
            <div>{it.why}</div>
            <div className="qsee">
              <span>See: </span>
              <PageLink page={it.action_page} />
            </div>
          </div>
        </details>
      ))}
    </>
  );
}

function AttentionQueue({ q, opps }: { q: Queue; opps: Opps | undefined }) {
  const discovery: DisplayItem[] = (opps?.items ?? [])
    .filter((o) => o.call === 'BUY')
    .map((o) => ({
      key: `disc-${o.ticker}`,
      ticker_label: o.ticker,
      title: `Opportunity Engine BUY — score ${o.opportunity_score !== null && o.opportunity_score !== undefined ? o.opportunity_score.toFixed(2) : '?'}/100`,
      why: o.why || 'Discovered via trending analysis — not in current portfolio.',
      action_page: 'opportunity_engine',
      requires_action: true,
    }));
  const all = [...q.queue, ...discovery];
  const toItem = (i: QueueItem, n: number): DisplayItem => ({ ...i, key: `${i.priority}-${n}` });
  const by = (p: string) => q.queue.map(toItem).filter((_, n) => q.queue[n]?.priority === p);
  const nAction = all.filter((i) => i.requires_action).length;
  const nFyi = all.length - nAction;
  const portfolioGroups = ['critical', 'watch', 'opportunity'].filter((p) => by(p).length > 0);
  return (
    <details className="card section" open>
      <summary>
        <Icon name="notifications" size={16} /> Today&apos;s Attention Queue{' '}
        <span className="badge-note">ranked by urgency</span>
      </summary>
      {all.length === 0 ? (
        <p className="alert success" role="status">
          Nothing requires attention today.
        </p>
      ) : (
        <>
          <div style={{ fontSize: '0.8rem', fontWeight: 600, marginBottom: 14 }}>
            {nAction} item{nAction !== 1 ? 's' : ''} need a decision, {nFyi} {nFyi !== 1 ? 'are' : 'is'} FYI
          </div>
          <div className="qhead">
            <Icon name="work" size={14} /> YOUR PORTFOLIO
          </div>
          {portfolioGroups.map((p) => (
            <QueueGroup key={p} kind={p} items={by(p)} />
          ))}
          {portfolioGroups.length === 0 && <div className="qmuted">No portfolio alerts today.</div>}
          <div className="qhead purple" style={{ marginTop: 20 }}>
            <Icon name="auto_awesome" size={14} /> NEW INVESTMENT OPPORTUNITIES
          </div>
          {discovery.length > 0 ? (
            <QueueGroup kind="discovery" items={discovery} openFirstOnly />
          ) : (
            <div className="qmuted">
              No trending opportunity signals today. The pipeline discovers new tickers during morning and intraday
              batch runs.
            </div>
          )}
        </>
      )}
    </details>
  );
}

// ── Right-hand column ───────────────────────────────────────────────────────

function SystemHealth({ d }: { d: Dash }) {
  const v5 = (d.validation ?? []).find((v) => v.horizon_days === 5);
  const acc = v5?.directional_accuracy;
  return (
    <div className="panel">
      <h3>System Health</h3>
      {acc !== null && acc !== undefined ? (
        <div className="health-vals">
          <div>
            <div className={`v tone-${accuracyTone(acc * 100)}`}>{pct2(acc * 100)}</div>
            <div className="l">5d accuracy</div>
          </div>
          <div>
            <div className={`v tone-${brierTone(v5?.brier_score ?? 1)}`}>
              {v5?.brier_score !== null && v5?.brier_score !== undefined ? v5.brier_score.toFixed(2) : '—'}
            </div>
            <div className="l">Brier</div>
          </div>
          <div>
            <div className="v">{v5?.num_predictions ?? 0}</div>
            <div className="l">Evaluated</div>
          </div>
        </div>
      ) : (
        <div className="muted" style={{ fontSize: '0.8rem' }}>
          No validation data yet.
        </div>
      )}
      <div style={{ fontSize: '0.72rem', marginTop: 8 }}>
        <Link to="/validation">→ Full validation report</Link>
      </div>
    </div>
  );
}

function TrendingPanel({ opps }: { opps: { data?: Opps; isLoading: boolean; isError: boolean; error: unknown } }) {
  const items = (opps.data?.items ?? []).slice(0, 5);
  if (opps.isLoading)
    return (
      <div className="panel purple">
        <h3>New Opportunities · Trending</h3>
        <Loading what="opportunities" />
      </div>
    );
  if (opps.isError)
    return (
      <div className="panel purple">
        <h3>New Opportunities · Trending</h3>
        <ErrorNotice error={opps.error} />
      </div>
    );
  if (items.length === 0) {
    return (
      <div className="panel purple dashed">
        <h3>
          <Icon name="auto_awesome" size={13} /> New Opportunities · Trending
        </h3>
        <div className="muted" style={{ fontSize: '0.8rem' }}>
          No trending signals yet today. Discoveries are added during morning &amp; intraday pipeline runs.
        </div>
      </div>
    );
  }
  return (
    <div className="panel purple">
      <h3>
        <Icon name="auto_awesome" size={13} /> New Opportunities · Trending
      </h3>
      {items.map((o) => {
        const tone: Tone = o.call === 'BUY' ? 'success' : 'warning';
        return (
          <div className="opp-row" key={o.ticker}>
            <div>
              <span style={{ fontSize: '0.82rem', fontWeight: 700 }}>{o.ticker}</span>
              <span className={`tone-${tone}`} style={{ fontSize: '0.72rem', fontWeight: 600, marginLeft: 6 }}>
                {o.call ?? ''}
              </span>
              <div className="sub">
                {o.composite_score !== null && o.composite_score !== undefined
                  ? `APEX ${o.composite_score.toFixed(2)}`
                  : ''}
              </div>
            </div>
            <span className={`tone-${tone}`} style={{ fontSize: '0.88rem', fontWeight: 800 }}>
              {o.opportunity_score !== null && o.opportunity_score !== undefined ? o.opportunity_score.toFixed(2) : '?'}
              <span className="muted" style={{ fontSize: '0.65rem' }}>
                /100
              </span>
            </span>
          </div>
        );
      })}
      <div className="muted" style={{ fontSize: '0.72rem', marginTop: 8 }}>
        <Link to="/opportunities">→ Full ranking on Opportunity Engine</Link>
      </div>
    </div>
  );
}

function Freshness({ d, syncDate }: { d: Dash; syncDate: string | null | undefined }) {
  const rows: [string, string | null | undefined, number][] = [
    ['News', d.news_latest, 1],
    ['Research', d.research_latest, 3],
    ['Fundamentals', d.fundamentals_latest, 7],
    ['Holdings', syncDate, 7],
  ];
  return (
    <div className="panel">
      <h3>Data Freshness</h3>
      {rows.map(([label, date, warn]) => {
        const f = freshness(date, warn);
        const icon = f.tone === 'success' ? 'check_circle' : f.tone === 'warning' ? 'warning' : 'cancel';
        return (
          <div className="fresh-row" key={label}>
            <span className={`n`}>
              <span className={`tone-${f.tone}`}>
                <Icon name={icon} size={13} />
              </span>{' '}
              {label}
            </span>
            <span className={`v tone-${f.tone}`}>{f.text}</span>
          </div>
        );
      })}
    </div>
  );
}

function MacroPanel({ macro }: { macro: { data?: Macro; isLoading: boolean; isError: boolean; error: unknown } }) {
  const m = macro.data;
  const regime = m?.regime ?? '—';
  const regimeTone: Tone =
    regime === 'HIGH VOL' || regime === 'INVERTED' ? 'danger' : regime === 'RISK-ON' ? 'success' : 'warning';
  const spr = m?.spread;
  const cpi = m?.cpi ?? 0;
  const cpiTone: Tone = cpi > 3.5 ? 'danger' : cpi > 2.5 ? 'warning' : 'success';
  return (
    <div className="panel">
      <h3>
        Macro Context · Regime: <span className={`tone-${regimeTone}`}>{regime}</span>
      </h3>
      {macro.isLoading ? (
        <Loading what="macro data" />
      ) : macro.isError ? (
        <ErrorNotice error={macro.error} />
      ) : (
        <div className="macro">
          <div className="k">10Y–2Y Spread</div>
          <div className={`v tone-${spr !== null && spr !== undefined && spr < 0 ? 'danger' : 'success'}`}>
            {pct2(spr, true)}
          </div>
          <div className="k">Fed Funds</div>
          <div className="v">{pct2(m?.ff)}</div>
          <div className="k">CPI YoY</div>
          <div className={`v tone-${cpiTone}`}>{pct2(m?.cpi)}</div>
          <div className="k">HY Spread</div>
          <div className={`v${(m?.hy ?? 0) > 450 ? ' tone-danger' : ''}`}>
            {m?.hy !== null && m?.hy !== undefined ? `${m.hy.toFixed(2)}bps` : '—'}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Page ────────────────────────────────────────────────────────────────────

export default function Page() {
  const dash = useQuery({ queryKey: ['dashboard'], queryFn: get<Dash>('/dashboard'), staleTime: STALE });
  const queue = useQuery({ queryKey: ['dashboard-queue'], queryFn: get<Queue>('/dashboard/queue'), staleTime: STALE });
  const macro = useQuery({
    queryKey: ['dashboard-macro'],
    queryFn: get<Macro>('/dashboard/macro'),
    staleTime: 600_000,
  });
  const opps = useQuery({
    queryKey: ['opportunities', 8],
    queryFn: () => api.get<Opps>('/opportunities', { query: { top_n: 8 } }),
    staleTime: 300_000,
  });
  const nDiscovery = (opps.data?.items ?? []).filter((o) => o.call === 'BUY').length;
  const header = <PageHeader title="Today" subtitle="Your daily command center" />;

  if (dash.isLoading) {
    return (
      <div className="today">
        {header}
        <Loading what="your dashboard" />
      </div>
    );
  }
  if (dash.isError || !dash.data) {
    return (
      <div className="today">
        {header}
        <ErrorNotice error={dash.error} />
      </div>
    );
  }
  const d = dash.data;
  return (
    <div className="today">
      {header}
      {d.no_data && <p className="alert warning">Database not found. Run `python main.py --daily` to initialise it.</p>}
      <CommandStrip d={d} q={queue.data} macro={macro.data} nDiscovery={nDiscovery} />
      {queue.isError && <ErrorNotice error={queue.error} />}
      {queue.data && <Fired q={queue.data} />}
      <HealthCard />
      <div className="layout">
        <div>
          {queue.isLoading && <Loading what="the attention queue" />}
          {queue.data && <AttentionQueue q={queue.data} opps={opps.data} />}
        </div>
        <aside className="side" aria-label="Health, Opportunities and Macro">
          <SystemHealth d={d} />
          <TrendingPanel opps={opps} />
          <Freshness d={d} syncDate={d.imported_at ? d.imported_at.slice(0, 10) : queue.data?.sync_date} />
          <MacroPanel macro={macro} />
        </aside>
      </div>
    </div>
  );
}
