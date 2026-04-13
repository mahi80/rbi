import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { GlobalPolicy } from '../types';

export function usePolicies() {
  return useQuery<GlobalPolicy[]>({
    queryKey: ['policies'],
    queryFn: () => api.get('/api/global-policies').then(r => r.data?.policies || []),
  });
}

export function useTogglePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (policyId: string) => api.post(`/api/global-policies/${policyId}/toggle`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policies'] }),
  });
}

export function useDeletePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (policyId: string) => api.delete(`/api/global-policies/${policyId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policies'] }),
  });
}

export function useCreatePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (policy: Partial<GlobalPolicy>) => api.post('/api/global-policies', policy),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policies'] }),
  });
}

export function useGeneratePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { description: string; severity: string }) =>
      api.post('/api/global-policies/generate', payload).then(r => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policies'] }),
  });
}
