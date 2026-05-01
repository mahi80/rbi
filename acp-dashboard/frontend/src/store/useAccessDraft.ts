/**
 * Zustand store for the Phase 5b "Access Setup" smart-interview draft.
 *
 * The Access Setup interview produces TWO lists at once:
 *   - login_allowlist_entries — who can sign in (alembic 047)
 *   - user_role_mappings      — what role each signed-in user has (045)
 *
 * /admin/users reads this draft on mount and shows a banner with a
 * single "Apply Q's draft" button that loops both lists into the
 * existing /api/admin/login-allowlist + /api/admin/users endpoints.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface AccessAllowlistEntry {
  entry: string;
  description?: string | null;
}

export type AccessRole = 'developer' | 'bu_head' | 'cio' | 'admin';

export interface AccessRoleMapping {
  email: string;
  role: AccessRole;
  bu_name?: string | null;
}

export interface AccessDraft {
  login_allowlist_entries?: AccessAllowlistEntry[];
  user_role_mappings?: AccessRoleMapping[];
  organization_email_domain?: string;
  access_model?: 'just_me' | 'team' | 'domain' | 'open';
  role_mode?: 'solo' | 'centralised' | 'bu_split';
}

interface AccessReason {
  field: string;
  why: string;
}

interface AccessDraftStore {
  draft: AccessDraft | null;
  reasoning: AccessReason[];
  /** Maps to the access_model — used as a profile label in the banner. */
  profile: string | null;

  setDraft: (draft: AccessDraft, reasoning: AccessReason[], profile: string) => void;
  clearDraft: () => void;
}

export const useAccessDraft = create<AccessDraftStore>()(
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
      name: 'aegis_access_draft',
    },
  ),
);
