import { useQuery } from '@tanstack/react-query';
import api from '../client';

/**
 * Live stats consumed by the interactive Guide page. Each numbered section's
 * card pulls a tiny live data tile so the guide reflects the actual platform
 * state instead of staying static.
 */
export interface GuideStats {
  agents: number;
  controls: number;
  pendingApprovals: number;
  euAiActHighRisk: number;
  euAiActAuditReady: number;
  euAiActUnclassified: number;
  euAiActAvgScore: number | null;
  cyberRiskAvg: number | null;
}

interface AgentRow { is_test_agent?: boolean; cyber_risk_score?: number | null }
interface AgentsResp { agents?: AgentRow[] }
interface ControlsResp { controls?: { control_name?: string }[] }
interface ApprovalsResp { approvals?: unknown[]; pending?: unknown[] }
interface EuSummaryResp {
  total_agents?: number;
  tier_counts?: Record<string, number>;
  average_score?: number | null;
  high_risk_audit_ready?: number;
  high_risk_total?: number;
}

export function useGuideStats() {
  return useQuery<GuideStats>({
    queryKey: ['guide-stats'],
    queryFn: async (): Promise<GuideStats> => {
      const [agents, controls, approvals, euSummary] = await Promise.all([
        api.get('/api/agents').then((r) => r.data as AgentsResp).catch(() => ({} as AgentsResp)),
        api.get('/api/controls').then((r) => r.data as ControlsResp).catch(() => ({} as ControlsResp)),
        api.get('/api/approvals').then((r) => r.data as ApprovalsResp).catch(() => ({} as ApprovalsResp)),
        api.get('/api/eu-ai-act/summary').then((r) => r.data as EuSummaryResp).catch(() => ({} as EuSummaryResp)),
      ]);

      const productionAgents = (agents.agents ?? []).filter(
        (a) => !a.is_test_agent,
      );
      const cyberScores = productionAgents
        .map((a) => a.cyber_risk_score)
        .filter((s): s is number => typeof s === 'number');
      const cyberRiskAvg =
        cyberScores.length === 0
          ? null
          : Math.round(
              cyberScores.reduce((a, b) => a + b, 0) / cyberScores.length,
            );

      const tier = euSummary.tier_counts ?? {};

      return {
        agents: productionAgents.length,
        controls: (controls.controls ?? []).length,
        pendingApprovals:
          (approvals.pending ?? []).length || (approvals.approvals ?? []).length || 0,
        euAiActHighRisk: euSummary.high_risk_total ?? 0,
        euAiActAuditReady: euSummary.high_risk_audit_ready ?? 0,
        euAiActUnclassified: tier.unclassified ?? 0,
        euAiActAvgScore: euSummary.average_score ?? null,
        cyberRiskAvg,
      };
    },
    refetchInterval: 30000,
    staleTime: 15000,
  });
}
