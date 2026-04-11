import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { Process } from '../types';

export function useProcesses(bu?: string) {
  return useQuery<{ processes: Process[]; total: number }>({
    queryKey: ['processes', bu],
    queryFn: () => api.get('/api/processes', { params: bu && bu !== 'all' ? { bu } : {} }).then(r => r.data),
    refetchInterval: 30000,
  });
}

export function useCreateProcess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: Partial<Process>) => api.post('/api/processes', data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['processes'] }),
  });
}

export function useUpdateProcess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: Partial<Process> & { id: string }) =>
      api.patch(`/api/processes/${id}`, data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['processes'] }),
  });
}

export function useDeleteProcess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/processes/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['processes'] }),
  });
}
