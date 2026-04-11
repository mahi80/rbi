import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { NotificationConfig } from '../types';

export function useNotificationConfig() {
  return useQuery<{ config: NotificationConfig }>({
    queryKey: ['notification-config'],
    queryFn: () => api.get('/api/notification-config').then(r => r.data),
  });
}

export function useSaveNotificationConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: Partial<NotificationConfig>) => api.post('/api/notification-config', data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notification-config'] }),
  });
}
