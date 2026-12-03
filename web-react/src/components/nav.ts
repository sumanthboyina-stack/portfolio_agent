/** Mirrors web/styles.py::_NAV_PRIMARY / _NAV_SECONDARY / _NAV_ADMIN. Admin-only entries are hidden from members entirely. */
export interface NavItem {
  key: string;
  icon: string;
  label: string;
  to: string;
  adminOnly?: boolean;
}

export const NAV_PRIMARY: NavItem[] = [
  { key: 'dashboard', icon: 'home', label: 'Today', to: '/' },
  { key: 'opportunity_engine', icon: 'rocket_launch', label: 'Opportunity Engine', to: '/opportunities' },
  { key: 'predictions', icon: 'insights', label: 'Predictions', to: '/predictions' },
  { key: 'portfolio', icon: 'work', label: 'Portfolio', to: '/portfolio' },
];
export const NAV_SECONDARY: NavItem[] = [
  { key: 'validation', icon: 'track_changes', label: 'Validation', to: '/validation' },
  { key: 'chat', icon: 'smart_toy', label: 'Chat', to: '/chat' },
];
export const NAV_ACCOUNT: NavItem[] = [
  { key: 'profile', icon: 'person', label: 'Profile', to: '/profile' },
  { key: 'schedule', icon: 'calendar_month', label: 'Schedule', to: '/schedule', adminOnly: true },
  { key: 'validation_qa', icon: 'science', label: 'Validation QA', to: '/validation-qa', adminOnly: true },
  { key: 'database', icon: 'database', label: 'Database', to: '/database', adminOnly: true },
  { key: 'restricted', icon: 'block', label: 'Restricted List', to: '/restricted', adminOnly: true },
];
