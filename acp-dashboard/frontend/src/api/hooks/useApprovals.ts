import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { Approval } from '../types';

export function useApprovals() {
  return useQuery<Approval[]>({
    queryKey: ['approvals'],
    queryFn: () => api.get('/api/approvals').then(r => r.data),
    refetchInterval: 30000,
  });
}

export function useApproveAction() {
  const qc = useQueryClient();
  return useMutation({
    // The rationale lands in the audit chain (HITL_APPROVAL_GRANTED row) — a
    // regulator reads it next to the decision. Optional, but the page prompts for it.
    mutationFn: ({ approvalId, rationale }: { approvalId: string; rationale?: string }) =>
      api.post(`/api/approvals/${approvalId}/approve`, { rationale: rationale || '' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['approvals'] }),
  });
}

export function useRejectAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ approvalId, reason }: { approvalId: string; reason: string }) =>
      api.post(`/api/approvals/${approvalId}/reject`, { reason }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['approvals'] }),
  });
}
