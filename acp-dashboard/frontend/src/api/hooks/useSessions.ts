import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { Session } from '../types';

export function useSessions() {
  return useQuery<Session[]>({
    queryKey: ['sessions'],
    queryFn: () => api.get('/api/sessions').then(r => r.data?.sessions || []),
    refetchInterval: 30000,
  });
}
