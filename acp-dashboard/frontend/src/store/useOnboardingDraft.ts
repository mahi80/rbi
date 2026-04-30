/**
 * Zustand store for the Q-synthesized onboarding draft.
 *
 * Q Smart Interview produces a complete proposed config payload. Rather
 * than passing it through the URL (would blow the query-string budget),
 * we stash it in this store. /onboard reads it on mount and pre-fills
 * the form via `form.setFieldsValue(draft)`, then clears the draft so
 * back-navigation doesn't re-apply stale values.
 *
 * Persisted to localStorage so a refresh on /onboard mid-form doesn't
 * lose the Q-suggested values. Cleared explicitly when the user clicks
 * "I'll fill it myself" or after the form is submitted successfully.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

/** The shape mirrors the OnboardAgent form fields. Most are optional —
 *  the synthesizer fills what it knows; the form falls back to its
 *  existing defaults for anything missing. */
export interface OnboardingDraft {
  bu?: string;
  process_name?: string;
  risk_level?: 'LOW' | 'MEDIUM' | 'HIGH';
  criticality?: 'STANDARD' | 'HIGH' | 'CRITICAL' | 'SUPER_CRITICAL';
  autonomy_tier?: 'TIER_1' | 'TIER_2' | 'TIER_3';
  max_iterations?: number;
  token_budget?: number;
  cost_budget?: number;
  bias_threshold?: number;
  latency_target_ms?: number;
  cvss_block_threshold?: number;
  pre_deploy_red_team?: boolean;
  hallucination_threshold?: number;
  injection_sensitivity?: number;
  tool_default_deny?: boolean;
  memory_pii_mode?: 'block' | 'redact' | 'allow';
  memory_retention_days?: number;
  provenance_watermark?: boolean;
  rate_limit_global?: number;
  default_classification?: 'PUBLIC' | 'INTERNAL' | 'CONFIDENTIAL' | 'RESTRICTED';
  cross_bu_consent?: boolean;
  ai_disclosure_enabled?: boolean;
  enabled_controls?: string[];
  compliance_frameworks?: string[];
}

export interface DraftReason {
  field: string;
  why: string;
}

interface OnboardingDraftStore {
  /** The synthesized config — null when no draft is pending. */
  draft: OnboardingDraft | null;
  /** Reasoning cards from the synthesizer ("Why these settings?"). */
  reasoning: DraftReason[];
  /** Profile label ("smooth" | "standard" | "strict") for the banner. */
  profile: string | null;
  /** When true, the OnboardAgent page should also nudge the user into
   *  the EU AI Act classification wizard after they submit. */
  needsEuWizard: boolean;
  /** When the synthesizer matched an Annex III phrase, store it for the
   *  banner so the user knows why we're nudging them to the wizard. */
  annexIiiMatch: string | null;

  setDraft: (
    draft: OnboardingDraft,
    reasoning: DraftReason[],
    profile: string,
    opts?: { needsEuWizard?: boolean; annexIiiMatch?: string | null },
  ) => void;
  clearDraft: () => void;
}

export const useOnboardingDraft = create<OnboardingDraftStore>()(
  persist(
    (set) => ({
      draft: null,
      reasoning: [],
      profile: null,
      needsEuWizard: false,
      annexIiiMatch: null,

      setDraft: (draft, reasoning, profile, opts) =>
        set({
          draft,
          reasoning,
          profile,
          needsEuWizard: !!opts?.needsEuWizard,
          annexIiiMatch: opts?.annexIiiMatch ?? null,
        }),

      clearDraft: () =>
        set({
          draft: null,
          reasoning: [],
          profile: null,
          needsEuWizard: false,
          annexIiiMatch: null,
        }),
    }),
    {
      name: 'aegis_onboarding_draft',
    },
  ),
);
