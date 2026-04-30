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

interface GuideStore {
  currentChapterId: string;
  activeTab: GuidePanelTab;

  setCurrentChapter: (id: string) => void;
  advance: () => void;
  retreat: () => void;
  setActiveTab: (tab: GuidePanelTab) => void;
}

export const useGuideStore = create<GuideStore>()(
  persist(
    (set, get) => ({
      currentChapterId: CHAPTERS[0].id,
      activeTab: 'chat',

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
    }),
    {
      name: 'aegis_guide_store',
      partialize: (s) => ({
        currentChapterId: s.currentChapterId,
        activeTab: s.activeTab,
      }),
    },
  ),
);
