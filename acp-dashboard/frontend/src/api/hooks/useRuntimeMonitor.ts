import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { RuntimeMonitorResponse } from '../types';

export function useRuntimeMonitor(agentId: string, subAgentName?: string) {
  return useQuery<RuntimeMonitorResponse>({
    queryKey: ['runtime-monitor', agentId, subAgentName],
    queryFn: () =>
      api.get(`/api/agents/${agentId}/runtime-monitor`, {
        params: subAgentName ? { sub_agent_name: subAgentName } : {},
      }).then(r => r.data),
    enabled: !!agentId,
    refetchInterval: 10000, // 10s — matches SDK heartbeat cadence
  });
}
