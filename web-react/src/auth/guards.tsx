import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from './AuthProvider';

function Loading() {
  return (
    <div className="center-screen" role="status">
      Loading…
    </div>
  );
}

/** Signed-in users only. Hides nothing by itself: the API is the enforcement point. */
export function RequireAuth() {
  const { user, isLoading } = useAuth();
  const loc = useLocation();
  if (isLoading) return <Loading />;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  return <Outlet />;
}

/** Admin-only UI. This only hides screens; every admin endpoint independently answers 403 to a member. */
export function RequireAdmin() {
  const { user, isLoading, isAdmin } = useAuth();
  if (isLoading) return <Loading />;
  if (!user) return <Navigate to="/login" replace />;
  if (!isAdmin) return <Navigate to="/" replace />;
  return <Outlet />;
}
