import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';

/**
 * useQPageOpener — when a page mounts with `?q=help`, this hook fires a
 * `q:auto-open` event the FloatingMascot listens for. The mascot opens
 * its chat panel and pre-seeds a page-aware opener prompt.
 *
 * The opener text is supplied by the source page (the guide chapter
 * "Open full page →" button passes `?q=help&from=<chapterId>` so the
 * mascot can look up the right pageOpener from CHAPTER_Q_PROMPTS).
 *
 * Mounted once at the top of FloatingMascot; safe to call from anywhere
 * else too — events are idempotent (we only fire on the first mount per
 * URL).
 */
export function useQPageOpener() {
  const location = useLocation();

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('q') !== 'help') return;
    const fromChapter = params.get('from') || '';
    // Optional: which tab to show ('chat' | 'guide' | 'watch'). Falls back
    // to whatever the store last persisted (default 'chat').
    const tab = params.get('tab') || '';
    // Defer to next tick so the destination page has a chance to mount
    // its data hooks before the mascot tries to open.
    const t = setTimeout(() => {
      window.dispatchEvent(
        new CustomEvent('q:auto-open', {
          detail: {
            chapterId: fromChapter,
            pathname: location.pathname,
            tab,
          },
        }),
      );
    }, 250);
    return () => clearTimeout(t);
  }, [location.search, location.pathname]);
}
