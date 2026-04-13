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
