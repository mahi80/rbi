import { useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

interface RegisterAgentData {
  name: string;
  bu: string;
  framework: string;
  endpoint?: string;
  max_iterations?: number;
  cost_budget?: number;
  token_budget?: number;
  autonomy_tier?: string;
  require_approval?: boolean;
  webhook_url?: string;
  approval_timeout_hrs?: number;
  is_workflow?: boolean;
  sub_agents?: Array<{ name: string; tier: string; budget: number; role: string }>;
  policies?: string[];
}

export function useRegisterAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: RegisterAgentData) => api.post('/api/agents/register', data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}
