/**
 * Zustand store for the Phase 5c "AI Policy" smart-interview draft.
 *
 * The AI Policy interview produces a complete board-ready policy
 * payload (title, body_md, jurisdictions, scope/risk_appetite/
 * operational_safeguards/consumer_protection/liability_framework).
 *
 * /ai-policy reads this draft on mount and shows a banner with a
 * single "Apply Q's draft" button that POSTs to the existing
 * /api/ai-policy endpoint. Status starts as 'draft' — operator
 * clicks "Submit for board approval" on /ai-policy → status flips
 * to 'board_approved' → R001 NO_POLICY_EXISTS hard prereq satisfied.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface AiPolicyDraft {
  title?: string;
  version?: string;
  bu?: string;
  status?: 'draft' | 'board_approved' | 'superseded';
  body_md?: string;
  jurisdictions?: string[];
  scope?: Record<string, unknown>;
  risk_appetite?: Record<string, unknown>;
  operational_safeguards?: Record<string, unknown>;
  consumer_protection?: Record<string, unknown>;
  liability_framework?: Record<string, unknown>;
}

interface PolicyReason {
  field: string;
  why: string;
}

interface AiPolicyDraftStore {
  draft: AiPolicyDraft | null;
  reasoning: PolicyReason[];
  /** Maps to policy_scope ('org_wide' | 'per_bu') — used as a profile
   *  label in the banner. */
  profile: string | null;

  setDraft: (draft: AiPolicyDraft, reasoning: PolicyReason[], profile: string) => void;
  clearDraft: () => void;
}

export const useAiPolicyDraft = create<AiPolicyDraftStore>()(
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
      name: 'aegis_ai_policy_draft',
    },
  ),
);
