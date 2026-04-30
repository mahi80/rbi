import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

// ── Types ──────────────────────────────────────────────────────────────

export interface EuAiActArticle {
  article: string;
  title: string;
  summary: string;
  acp_controls: string[];
  coverage_pct: number;
  applicable_to: string[];
  pack_artifact: string;
}

export interface AnnexIIICategory {
  id: string;
  title: string;
  description: string;
}

export interface ProhibitedUseCase {
  id: string;
  title: string;
  description: string;
}

export interface EuAiActArticlesResponse {
  articles: EuAiActArticle[];
  annex_iii_categories: AnnexIIICategory[];
  annex_iii_exemptions: string[];
  prohibited_use_cases: ProhibitedUseCase[];
  risk_tiers: string[];
  risk_tier_labels: Record<string, string>;
}

export interface EuAiActClassification {
  tier: string;
  rationale: string;
  applicable_articles: string[];
  answers: Record<string, unknown>;
  assessed_at?: string;
}

export interface EuAiActAssessmentArticle {
  article: string;
  title: string;
  score: number;
  controls_required: string[];
  controls_present: string[];
  controls_missing: string[];
  coverage_pct: number;
  weighted_score: number;
  pack_artifact: string;
}

export interface EuAiActAssessment {
  id: string;
  agent_id: string;
  tier: string;
  overall_score: number | null;
  fully_satisfied_count: number | null;
  applicable_count: number | null;
  articles: EuAiActAssessmentArticle[];
  gaps: { article: string; title: string; missing: string[] }[];
  assessed_at: string | null;
  assessed_by: string | null;
}

export interface EuAiActAgentRow {
  agent_id: string;
  agent_code: string;
  name: string;
  bu: string;
  tier: string | null;
  tier_label: string;
  overall_score: number | null;
  last_assessed_at: string | null;
  fully_satisfied_count: number | null;
  applicable_count: number | null;
}

export interface EuAiActSummary {
  total_agents: number;
  tier_counts: Record<string, number>;
  average_score: number | null;
  high_risk_audit_ready: number;
  high_risk_total: number;
  assessments_total: number;
}

export interface ClassifyAnswers {
  prohibited_uses?: string[];
  annex_iii_categories?: string[];
  claims_exemption?: boolean;
  exemption_rationale?: string;
  is_chatbot_or_generative?: boolean;
  is_gpai_provider?: boolean;
}

// ── Hooks ──────────────────────────────────────────────────────────────

export function useEuAiActArticles() {
  return useQuery<EuAiActArticlesResponse>({
    queryKey: ['eu-ai-act', 'articles'],
    queryFn: () => api.get('/api/eu-ai-act/articles').then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  });
}

export function useEuAiActSummary() {
  return useQuery<EuAiActSummary>({
    queryKey: ['eu-ai-act', 'summary'],
    queryFn: () => api.get('/api/eu-ai-act/summary').then((r) => r.data),
    refetchInterval: 30000,
  });
}

export function useEuAiActAgents() {
  return useQuery<{ agents: EuAiActAgentRow[]; total: number }>({
    queryKey: ['eu-ai-act', 'agents'],
    queryFn: () => api.get('/api/eu-ai-act/agents').then((r) => r.data),
    refetchInterval: 30000,
  });
}

export function useEuAiActAgent(agentId: string | undefined) {
  return useQuery({
    queryKey: ['eu-ai-act', 'agent', agentId],
    queryFn: () =>
      api.get(`/api/eu-ai-act/agent/${agentId}`).then((r) => r.data),
    enabled: !!agentId,
  });
}

export function useClassifyAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      agentId,
      answers,
    }: {
      agentId: string;
      answers: ClassifyAnswers;
    }) =>
      api
        .post(`/api/eu-ai-act/agent/${agentId}/classify`, answers)
        .then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['eu-ai-act'] });
    },
  });
}

export function useAssessAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, by }: { agentId: string; by?: string }) =>
      api
        .post(`/api/eu-ai-act/agent/${agentId}/assess`, { assessed_by: by })
        .then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['eu-ai-act'] });
    },
  });
}

// ── Sprint 2: Pack download + history ──────────────────────────────────

export interface EuAiActPackExport {
  id: string;
  agent_id: string;
  filename: string;
  file_size_bytes: number | null;
  tier: string | null;
  articles_included: string[];
  scorecard_overall: number | null;
  audit_rows_included: number | null;
  trace_rows_included: number | null;
  incident_rows_included: number | null;
  exported_at: string | null;
  exported_by: string | null;
}

/**
 * Generate + download the EU AI Act compliance pack for an agent.
 *
 * Mirrors the `downloadPatchBundle` flow from useOnboarding.ts:
 * `responseType: 'blob'` → `URL.createObjectURL` → `<a download>`.
 * The backend records an export row before responding, so the audit trail
 * is created server-side regardless of whether the browser actually saves
 * the file.
 */
export function downloadCompliancePack(agentId: string, by?: string) {
  return api.post(`/api/eu-ai-act/agent/${agentId}/pack`,
      { exported_by: by || 'dashboard-user' },
      { responseType: 'blob' },
    ).then((r) => {
      const blob = new Blob([r.data], { type: 'application/zip' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const disposition =
        (r.headers['content-disposition'] ||
          r.headers['Content-Disposition'] ||
          '') as string;
      const m = /filename="?([^"]+)"?/.exec(disposition);
      link.setAttribute(
        'download',
        m?.[1] || `acp-eu-ai-act-pack-${agentId}.zip`,
      );
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      return {
        filename: m?.[1] || `acp-eu-ai-act-pack-${agentId}.zip`,
        size: blob.size,
      };
    });
}

export function usePackHistory(agentId: string | undefined) {
  return useQuery<{ exports: EuAiActPackExport[]; total: number }>({
    queryKey: ['eu-ai-act', 'pack-history', agentId],
    queryFn: () => api.get(`/api/eu-ai-act/agent/${agentId}/pack/history`).then((r) => r.data),
    enabled: !!agentId,
    refetchInterval: 30000,
  });
}
