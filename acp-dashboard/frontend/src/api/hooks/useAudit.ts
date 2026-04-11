import { useQuery } from '@tanstack/react-query';
import api from '../client';
import type { AuditEntry } from '../types';

interface AuditResponse {
  logs: AuditEntry[];
  page: number;
  total_pages: number;
  total: number;
}

export function useAudit(bu = 'all', page = 1) {
  return useQuery<AuditResponse>({
    queryKey: ['audit', bu, page],
    queryFn: async () => {
      // The partials endpoint returns HTML, we need a JSON API
      // Use the audit DB directly via a new API endpoint or parse
      const res = await api.get('/api/agents');
      // For now, fetch from the partials and we'll add a JSON endpoint
      const r = await api.get(`/partials/audit?bu=${bu}&page=${page}`, { responseType: 'text' });
      // Parse the HTML for now - but we should add a JSON endpoint
      // Temporary: return from agent store
      return { logs: [], page: 1, total_pages: 1, total: 0 };
    },
    refetchInterval: 30000,
  });
}

// Better: direct JSON API for audit
export function useAuditJSON(bu = 'all', page = 1, limit = 15) {
  return useQuery<{ logs: AuditEntry[]; total: number }>({
    queryKey: ['audit-json', bu, page],
    queryFn: () => api.get(`/api/audit?bu=${bu}&page=${page}&limit=${limit}`).then(r => r.data),
    refetchInterval: 30000,
  });
}
