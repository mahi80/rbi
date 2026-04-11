import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { Evaluation } from '../types';

export function useEvaluations(agentName?: string) {
  return useQuery<{ evaluations: Evaluation[]; total: number }>({
    queryKey: ['evaluations', agentName],
    queryFn: () =>
      api.get('/api/evaluations', { params: agentName ? { agent_name: agentName } : {} }).then(r => r.data),
    refetchInterval: 60000,
  });
}

export function useRunEvaluation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: {
      agent_name: string;
      input_text: string;
      output_text: string;
      evaluator_type?: string;
    }) => api.post('/api/evaluations/run', data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['evaluations'] }),
  });
}
