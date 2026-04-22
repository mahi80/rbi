import { useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

export interface ToggleCanaryArgs {
  agentId: string;
  enabled: boolean;
}

export function useToggleCanary() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, enabled }: ToggleCanaryArgs) =>
      api
        .post(`/api/agents/${agentId}/canary-toggle`, { enabled })
        .then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['agents'] });
    },
  });
}
