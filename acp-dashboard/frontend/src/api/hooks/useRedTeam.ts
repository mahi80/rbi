import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { RedTeamResult } from '../types';

export function useRedTeamResults(agentId?: string) {
  return useQuery<{ results: RedTeamResult[]; total: number }>({
    queryKey: ['redteam', agentId],
    queryFn: () =>
      api.get('/api/redteam/results', { params: agentId ? { agent_id: agentId } : {} }).then(r => r.data),
    refetchInterval: 60000,
  });
}

export function useRunRedTeam() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { agent_id: string; attack_types?: string[] }) =>
      api.post('/api/redteam/run', data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['redteam'] }),
  });
}
