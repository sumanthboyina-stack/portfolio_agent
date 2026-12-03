import { lazy, Suspense } from 'react';
import { Route, Routes } from 'react-router-dom';
import { RequireAdmin, RequireAuth } from '@/auth/guards';
import { AppShell } from '@/components/AppShell';
import { Spinner } from '@/components/ui';
import { Login } from '@/pages/Login';
import { NotFound } from '@/pages/NotFound';
import { Unsubscribe } from '@/pages/Unsubscribe';

// One folder per page; each default-exports its route component and handles its own sub-routes (hence the trailing /*).
const Dashboard = lazy(() => import('@/pages/dashboard'));
const Predictions = lazy(() => import('@/pages/predictions'));
const Validation = lazy(() => import('@/pages/validation'));
const Portfolio = lazy(() => import('@/pages/portfolio'));
const Opportunities = lazy(() => import('@/pages/opportunities'));
const Restricted = lazy(() => import('@/pages/restricted'));
const Profile = lazy(() => import('@/pages/profile'));
const Chat = lazy(() => import('@/pages/chat'));
const Schedule = lazy(() => import('@/pages/schedule'));
const ValidationQa = lazy(() => import('@/pages/validationqa'));
const Database = lazy(() => import('@/pages/database'));

export function App() {
  return (
    <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/unsubscribe" element={<Unsubscribe />} />
        <Route element={<RequireAuth />}>
          <Route element={<AppShell />}>
            <Route index element={<Dashboard />} />
            <Route path="opportunities/*" element={<Opportunities />} />
            <Route path="predictions/*" element={<Predictions />} />
            <Route path="portfolio/*" element={<Portfolio />} />
            <Route path="validation/*" element={<Validation />} />
            <Route path="chat/*" element={<Chat />} />
            <Route path="profile/*" element={<Profile />} />
            {/* Personal list for every member (the Streamlit nav hid the entry from members; the page itself was not admin-gated). */}
            <Route path="restricted/*" element={<Restricted />} />
            {/* Admin-only screens: the guard only hides them; every one of their API routes answers 403 to a member. */}
            <Route element={<RequireAdmin />}>
              <Route path="schedule/*" element={<Schedule />} />
              <Route path="validation-qa/*" element={<ValidationQa />} />
              <Route path="database/*" element={<Database />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
