import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { AgentsResponse } from '../types';
import { useWebSocketStore } from '../../store/useWebSocket';

export interface UseAgentsOptions {
  /**
   * Opt in to include sandbox/test agents (default false). Only the
   * Simulation page should set this — every other view intentionally
   * wants the filtered, production-only set.
   */
  includeTest?: boolean;
}

export function useAgents(bu = 'all', opts?: UseAgentsOptions) {
  // When the WS is connected, invalidation-driven refetches are near-instant
  // so a long 30s poll is fine. When WS is down (flaky conference WiFi,
  // blocked upgrades, etc.) fall back to 5s polling so newly-registered
  // agents still appear within seconds on the governance map.
  const wsConnected = useWebSocketStore(s => s.connected);
  const includeTest = !!opts?.includeTest;
  const qs = new URLSearchParams();
  if (bu !== 'all') qs.set('bu', bu);
  if (includeTest) qs.set('include_test', 'true');
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return useQuery<AgentsResponse>({
    queryKey: ['agents', bu, includeTest],
    queryFn: () => api.get(`/api/agents${suffix}`).then(r => r.data),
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
