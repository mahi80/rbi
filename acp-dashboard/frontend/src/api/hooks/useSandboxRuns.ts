import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../client';

export interface SandboxRun {
  id: string;
  agent_id: string;
  agent_code: string;
  branch: string;
  commit_sha: string;
  image_tag: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  trigger_reason: string;
  total_probes: number;
  passed_probes: number;
  failed_probes: number;
  skipped_probes: number;
  error: string;
  log_excerpt: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface SandboxProbe {
  id: string;
  run_id: string;
  control_id: string;
  probe_name: string;
  status: 'pending' | 'running' | 'pass' | 'fail' | 'skipped' | 'timeout';
  expected: string;
  observed: string;
  evidence_json: string;
  duration_ms: number;
  started_at: string | null;
  completed_at: string | null;
}

export interface SandboxRunsResponse {
  agent_id: string;
  runs: SandboxRun[];
}

export interface SandboxRunDetailResponse {
  run: SandboxRun;
  probes: SandboxProbe[];
}

const ACTIVE_STATUSES = new Set(['pending', 'running']);

export function useSandboxRuns(agentId: string | null | undefined, opts?: { limit?: number }) {
  const limit = opts?.limit ?? 20;
  return useQuery<SandboxRunsResponse>({
    queryKey: ['sandbox-runs', agentId, limit],
    enabled: !!agentId,
    queryFn: () =>
      api.get(`/api/agents/${agentId}/sandbox-runs?limit=${limit}`).then((r) => r.data),
    refetchInterval: (query) => {
      const data = query.state.data as SandboxRunsResponse | undefined;
      return data?.runs?.some((r) => ACTIVE_STATUSES.has(r.status)) ? 3000 : false;
    },
  });
}

export function useSandboxRunDetail(runId: string | null | undefined) {
  return useQuery<SandboxRunDetailResponse>({
    queryKey: ['sandbox-run', runId],
    enabled: !!runId,
    queryFn: () => api.get(`/api/sandbox-tests/${runId}`).then((r) => r.data),
    refetchInterval: (query) => {
      const data = query.state.data as SandboxRunDetailResponse | undefined;
      return data && ACTIVE_STATUSES.has(data.run?.status) ? 3000 : false;
    },
  });
}

export function useRunSandboxTests() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (arg: string | { agentId: string; branch?: string; triggerReason?: string }) => {
      const agentId = typeof arg === 'string' ? arg : arg.agentId;
      const body =
        typeof arg === 'string'
          ? {}
          : { branch: arg.branch ?? '', trigger_reason: arg.triggerReason ?? 'manual' };
      return api.post(`/api/agents/${agentId}/run-sandbox-tests`, body).then((r) => r.data);
    },
    onSuccess: (_data, arg) => {
      const agentId = typeof arg === 'string' ? arg : arg.agentId;
      qc.invalidateQueries({ queryKey: ['sandbox-runs', agentId] });
    },
  });
}
