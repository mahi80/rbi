import { useQuery } from '@tanstack/react-query';
import api from '../client';

/**
 * RBAC roles, in hierarchy order (lowest → highest privilege).
 * `admin` satisfies any required role; `developer` is the floor.
 *
 * Returned by /api/auth/me as `user.role` (highest) + `user.roles` (full
 * list). Backend resolves this from the user_role_mapping table (alembic
 * 045) with env-var fallback for fresh-deploy bootstrap.
 */
export type UserRole = 'developer' | 'bu_head' | 'cio' | 'admin';

const ROLE_RANK: Record<UserRole, number> = {
  developer: 1,
  bu_head: 2,
  cio: 3,
  admin: 4,
};

/** Returns true if the user's role satisfies the required role (hierarchy-aware). */
export function roleSatisfies(
  userRole: UserRole | undefined,
  required: UserRole | undefined,
): boolean {
  if (!required) return true;
  if (!userRole) return false;
  return ROLE_RANK[userRole] >= ROLE_RANK[required];
}

interface AuthInfo {
  authenticated: boolean;
  auth_enabled: boolean;
  user: {
    name: string;
    email: string;
    picture: string;
    provider: string;
    /** Highest role for this user. */
    role?: UserRole;
    /** Every role this user matches (legacy multi-role for the env-var path). */
    roles?: UserRole[];
    /** Pinned BU for bu_head; nullable for other roles. */
    bu_name?: string | null;
  } | null;
}

export function useAuth() {
  return useQuery<AuthInfo>({
    queryKey: ['auth'],
    queryFn: () => api.get('/api/auth/me').then(r => r.data),
    staleTime: 60000,
    retry: false,
  });
}
