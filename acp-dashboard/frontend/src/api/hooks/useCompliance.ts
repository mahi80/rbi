import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { ComplianceData } from '../types';

export function useCompliance() {
  return useQuery<ComplianceData>({
    queryKey: ['compliance'],
    queryFn: () => api.get('/api/compliance').then(r => r.data),
    refetchInterval: 60000,
  });
}
