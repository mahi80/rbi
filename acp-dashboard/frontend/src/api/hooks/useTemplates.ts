import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { GovTemplate } from '../types';

export function useTemplates() {
  return useQuery<GovTemplate[]>({
    queryKey: ['templates'],
    queryFn: () => api.get('/api/templates').then(r => r.data.templates || r.data),
  });
}

export function useTemplate(id: string | null) {
  return useQuery<GovTemplate>({
    queryKey: ['templates', id],
    queryFn: () => api.get(`/api/templates/${id}`).then(r => r.data),
    enabled: !!id,
  });
}

export function useApplyTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ templateId, agentIds }: { templateId: string; agentIds: string[] }) =>
      api.post(`/api/templates/${templateId}/apply`, { agent_ids: agentIds }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['agents'] });
      qc.invalidateQueries({ queryKey: ['templates'] });
    },
  });
}

export function useLinkTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, templateId }: { agentId: string; templateId: string }) =>
      api.post(`/api/agents/${agentId}/link-template/${templateId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useUnlinkTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agentId: string) => api.post(`/api/agents/${agentId}/unlink-template`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}
