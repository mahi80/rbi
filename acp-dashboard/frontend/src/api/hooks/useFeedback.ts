import { useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

export function useSubmitFeedback() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ reviewId, rating, override, comment }: {
      reviewId: string;
      rating?: number;
      override?: string;
      comment?: string;
    }) => {
      const params = new URLSearchParams();
      if (rating != null) params.set('rating', String(rating));
      if (override) params.set('override', override);
      if (comment) params.set('comment', comment);
      return api.post(`/api/feedback/${reviewId}?${params.toString()}`);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['reviews'] }),
  });
}
