import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { AgentsResponse } from '../types';

export function useAgents(bu = 'all') {
  return useQuery<AgentsResponse>({
    queryKey: ['agents', bu],
    queryFn: () => api.get(`/api/agents${bu !== 'all' ? `?bu=${bu}` : ''}`).then(r => r.data),
    refetchInterval: 30000,
  });
}

export function useDeleteAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agentId: string) => api.delete(`/api/agents/${agentId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useCleanupAgents() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (hours: number = 24) => api.post('/api/agents/cleanup', { hours }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useUpdateAgentConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, config }: { agentId: string; config: Record<string, unknown> }) =>
      api.post(`/api/agents/${agentId}/config`, config),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useAgentAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, action }: { agentId: string; action: 'pause' | 'stop' | 'resume' | 'deescalate' }) =>
      api.post(`/api/agents/${agentId}/${action}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useKillAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agentId: string) => api.post(`/api/agents/${agentId}/kill`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}
