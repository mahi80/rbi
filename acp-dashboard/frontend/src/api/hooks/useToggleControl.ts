import { useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

export interface ToggleControlArgs {
  agentId: string;
  controlName: string;
  enabled: boolean;
}

export interface ToggleControlResponse {
  status: string;
  agent_id: string;
  control_name: string;
  enabled: boolean;
  disabled_controls: string[];
}

export function useToggleControl() {
  const qc = useQueryClient();
  return useMutation<ToggleControlResponse, Error, ToggleControlArgs>({
    mutationFn: ({ agentId, controlName, enabled }) =>
      api
        .post(
          `/api/agents/${agentId}/controls/${encodeURIComponent(controlName)}/toggle`,
          { enabled },
        )
        .then((r) => r.data),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: ['agents'] });
      qc.invalidateQueries({ queryKey: ['agent-governance-config', vars.agentId] });
      qc.invalidateQueries({ queryKey: ['controls'] });
    },
  });
}
