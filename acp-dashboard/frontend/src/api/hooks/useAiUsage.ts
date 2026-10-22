import { useQuery } from '@tanstack/react-query';
import api from '../client';

/** One (internal host, AI endpoint) pair AEGIS's network sensor saw in use (alembic 053). */
export interface AiUsageRow {
  id: string;
  host: string;
  endpoint: string;
  provider: string;
  service: string;
  kind: string;
  status: 'registered' | 'approved' | 'unapproved' | 'unregistered' | string;
  system: string;
  first_seen: string | null;
  last_seen: string | null;
  connections: number;
  bytes_out: number;
}

export interface AiUsageResponse {
  rows: AiUsageRow[];
  count: number;
  stats: {
    total: number;
    by_status: Record<string, number>;
    hosts_outside_register: number;
    hosts: number;
  };
}

/**
 * AI services seen in use on the network (RBI FREE-AI Rec 23): the gap between the register of
 * onboarded AI systems and what actually runs. Fed by AEGIS (`/api/soc/ai-usage`); empty until a
 * network sensor is connected.
 */
export function useAiUsage() {
  return useQuery<AiUsageResponse>({
    queryKey: ['ai-usage'],
    queryFn: () => api.get('/api/soc/ai-usage').then(r => r.data),
    refetchInterval: 60000,
  });
}
