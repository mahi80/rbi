import { useQuery } from '@tanstack/react-query';
import api from '../client';

export interface CoverageRow {
  name: string;
  tier: string;
  role: string;
  emitted_count: number;
  silent: boolean;
}

export interface UnknownEmission {
  tool_name: string;
  count: number;
}

export interface SubAgentCoverageResponse {
  agent_id: string;
  window_hours: number;
  declared_total: number;
  emitted_total: number;
  silent_total: number;
  coverage: CoverageRow[];
  unknown_emissions: UnknownEmission[];
}

export interface DeclaredIp {
  file: string;
  line: number;
  framework: string;
  method: string;
}

export interface ObservedTool {
  tool_name: string;
  count: number;
}

export interface DeclaredVsObservedResponse {
  agent_id: string;
  window_hours: number;
  scanner_framework: string;
  declared_count: number;
  observed_count: number;
  delta: number;
  declared: DeclaredIp[];
  observed: ObservedTool[];
}

export function useSubAgentCoverage(agentId: string | null | undefined, hours = 24) {
  return useQuery<SubAgentCoverageResponse>({
    queryKey: ['sub-agent-coverage', agentId, hours],
    enabled: !!agentId,
    queryFn: () =>
      api.get(`/api/agents/${agentId}/sub-agent-coverage?hours=${hours}`).then((r) => r.data),
  });
}

export function useDeclaredVsObserved(agentId: string | null | undefined, hours = 24) {
  return useQuery<DeclaredVsObservedResponse>({
    queryKey: ['declared-vs-observed', agentId, hours],
    enabled: !!agentId,
    queryFn: () =>
      api.get(`/api/agents/${agentId}/declared-vs-observed?hours=${hours}`).then((r) => r.data),
  });
}
