import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { AgentsResponse } from '../types';
import { useWebSocketStore } from '../../store/useWebSocket';

export function useAgents(bu = 'all') {
  // When the WS is connected, invalidation-driven refetches are near-instant
  // so a long 30s poll is fine. When WS is down (flaky conference WiFi,
  // blocked upgrades, etc.) fall back to 5s polling so newly-registered
  // agents still appear within seconds on the governance map.
  const wsConnected = useWebSocketStore(s => s.connected);
  return useQuery<AgentsResponse>({
    queryKey: ['agents', bu],
    queryFn: () => api.get(`/api/agents${bu !== 'all' ? `?bu=${bu}` : ''}`).then(r => r.data),
    refetchInterval: wsConnected ? 30000 : 5000,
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
    mutationFn: ({ agentId, action, body }: {
      agentId: string;
      action: 'pause' | 'stop' | 'resume' | 'deescalate';
      body?: Record<string, unknown>;
    }) => api.post(`/api/agents/${agentId}/${action}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useKillAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (arg: string | { id: string; body?: Record<string, unknown> }) => {
      const id = typeof arg === 'string' ? arg : arg.id;
      const body = typeof arg === 'string' ? undefined : arg.body;
      return api.post(`/api/agents/${id}/kill`, body);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}
