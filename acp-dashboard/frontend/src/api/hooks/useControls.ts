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
