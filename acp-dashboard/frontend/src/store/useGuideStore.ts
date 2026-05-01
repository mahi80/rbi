/**
 * Zustand store for cross-route guide state. The Guide tab in the mascot
 * panel and the inline panel on /guide both read/write here so they stay
 * in sync — and so navigating away from /guide doesn't drop the chapter
 * the user was reading.
 *
 *   currentChapterId — which of the 12 chapters is selected.
 *   activeTab        — which tab the mascot panel should show on next open.
 *                      'guide' means "the user wants to read a chapter";
 *                      the "Open full page" CTA on /guide sets this and
 *                      navigates so the panel auto-opens on the right tab.
 *
 * Both fields are persisted to localStorage under `aegis_guide_store` so
 * the user's last context survives a page reload.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { CHAPTERS } from '../data/guide_chapters';

export type GuidePanelTab = 'chat' | 'watch' | 'guide';

/** Smart-interview chapter keys. Phase 5b adds 'access-setup' and
 *  Phase 5c adds 'ai-policy' — both have no 12-chapter card and are
 *  only reachable via the journey's NextStepCard, so we lift the
 *  interview-trigger here. */
export type InterviewChapter =
  | 'onboard'
  | 'organization-setup'
  | 'access-setup'
  | 'ai-policy'
  | null;

interface GuideStore {
  currentChapterId: string;
  activeTab: GuidePanelTab;
  /** When non-null, the Guide tab renders QSmartInterview for this
   *  chapter instead of the normal ChapterPanel content. Set by the
   *  🪄 button on a chapter or by NextStepCard for GUIDED journey
   *  steps. Null when the interview isn't active. NOT persisted —
   *  always starts null on a fresh tab open. */
  interviewChapter: InterviewChapter;

  setCurrentChapter: (id: string) => void;
  advance: () => void;
  retreat: () => void;
  setActiveTab: (tab: GuidePanelTab) => void;
  setInterviewChapter: (chapter: InterviewChapter) => void;
}

export const useGuideStore = create<GuideStore>()(
  persist(
    (set, get) => ({
      currentChapterId: CHAPTERS[0].id,
      activeTab: 'chat',
      interviewChapter: null,

      setCurrentChapter: (id) => set({ currentChapterId: id }),

      advance: () => {
        const { currentChapterId } = get();
        const idx = CHAPTERS.findIndex((c) => c.id === currentChapterId);
        const next = (idx + 1) % CHAPTERS.length;
        set({ currentChapterId: CHAPTERS[next].id });
      },

      retreat: () => {
        const { currentChapterId } = get();
        const idx = CHAPTERS.findIndex((c) => c.id === currentChapterId);
        const next = (idx - 1 + CHAPTERS.length) % CHAPTERS.length;
        set({ currentChapterId: CHAPTERS[next].id });
      },

      setActiveTab: (tab) => set({ activeTab: tab }),
      setInterviewChapter: (chapter) => set({ interviewChapter: chapter }),
    }),
    {
      name: 'aegis_guide_store',
      partialize: (s) => ({
        currentChapterId: s.currentChapterId,
        activeTab: s.activeTab,
        // interviewChapter intentionally NOT persisted — fresh tab opens
        // shouldn't auto-resurrect an interview the user might have
        // forgotten about.
      }),
    },
  ),
);
