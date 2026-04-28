import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';
import type { OnboardingRequest, OnboardingAuditEntry } from '../types';

export function useSubmitOnboarding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      api.post('/api/onboarding', payload).then(r => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['onboarding'] }),
  });
}

export function useOnboardingRequests(status?: string) {
  return useQuery<OnboardingRequest[]>({
    queryKey: ['onboarding', status],
    queryFn: () =>
      api.get(`/api/onboarding${status ? `?status=${status}` : ''}`).then(r => r.data.requests || r.data),
    refetchInterval: 15000,
  });
}

export function useOnboardingRequest(id: string | null) {
  return useQuery<OnboardingRequest>({
    queryKey: ['onboarding', id],
    queryFn: () => api.get(`/api/onboarding/${id}`).then(r => r.data),
    enabled: !!id,
  });
}

export function useBUApprove() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, comments, action }: { id: string; comments?: string; action?: string }) =>
      api.post(`/api/onboarding/${id}/bu-approve`, { comments, action: action || 'approve' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['onboarding'] }),
  });
}

export function useCIOApprove() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, comments, action }: { id: string; comments?: string; action?: string }) =>
      api.post(`/api/onboarding/${id}/cio-approve`, { comments, action: action || 'approve' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['onboarding'] }),
  });
}

export function useVulnReport(id: string | null) {
  return useQuery<Record<string, unknown>>({
    queryKey: ['onboarding', id, 'vuln-report'],
    queryFn: () => api.get(`/api/onboarding/${id}/vuln-report`).then(r => r.data),
    enabled: !!id,
  });
}

export function useAuditTrail(id: string | null) {
  return useQuery<OnboardingAuditEntry[]>({
    queryKey: ['onboarding', id, 'audit-trail'],
    queryFn: () => api.get(`/api/onboarding/${id}/audit-trail`).then(r => {
      const d = r.data;
      if (Array.isArray(d)) return d;
      if (Array.isArray(d?.audit_trail)) return d.audit_trail;
      if (Array.isArray(d?.trail)) return d.trail;
      return [];
    }).catch(() => []),
    enabled: !!id,
    retry: false,
  });
}

// ─── Zip-upload onboarding (v60.1) ────────────────────────────────────────

export function useUploadOnboarding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ codeZip, metadata }: { codeZip: File; metadata: Record<string, unknown> }) => {
      const fd = new FormData();
      fd.append('code_zip', codeZip);
      fd.append('metadata', JSON.stringify(metadata));
      const r = await api.post('/api/onboarding/upload', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      return r.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['onboarding'] }),
  });
}

export function useMarkApplied() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      api.post(`/api/onboarding/${id}/mark-applied`).then(r => r.data),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ['onboarding', id] });
      qc.invalidateQueries({ queryKey: ['onboarding', id, 'pipeline-status'] });
    },
  });
}

export function downloadPatchBundle(id: string, suggestedName?: string) {
  return api.get(`/api/onboarding/${id}/patch-bundle`, { responseType: 'blob' }).then(r => {
    const url = window.URL.createObjectURL(new Blob([r.data]));
    const link = document.createElement('a');
    link.href = url;
    // Prefer Content-Disposition filename if present; fall back to suggestion
    const disposition = (r.headers['content-disposition'] || r.headers['Content-Disposition'] || '') as string;
    const m = /filename="?([^"]+)"?/.exec(disposition);
    link.setAttribute('download', m?.[1] || suggestedName || `acp-patch-${id}.zip`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  });
}

// ─── Sandbox-verify-then-PR pipeline (v60) ────────────────────────────────

export interface PipelineStatus {
  request_id: string;
  status: string;  // SANDBOX_VERIFYING | PR_OPEN | SANDBOX_FAILED | PR_CREATE_FAILED | ...
  applied_branch?: string | null;
  pr_url?: string | null;
  pipeline_run_id?: string | null;
  last_error?: string;
  sandbox_run?: {
    id: string;
    status: string;
    total: number;
    passed: number;
    failed: number;
    skipped: number;
    customer_pytest_total: number;
    customer_pytest_passed: number;
    customer_pytest_failed: number;
  };
}

// Polls every 3s while the pipeline is in a transient state. The query
// disables itself once the request reaches a terminal state (PR_OPEN,
// ACTIVE, AWAITING_SETUP, SANDBOX_FAILED, PR_CREATE_FAILED, REJECTED) —
// the user can manually refresh after retry-pr.
const TRANSIENT_PIPELINE_STATES = new Set(['SANDBOX_VERIFYING', 'APPROVED']);

export function usePipelineStatus(id: string | null, currentStatus?: string) {
  const isTransient = currentStatus ? TRANSIENT_PIPELINE_STATES.has(currentStatus) : true;
  return useQuery<PipelineStatus>({
    queryKey: ['onboarding', id, 'pipeline-status'],
    queryFn: () => api.get(`/api/onboarding/${id}/pipeline-status`).then(r => r.data),
    enabled: !!id,
    refetchInterval: isTransient ? 3000 : false,
    retry: false,
  });
}

export function useRetryPR() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      api.post(`/api/onboarding/${id}/retry-pr`).then(r => r.data),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ['onboarding', id] });
      qc.invalidateQueries({ queryKey: ['onboarding', id, 'pipeline-status'] });
    },
  });
}

export function downloadVulnPdf(id: string) {
  return api.get(`/api/onboarding/${id}/vuln-report-pdf`, { responseType: 'blob' }).then(r => {
    const url = window.URL.createObjectURL(new Blob([r.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `aegis-vuln-report-${id}.pdf`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  });
}
