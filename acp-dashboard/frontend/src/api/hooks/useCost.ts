import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../client';

export interface CostByAgent {
  name: string;
  bu: string;
  cost_usd: number;
  cost_budget: number;
  status: string;
}

export interface CostByBU {
  bu: string;
  cost_usd: number;
  agent_count: number;
}

export interface CostByDay {
  day: string;
  cost: number;
}

export interface LicenseInfo {
  valid: boolean;
  tier: string;
  customer: string;
  max_agents: number;
  days_remaining: number;
}

export interface CostSummary {
  total_cost_usd: number;
  agent_count: number;
  cost_by_agent: CostByAgent[];
  cost_by_bu: CostByBU[];
  cost_by_day: CostByDay[];
  license: LicenseInfo;
}

export interface LicenseStatus {
  valid: boolean;
  tier: string;
  customer: string;
  license_id: string;
  max_agents: number;
  agents_used: number;
  agents_remaining: number;
  features: string[];
  controls_enabled: number;
  allowed_bus: string[];
  days_remaining: number;
  last_checked: number;
  org_fingerprint: string;
  expiry?: string;
}

export function useCostSummary() {
  return useQuery<CostSummary>({
    queryKey: ['cost-summary'],
    queryFn: () => api.get('/api/cost/summary').then(r => r.data),
    refetchInterval: 30000,
  });
}

export function useLicense() {
  return useQuery<LicenseStatus>({
    queryKey: ['license'],
    queryFn: () => api.get('/api/license').then(r => r.data),
    refetchInterval: 60000,
  });
}

export function useActivateLicense() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (licenseKey: string) =>
      api.post('/api/license/activate', { license_key: licenseKey }).then(r => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['license'] }),
  });
}
