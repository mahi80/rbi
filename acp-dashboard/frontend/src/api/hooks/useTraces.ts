import { useQuery } from '@tanstack/react-query';
import api from '../client';

export interface TraceSpan {
  id: string;
  trace_id: string;
  parent_id: string | null;
  agent_id: string;
  agent_name: string;
  session_id: string;
  bu: string;
  process_name: string;
  name: string;
  span_type: string;
  llm_model: string;
  llm_prompt: string;
  llm_response: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  input_json: string;
  output_json: string;
  status: string;
  error: string | null;
  cost_usd: number;
  duration_ms: number;
  started_at: string;
  ended_at: string | null;
  children?: TraceSpan[];
}

export function useTraces(filters: {
  agent_id?: string;
  session_id?: string;
  bu?: string;
  span_type?: string;
  process_name?: string;
} = {}) {
  const params = new URLSearchParams();
  if (filters.agent_id) params.set('agent_id', filters.agent_id);
  if (filters.session_id) params.set('session_id', filters.session_id);
  if (filters.bu && filters.bu !== 'all') params.set('bu', filters.bu);
  if (filters.span_type) params.set('span_type', filters.span_type);
  if (filters.process_name) params.set('process_name', filters.process_name);

  return useQuery<{ spans: TraceSpan[]; total: number }>({
    queryKey: ['traces', filters],
    queryFn: () => api.get(`/api/traces?${params.toString()}`).then(r => r.data),
    refetchInterval: 15000,
  });
}

export function useTraceDetail(traceId: string) {
  return useQuery<{ trace_id: string; total_spans: number; total_cost_usd: number; total_tokens: number; tree: TraceSpan[]; flat: TraceSpan[] }>({
    queryKey: ['trace-detail', traceId],
    queryFn: () => api.get(`/api/traces/${traceId}`).then(r => r.data),
    enabled: !!traceId,
  });
}
