/**
 * Zustand store for the floating GuideCompanion.
 *
 * The companion lives at app shell level (mounted in DashboardLayout) so it
 * survives route changes. State is shared with Guide3D via this store so the
 * inline chapter panel and the floating companion stay in sync.
 *
 *   pinned   — when true, the companion is rendered as a draggable floating
 *              window over the current page; survives route navigations.
 *   currentChapterId — which of the 12 chapters is selected.
 *
 * The Guide3D page also writes to this store, so navigating away from /guide
 * with the companion pinned keeps showing the chapter the user was on.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { CHAPTERS } from '../data/guide_chapters';

interface GuideStore {
  currentChapterId: string;
  pinned: boolean;
  /** Position of the floating companion. Persisted across reloads. */
  position: { x: number; y: number };

  setCurrentChapter: (id: string) => void;
  advance: () => void;
  retreat: () => void;
  togglePin: (next?: boolean) => void;
  closeCompanion: () => void;
  setPosition: (p: { x: number; y: number }) => void;
}

const DEFAULT_POSITION = { x: 24, y: 80 };

export const useGuideStore = create<GuideStore>()(
  persist(
    (set, get) => ({
      currentChapterId: CHAPTERS[0].id,
      pinned: false,
      position: DEFAULT_POSITION,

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

      togglePin: (next) =>
        set((s) => ({ pinned: typeof next === 'boolean' ? next : !s.pinned })),

      closeCompanion: () => set({ pinned: false }),

      setPosition: (p) => set({ position: p }),
    }),
    {
      name: 'aegis_guide_store',
      // Only persist position + currentChapterId — pinned state defaults
      // back to false on a fresh page load (companion auto-closes when the
      // browser tab is reopened, less surprising).
      partialize: (s) => ({
        currentChapterId: s.currentChapterId,
        position: s.position,
      }),
    },
  ),
);
