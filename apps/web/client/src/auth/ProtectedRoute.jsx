import { Navigate, useLocation } from 'react-router-dom';
import { Loader2 } from 'lucide-react';

import { roleHome } from '../lib/api';
import { useAuth } from './context';

/**
 * Route guard: requires an authenticated user. When `allowedRoles` is given,
 * users without one of those roles are redirected to their own role landing.
 * Users with `must_change_password=true` are forced to /change-password first.
 */
export default function ProtectedRoute({ allowedRoles, children }) {
  const { status, user } = useAuth();
  const location = useLocation();

  if (status === 'loading') {
    return (
      <div className="student-page" role="status" aria-live="polite">
        <div className="student-wrap">
          <Loader2 size={28} className="spin" aria-hidden="true" />
          <p className="student-tag">Checking your session…</p>
        </div>
      </div>
    );
  }

  if (status !== 'authenticated' || !user) {
    return <Navigate to="/student/login" replace state={{ from: location.pathname }} />;
  }

  if (user.must_change_password && location.pathname !== '/change-password') {
    return <Navigate to="/change-password" replace />;
  }

  if (allowedRoles && !allowedRoles.some((role) => user.roles?.includes(role))) {
    return <Navigate to={roleHome(user)} replace />;
  }

  return children;
}
