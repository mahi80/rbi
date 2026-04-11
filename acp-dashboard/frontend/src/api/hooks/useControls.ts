import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { ControlStatus } from '../types';

export function useControls() {
  return useQuery<ControlStatus[]>({
    queryKey: ['controls'],
    queryFn: () => api.get('/api/controls').then(r => r.data?.controls || []),
    refetchInterval: 60000,
  });
}

export function useControlDetail(controlId: string) {
  return useQuery({
    queryKey: ['control-detail', controlId],
    queryFn: () => api.get(`/api/controls/${controlId}`).then(r => r.data),
    enabled: !!controlId,
  });
}
