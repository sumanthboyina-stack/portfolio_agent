import { useState } from 'react';
import { Navigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthProvider';
import { BrandMark } from '@/components/BrandMark';
import { Icon } from '@/components/Icon';
import { RegisterDialog } from './RegisterDialog';

/** next must be a relative path starting with exactly one "/" (the API re-checks; this only avoids sending a hopeless value). */
export function safeNext(raw: string | null): string {
  return raw && raw.startsWith('/') && !raw.startsWith('//') && !raw.startsWith('/\\') && raw.length <= 500 ? raw : '/';
}

// One message per failure class, same as web/auth.py: never says WHY a sign-in was refused.
const ERRORS: Record<string, string> = {
  not_invited: "Your account isn't invited. Ask the admin.",
  signin_failed: "Sign-in didn't complete. Please try again.",
};

const FEATURES: { icon: string; title: string; desc: string }[] = [
  {
    icon: 'insights',
    title: 'Multi-signal scoring',
    desc: 'Market data, valuation, macro conditions, and news are each weighed independently, then blended into one call.',
  },
  {
    icon: 'trending_up',
    title: 'Horizon-aware weighting',
    desc: 'Signal weights shift across 5, 21, 63, and 250-day horizons instead of one static blend.',
  },
  {
    icon: 'bar_chart',
    title: 'Risk-aware sizing',
    desc: 'Allocations respect your sector, issuer, and position-size limits automatically.',
  },
  {
    icon: 'shield',
    title: 'Pre-trade clearance',
    desc: 'Every recommendation is checked against your restricted list before it reaches you.',
  },
  {
    icon: 'smart_toy',
    title: 'Ask APEX anything',
    desc: 'Get a plain-language read on any ticker or your whole portfolio, grounded in the same scoring pipeline — not a generic chatbot.',
  },
  {
    icon: 'track_changes',
    title: 'Tracked accuracy',
    desc: 'Every prediction is scored against what actually happened — rolling accuracy and calibration are visible, not just claimed.',
  },
];

function Preview({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="preview" aria-hidden="true">
      <div className="chrome">
        <span />
        <span />
        <span />
      </div>
      <div className="body">
        <div className="title">{title}</div>
        {children}
      </div>
    </div>
  );
}

export function Login() {
  const { user, isLoading } = useAuth();
  const [params] = useSearchParams();
  const [open, setOpen] = useState(false);
  const next = safeNext(params.get('next'));
  const error = ERRORS[params.get('error') ?? ''];
  if (!isLoading && user) return <Navigate to={next} replace />;
  return (
    <div className="landing">
      <div className="landing-inner">
        <header className="landing-bar">
          <BrandMark />
          <span className="name">APEX</span>
        </header>
        <section className="hero">
          <span className="badge">One conviction score, built from many signals</span>
          <h1>
            Portfolio intelligence that reasons
            <br />
            deeper than one model.
          </h1>
          <p className="lead">
            APEX scores every position across market data, valuation, macro conditions, and news — then blends them into
            one composite call per time horizon, checks it against your risk limits, and clears it against your
            restricted list before it ever reaches you.
          </p>
          {error && (
            <p className="alert error" role="alert" style={{ maxWidth: 420, margin: '18px auto 0' }}>
              {error}
            </p>
          )}
          <div className="cta">
            {/* A full-page navigation: the API runs the OIDC redirect (BFF); the SPA never handles a token. */}
            <a className="btn primary" href={`/api/v1/auth/login?next=${encodeURIComponent(next)}`}>
              Sign in
            </a>
            <button className="btn" onClick={() => setOpen(true)}>
              First time user? Register
            </button>
          </div>
          <p className="fine">Private workspace — access is by invitation only</p>
          <details
            className="fine"
            style={{ maxWidth: 560, margin: '14px auto 0', textAlign: 'left' }}
            data-testid="data-handling"
          >
            <summary style={{ cursor: 'pointer', textAlign: 'center' }}>How your data is handled</summary>
            <ul style={{ margin: '10px 0 0', paddingLeft: 18, lineHeight: 1.6 }}>
              <li>
                Your holdings, accounts and settings are stored on a server run by the administrator, who has technical
                access to that server. Other members cannot see your data.
              </li>
              <li>
                AI features (chat, news analysis, statement import) send some of your data to third-party AI model
                providers: your questions, tickers, positions and the figures a chat answer needs. Uploaded statements
                are stripped of SSNs, emails, phone numbers, addresses, names and full account numbers first, and the
                file name is never sent.
              </li>
              <li>Account numbers are shown masked (last four digits) everywhere in the app.</li>
              <li>Forecasts are research output, not investment advice.</li>
            </ul>
          </details>
        </section>

        <section className="previews" aria-label="Product previews">
          <Preview title="Today's Priorities">
            <div className="row" style={{ background: '#FEF2F2' }}>
              <span style={{ color: '#991B1B' }}>NVDA — sector concentration &gt;25%</span>
              <span style={{ color: '#B91C1C' }}>TRIM</span>
            </div>
            <div className="row" style={{ background: '#ECFDF5' }}>
              <span style={{ color: '#065F46' }}>MSFT — high conviction</span>
              <span style={{ color: '#047857' }}>BUY</span>
            </div>
            <div className="row" style={{ background: '#F9FAFB' }}>
              <span style={{ color: '#374151' }}>New cash available</span>
              <span style={{ color: 'var(--primary)' }}>$4,200</span>
            </div>
          </Preview>
          <Preview title="Pre-Trade Clearance">
            <div className="row" style={{ border: '1px solid var(--border)' }}>
              <span style={{ color: '#374151' }}>TSLA — restricted list check</span>
              <span style={{ color: '#047857' }}>CLEARED</span>
            </div>
            <div
              style={{
                fontSize: 11,
                fontWeight: 700,
                color: 'var(--text-muted)',
                textTransform: 'uppercase',
                letterSpacing: '0.04em',
              }}
            >
              Sector concentration
            </div>
            <div style={{ height: 8, borderRadius: 999, background: '#F3F4F6', overflow: 'hidden' }}>
              <div style={{ width: '62%', height: '100%', background: 'var(--primary)' }} />
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
              Technology 62% of portfolio — 12pt below your limit
            </div>
          </Preview>
          <Preview title="Predictions — AAPL">
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(4,1fr)',
                gap: 8,
                fontSize: 10,
                fontWeight: 700,
                color: 'var(--text-muted)',
              }}
            >
              <span>5D</span>
              <span>21D</span>
              <span>63D</span>
              <span>250D</span>
            </div>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(4,1fr)',
                gap: 8,
                textAlign: 'center',
                fontSize: 12,
                fontWeight: 700,
              }}
            >
              <div style={{ padding: '10px 0', background: '#F3F4F6', borderRadius: 8, color: '#6B7280' }}>HOLD</div>
              <div style={{ padding: '10px 0', background: '#ECFDF5', borderRadius: 8, color: '#047857' }}>BUY</div>
              <div style={{ padding: '10px 0', background: '#ECFDF5', borderRadius: 8, color: '#047857' }}>BUY</div>
              <div
                style={{
                  padding: '10px 0',
                  background: 'var(--primary-light)',
                  borderRadius: 8,
                  color: 'var(--primary)',
                }}
              >
                STRONG BUY
              </div>
            </div>
            <div style={{ fontSize: 11, lineHeight: 1.5, color: 'var(--text-secondary)' }}>
              One blended score per horizon — confidence rises when independent signals agree, not from one static
              weight.
            </div>
          </Preview>
          <Preview title="Today's Opportunities">
            <div className="row" style={{ background: '#F9FAFB', gap: 10 }}>
              <span style={{ color: '#94A3B8', fontWeight: 800 }}>#1</span>
              <span style={{ flex: 1, fontWeight: 700 }}>AAPL</span>
              <span style={{ color: '#047857', background: '#ECFDF5', padding: '3px 8px', borderRadius: 6 }}>BUY</span>
            </div>
            <div className="row" style={{ background: '#F9FAFB', gap: 10 }}>
              <span style={{ color: '#94A3B8', fontWeight: 800 }}>#2</span>
              <span style={{ flex: 1, fontWeight: 700 }}>XOM</span>
              <span
                style={{
                  color: 'var(--warning)',
                  background: 'var(--warning-light)',
                  padding: '3px 8px',
                  borderRadius: 6,
                }}
              >
                WATCH
              </span>
            </div>
            <div style={{ fontSize: 11, lineHeight: 1.5, color: 'var(--text-secondary)' }}>
              Ranked against your actual holdings — correlation and concentration fit, not just what&apos;s trending
              today.
            </div>
          </Preview>
        </section>

        <section className="features" aria-label="Features">
          {FEATURES.map((f) => (
            <div className="feature" key={f.title}>
              <Icon name={f.icon} size={24} />
              <h3>{f.title}</h3>
              <p>{f.desc}</p>
            </div>
          ))}
        </section>
        <footer className="landing-foot">APEX — internal use only. Not investment advice.</footer>
      </div>
      {open && <RegisterDialog onClose={() => setOpen(false)} />}
    </div>
  );
}
