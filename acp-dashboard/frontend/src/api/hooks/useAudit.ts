import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { AuditEntry } from '../types';

export function useAuditJSON(
  bu = 'all',
  page = 1,
  limit = 15,
  opts: { process_name?: string; agent_id?: string } = {},
) {
  const qs = new URLSearchParams();
  qs.set('bu', bu || 'all');
  qs.set('page', String(page));
  qs.set('limit', String(limit));
  if (opts.process_name) qs.set('process_name', opts.process_name);
  if (opts.agent_id) qs.set('agent_id', opts.agent_id);
  return useQuery<{ logs: AuditEntry[]; total: number }>({
    queryKey: ['audit-json', bu, page, opts.process_name || '', opts.agent_id || ''],
    queryFn: () => api.get(`/api/audit?${qs.toString()}`).then(r => r.data),
    refetchInterval: 30000,
  });
}
