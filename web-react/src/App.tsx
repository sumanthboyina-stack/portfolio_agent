import { Navigate, Route, Routes } from 'react-router-dom';
import { RequireAdmin, RequireAuth } from '@/auth/guards';
import { AppShell } from '@/components/AppShell';
import { NAV_ACCOUNT, NAV_PRIMARY, NAV_SECONDARY } from '@/components/nav';
import { Login } from '@/pages/Login';
import { ComingSoon, Dashboard, NotFound } from '@/pages/Placeholders';
import { Unsubscribe } from '@/pages/Unsubscribe';

const MEMBER_PAGES = [...NAV_PRIMARY, ...NAV_SECONDARY, ...NAV_ACCOUNT].filter((i) => !i.adminOnly && i.to !== '/');
const ADMIN_PAGES = NAV_ACCOUNT.filter((i) => i.adminOnly);

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/unsubscribe" element={<Unsubscribe />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          <Route index element={<Dashboard />} />
          {MEMBER_PAGES.map((p) => (
            <Route key={p.key} path={p.to.slice(1)} element={<ComingSoon title={p.label} />} />
          ))}
          <Route element={<RequireAdmin />}>
            {ADMIN_PAGES.map((p) => (
              <Route key={p.key} path={p.to.slice(1)} element={<ComingSoon title={p.label} />} />
            ))}
          </Route>
          <Route path="home" element={<Navigate to="/" replace />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
