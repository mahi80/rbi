/**
 * Zustand store for the Q-synthesized organisation-setup draft (Phase 3).
 *
 * Mirrors useOnboardingDraft but for /organization. The Q smart-interview
 * for the Organization Setup chapter produces a draft org config (industry,
 * jurisdictions, frameworks, starter BUs); RegisterOrganization reads it
 * on mount and either auto-applies or lets the user accept/reject.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface OrgStarterProcess {
  name: string;
  code: string;
  risk_default: string;
  owner_email: string;
  budget_per_agent: number;
  active: boolean;
  sub_processes: string[];
}

export interface OrgStarterBU {
  name: string;
  code: string;
  region: string;
  active: boolean;
  annual_budget: number;
  currency: string;
  cost_center: string;
  processes: OrgStarterProcess[];
}

export interface OrgDraft {
  organization_name?: string;
  industry?: string;
  primary_regulator?: string;
  regions?: string[];
  compliance_frameworks?: string[];
  starter_business_units?: OrgStarterBU[];
}

interface OrgReason {
  field: string;
  why: string;
}

interface OrgDraftStore {
  draft: OrgDraft | null;
  reasoning: OrgReason[];
  profile: string | null;  // industry label

  setDraft: (draft: OrgDraft, reasoning: OrgReason[], profile: string) => void;
  clearDraft: () => void;
}

export const useOrgDraft = create<OrgDraftStore>()(
  persist(
    (set) => ({
      draft: null,
      reasoning: [],
      profile: null,

      setDraft: (draft, reasoning, profile) =>
        set({ draft, reasoning, profile }),

      clearDraft: () =>
        set({ draft: null, reasoning: [], profile: null }),
    }),
    {
      name: 'aegis_org_draft',
    },
  ),
);
