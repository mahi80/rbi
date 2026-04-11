import { useQuery } from '@tanstack/react-query';
import api from '../client';

interface AuthInfo {
  authenticated: boolean;
  auth_enabled: boolean;
  user: {
    name: string;
    email: string;
    picture: string;
    provider: string;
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
