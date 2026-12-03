import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import { useAuth } from '@/auth/AuthProvider';
import { BrandMark } from './BrandMark';
import { Icon } from './Icon';
import { NAV_ACCOUNT, NAV_PRIMARY, NAV_SECONDARY, type NavItem } from './nav';

function Tab({ item }: { item: NavItem }) {
  return (
    <NavLink to={item.to} end={item.to === '/'} className={({ isActive }) => `nav-tab${isActive ? ' active' : ''}`}>
      <Icon name={item.icon} size={17} />
      <span>{item.label}</span>
    </NavLink>
  );
}

function AccountMenu() {
  const { user, isAdmin, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [open]);
  if (!user) return null;
  return (
    <div className="account" ref={ref}>
      <button
        className="account-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
        onClick={() => setOpen((o) => !o)}
      >
        <Icon name="account_circle" size={28} />
      </button>
      {open && (
        <div className="account-menu" role="menu">
          <div className="who">{user.display_name}</div>
          <div className="who">{user.email_masked}</div>
          <div className="who">Role: {user.role}</div>
          <hr />
          {NAV_ACCOUNT.filter((i) => isAdmin || !i.adminOnly).map((i) => (
            <Link
              key={i.key}
              to={i.to}
              role="menuitem"
              className={`menu-item${i.adminOnly ? ' admin' : ''}`}
              onClick={() => setOpen(false)}
            >
              <Icon name={i.icon} size={17} />
              {i.label}
            </Link>
          ))}
          <hr />
          <button role="menuitem" className="menu-item" onClick={() => void logout()}>
            <Icon name="logout" size={17} />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell() {
  return (
    <>
      <nav className="nav" aria-label="Main">
        <Link to="/" className="nav-brand">
          <BrandMark />
          <span>APEX</span>
        </Link>
        {NAV_PRIMARY.map((i) => (
          <Tab key={i.key} item={i} />
        ))}
        <span className="nav-divider" aria-hidden="true" />
        {NAV_SECONDARY.map((i) => (
          <Tab key={i.key} item={i} />
        ))}
        <span className="nav-spacer" />
        <AccountMenu />
      </nav>
      <main className="page">
        <Outlet />
      </main>
    </>
  );
}
