import { useAuth } from '@/auth/AuthProvider';

/** Phase 8 shell only: every page is ported in Phase 9 against the Phase 3-7 endpoints. */
export function Dashboard() {
  const { user } = useAuth();
  return (
    <>
      <h1>Today</h1>
      <p className="muted">Welcome, {user?.display_name}. The dashboard is ported in Phase 9.</p>
    </>
  );
}

export function ComingSoon({ title }: { title: string }) {
  return (
    <>
      <h1>{title}</h1>
      <p className="muted">This page is ported in Phase 9.</p>
    </>
  );
}

export function NotFound() {
  return (
    <div className="center-screen">
      <div>
        <h1>Page not found</h1>
        <a href="/">Back to Today</a>
      </div>
    </div>
  );
}
