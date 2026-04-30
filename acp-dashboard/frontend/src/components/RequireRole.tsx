/**
 * RequireRole — HOC that guards a route by user role.
 *
 * Reads `user.role` from useAuth() (returned from /api/auth/me, backed by
 * the user_role_mapping table from alembic 045 with env-var fallback).
 * If the user's role doesn't satisfy the required role (admin > cio >
 * bu_head > developer hierarchy), redirects to "/" with a toast.
 *
 *   <RequireRole role="bu_head"><BUQueuePage/></RequireRole>
 *
 * - admin satisfies any required role
 * - cio satisfies cio + bu_head + developer
 * - bu_head satisfies bu_head + developer
 * - developer satisfies developer
 *
 * While auth is loading, renders a Spin so we don't flash redirect.
 */
import { useEffect } from 'react';
import { Navigate } from 'react-router-dom';
import { Spin, message } from 'antd';
import { useAuth, roleSatisfies, type UserRole } from '../api/hooks/useAuth';

interface Props {
  role: UserRole;
  children: React.ReactNode;
}

export default function RequireRole({ role, children }: Props) {
  const { data: auth, isLoading } = useAuth();
  const userRole = auth?.user?.role;
  const allowed = !!userRole && roleSatisfies(userRole, role);

  useEffect(() => {
    if (!isLoading && auth?.authenticated && !allowed) {
      message.warning(
        `This area requires the "${role}" role or higher. ` +
          (userRole
            ? `You're signed in as "${userRole}".`
            : 'No role assigned — ask an admin.'),
      );
    }
  }, [isLoading, auth?.authenticated, allowed, role, userRole]);

  if (isLoading) {
    return (
      <div style={{ padding: 48, textAlign: 'center' }}>
        <Spin />
      </div>
    );
  }

  if (auth?.auth_enabled && !auth.authenticated) {
    // Auth is on but user not signed in — let DashboardLayout's redirect handle it.
    return null;
  }

  if (!allowed) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}
