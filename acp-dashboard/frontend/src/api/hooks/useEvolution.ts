import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

export interface EvolutionRun {
  id: string;
  agent_id: string;
  agent_name: string;
  status: string;
  trigger: string;
  population_size: number;
  generations_target: number;
  generations_completed: number;
  variants_evaluated: number;
  safety_violations: number;
  best_fitness: number;
  best_variant_id: string;
  best_config_json: string;
  started_at: string;
  completed_at: string | null;
}

export interface EvolutionVariant {
  id: string;
  run_id: string;
  variant_id: string;
  generation: number;
  config_json: string;
  fitness: number;
  is_safe: boolean;
  prompt_text: string;
  created_at: string;
}

export function useEvolutionRuns(agentId?: string) {
  const params = agentId ? `?agent_id=${agentId}` : '';
  return useQuery<{ runs: EvolutionRun[]; total: number }>({
    queryKey: ['evolution-runs', agentId],
    queryFn: () => api.get(`/api/evolution/runs${params}`).then(r => r.data),
    refetchInterval: 15000,
  });
}

export function useEvolutionRunDetail(runId: string) {
  return useQuery<{ run: EvolutionRun; variants: EvolutionVariant[]; total_variants: number }>({
    queryKey: ['evolution-run', runId],
    queryFn: () => api.get(`/api/evolution/runs/${runId}`).then(r => r.data),
    enabled: !!runId,
  });
}

export function useTriggerEvolution() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, config }: { agentId: string; config?: Record<string, unknown> }) =>
      api.post(`/api/evolution/run/${agentId}`, config || {}),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['evolution-runs'] }),
  });
}

export function usePromoteEvolution() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => api.post(`/api/evolution/promote/${runId}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['evolution-runs'] }),
  });
}
