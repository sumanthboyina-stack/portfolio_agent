import { useSearchParams } from 'react-router-dom';
import { PageHeader } from '@/components/ui';
import { AccountsSection } from './Accounts';
import { HealthSection } from './Health';
import { HoldingsSection } from './Holdings';
import { Overview } from './Overview';
import { WatchlistSection } from './Watchlist';
import './portfolio.css';

const SECTIONS: [string, string][] = [
  ['overview', 'Overview'],
  ['holdings', 'Holdings'],
  ['watchlist', 'Watchlist'],
  ['accounts', 'Accounts & Imports'],
  ['health', 'Health'],
];

/** One screen for everything about your own holdings; only the selected section renders (and fetches). The section is in the URL (?section=). */
export default function Page() {
  const [params, setParams] = useSearchParams();
  const raw = params.get('section') ?? 'holdings';
  const section = SECTIONS.some(([k]) => k === raw) ? raw : 'holdings';
  const go = (s: string) => setParams({ section: s });
  return (
    <div className="page-body">
      <PageHeader title="Portfolio" subtitle="Your accounts, holdings, watchlist and portfolio health" />
      <div className="tabs pf-sections" role="tablist" aria-label="Portfolio section">
        {SECTIONS.map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={section === k}
            className={`tab${section === k ? ' active' : ''}`}
            onClick={() => go(k)}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {section === 'overview' && <Overview go={go} />}
        {section === 'holdings' && <HoldingsSection go={go} />}
        {section === 'watchlist' && <WatchlistSection />}
        {section === 'accounts' && <AccountsSection />}
        {section === 'health' && <HealthSection />}
      </div>
    </div>
  );
}
