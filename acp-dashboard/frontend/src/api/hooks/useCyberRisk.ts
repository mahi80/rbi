import { useQuery } from '@tanstack/react-query';
import api from '../client';

export interface CyberRiskComponent {
  id: string;
  weight: number;
  raw: unknown;
  subscore: number;
  contribution: number;
  evidence_url: string;
}

export interface CyberRiskBreakdown {
  agent_id: string;
  agent_name: string;
  agent_code: string;
  bu: string;
  score: number;
  tier: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  baseline: boolean;
  components: CyberRiskComponent[];
  computed_at: string;
  raw_computed: number;
  audit_count_24h: number;
  trend?: { t: string; s: number }[];
}

export interface CyberRiskListRow {
  agent_id: string;
  agent_code: string;
  agent_name: string;
  bu: string;
  autonomy_tier: string;
  score: number;
  tier: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  components: CyberRiskComponent[];
  updated_at: string | null;
}

export interface CyberRiskAggregate {
  count: number;
  avg: number;
  max: number;
  critical: number;
  high: number;
  medium: number;
  low: number;
}

interface ListResponse {
  agents: CyberRiskListRow[];
  aggregate: CyberRiskAggregate;
}

export function useAgentCyberRisk(agentId: string | undefined, history = 30) {
  return useQuery<CyberRiskBreakdown>({
    queryKey: ['cyber-risk', 'score', agentId, history],
    queryFn: () =>
      api
        .get(`/api/cyber-risk/score/${agentId}`, { params: { history } })
        .then((r) => r.data),
    enabled: Boolean(agentId),
    refetchInterval: 60000,
  });
}

export interface CyberRiskListFilter {
  bu?: string;
  process_name?: string;
  agent_id?: string;
  sort?: 'score_desc' | 'score_asc';
  limit?: number;
}

export function useCyberRiskList(filter: CyberRiskListFilter = {}) {
  const params = {
    bu: filter.bu || 'all',
    process_name: filter.process_name || 'all',
    agent_id: filter.agent_id || 'all',
    sort: filter.sort || 'score_desc',
    limit: filter.limit || 200,
  };
  return useQuery<ListResponse>({
    queryKey: ['cyber-risk', 'list', params],
    queryFn: () => api.get('/api/cyber-risk/scores', { params }).then((r) => r.data),
    refetchInterval: 60000,
  });
}

export async function recomputeCyberRisk(agentId: string) {
  const r = await api.post(`/api/cyber-risk/recompute/${agentId}`);
  return r.data as { ok: boolean; score: number; breakdown: CyberRiskBreakdown };
}
