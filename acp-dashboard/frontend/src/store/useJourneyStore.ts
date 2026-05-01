/**
 * Zustand store for the Q journey conductor (Phase 5a).
 *
 * Tracks which journey the user is following + a cached snapshot of the
 * latest computed state (steps with done/in_progress/pending status).
 * State is recomputed from the backend live; the cache exists so the
 * UI doesn't flicker between fetches.
 *
 * activeJourneyId is persisted to localStorage so refreshing the
 * dashboard mid-journey doesn't drop the user's context. The state
 * itself isn't persisted — always fetched fresh on first use.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export type StepType = 'auto' | 'guided' | 'directed';
export type StepStatus = 'done' | 'in_progress' | 'pending';

export interface JourneyStep {
  id: string;
  title: string;
  type: StepType;
  chapter_id: string | null;
  href: string;
  interview_chapter: string | null;
  summary: string;
  status: StepStatus;
}

export interface JourneyState {
  journey_id: string;
  title: string;
  description: string;
  steps: JourneyStep[];
  current_step_index: number;
  completed_count: number;
  total_count: number;
  complete: boolean;
  error?: string;
}

interface JourneyStore {
  /** Which journey the user is following. Default = first-agent-live. */
  activeJourneyId: string;
  /** Latest state snapshot from the backend; null until first fetch. */
  state: JourneyState | null;
  /** Whether the user has dismissed the journey UI for this session. */
  dismissed: boolean;

  setActiveJourney: (id: string) => void;
  setState: (state: JourneyState) => void;
  dismiss: () => void;
  resume: () => void;
}

export const useJourneyStore = create<JourneyStore>()(
  persist(
    (set) => ({
      activeJourneyId: 'first-agent-live',
      state: null,
      dismissed: false,

      setActiveJourney: (id) => set({ activeJourneyId: id, dismissed: false }),
      setState: (state) => set({ state }),
      dismiss: () => set({ dismissed: true }),
      resume: () => set({ dismissed: false }),
    }),
    {
      name: 'aegis_journey_store',
      // Only persist the choice of journey + dismiss flag — never the
      // step states (always fetch fresh; we don't want stale "done"
      // markers if data changes outside the dashboard).
      partialize: (s) => ({
        activeJourneyId: s.activeJourneyId,
        dismissed: s.dismissed,
      }),
    },
  ),
);
