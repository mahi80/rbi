import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { MemoryEntry } from '../types';

export function useMemorySearch(bu?: string, query?: string, userId?: string) {
  return useQuery<{ results: MemoryEntry[]; total: number }>({
    queryKey: ['memory-search', bu, query, userId],
    queryFn: () =>
      api.get('/api/memory/search', {
        params: {
          ...(bu && bu !== 'all' ? { bu } : {}),
          ...(query ? { query } : {}),
          ...(userId ? { user_id: userId } : {}),
        },
      }).then(r => r.data),
    refetchInterval: 30000,
  });
}

export function useMemoryStats() {
  return useQuery<Record<string, unknown>>({
    queryKey: ['memory-stats'],
    queryFn: () => api.get('/api/memory/stats').then(r => r.data),
    refetchInterval: 30000,
  });
}

export function useAddMemory() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { bu: string; user_id?: string; agent_name?: string; content: string }) =>
      api.post('/api/memory/add', data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['memory-search'] }),
  });
}
