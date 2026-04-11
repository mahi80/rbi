import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { DriftResponse } from '../types';

export function useDrift(agentId?: string) {
  return useQuery<DriftResponse>({
    queryKey: ['drift', agentId],
    queryFn: () => api.get('/api/drift', { params: agentId ? { agent_id: agentId } : {} }).then(r => r.data),
    refetchInterval: 60000,
  });
}
