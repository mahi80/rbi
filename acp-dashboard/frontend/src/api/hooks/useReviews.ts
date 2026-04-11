import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { Review } from '../types';

export function useReviews(bu: string = 'all', page: number = 1, limit: number = 20) {
  return useQuery<{ reviews: Review[]; total: number }>({
    queryKey: ['reviews', bu, page, limit],
    queryFn: () => api.get('/api/reviews', { params: { bu, page, limit } }).then(r => r.data),
    refetchInterval: 30000,
  });
}
