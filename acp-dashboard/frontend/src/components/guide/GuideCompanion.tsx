/**
 * GuideCompanion — floating, draggable chapter window mounted at app shell
 * level (DashboardLayout). Renders only when useGuideStore.pinned === true,
 * so it survives any <Outlet /> route change. The user can read about a
 * chapter while exploring its destination page.
 *
 * Drag math mirrors FloatingMascot — pointer capture on the drag handle,
 * pointermove updates store position, pointerup releases. clampPosition
 * keeps the window inside the viewport on resize. Position is persisted
 * to localStorage by the store's persist middleware.
 *
 * Z-index 999 so FloatingMascot (z 1000) always wins focus when both are
 * visible — Q chat is the primary mascot, companion is secondary.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useGuideStore } from '../../store/useGuideStore';
import { CHAPTERS } from '../../data/guide_chapters';
import { useGuideStats } from '../../api/hooks/useGuideStats';
import ChapterPanel from './ChapterPanel';

const COMPANION_WIDTH = 380;
const COMPANION_HEIGHT = 600;

function clampPosition(p: { x: number; y: number }) {
  if (typeof window === 'undefined') return p;
  const pad = 8;
  return {
    x: Math.max(pad, Math.min(p.x, window.innerWidth - COMPANION_WIDTH - pad)),
    y: Math.max(pad, Math.min(p.y, window.innerHeight - COMPANION_HEIGHT - pad)),
  };
}

export default function GuideCompanion() {
  const pinned = useGuideStore((s) => s.pinned);
  const currentChapterId = useGuideStore((s) => s.currentChapterId);
  const position = useGuideStore((s) => s.position);
  const setPosition = useGuideStore((s) => s.setPosition);
  const advance = useGuideStore((s) => s.advance);
  const retreat = useGuideStore((s) => s.retreat);
  const togglePin = useGuideStore((s) => s.togglePin);
  const stats = useGuideStats();

  const chapter = useMemo(
    () => CHAPTERS.find((c) => c.id === currentChapterId) ?? CHAPTERS[0],
    [currentChapterId],
  );

  const [dragging, setDragging] = useState(false);
  const dragRef = useRef<{
    startX: number;
    startY: number;
    initialX: number;
    initialY: number;
  } | null>(null);

  const onPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== undefined && e.button !== 0) return;
      (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
      dragRef.current = {
        startX: e.clientX,
        startY: e.clientY,
        initialX: position.x,
        initialY: position.y,
      };
      setDragging(true);
    },
    [position.x, position.y],
  );

  const onPointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const d = dragRef.current;
      if (!d) return;
      setPosition(
        clampPosition({
          x: d.initialX + (e.clientX - d.startX),
          y: d.initialY + (e.clientY - d.startY),
        }),
      );
    },
    [setPosition],
  );

  const onPointerUp = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      dragRef.current = null;
      setDragging(false);
      (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    },
    [],
  );

  // Keep position in bounds on window resize.
  useEffect(() => {
    const onResize = () => {
      const current = useGuideStore.getState().position;
      setPosition(clampPosition(current));
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [setPosition]);

  if (!pinned) return null;

  return (
    <div
      style={{
        position: 'fixed',
        left: position.x,
        top: position.y,
        width: COMPANION_WIDTH,
        height: COMPANION_HEIGHT,
        zIndex: 999, // FloatingMascot is 1000 — Q wins focus when overlapping
        background: 'rgba(14, 15, 22, 0.97)',
        border: '1px solid rgba(99, 102, 241, 0.4)',
        borderRadius: 12,
        boxShadow: '0 12px 48px rgba(0, 0, 0, 0.5)',
        display: 'flex',
        flexDirection: 'column',
        backdropFilter: 'blur(8px)',
      }}
    >
      {/* Drag handle — full-width strip on top. */}
      <div
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        title="Drag to move"
        style={{
          height: 12,
          cursor: dragging ? 'grabbing' : 'grab',
          touchAction: 'none',
          background: dragging
            ? 'rgba(99, 102, 241, 0.4)'
            : 'rgba(99, 102, 241, 0.2)',
          borderTopLeftRadius: 12,
          borderTopRightRadius: 12,
          flexShrink: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 3,
          transition: 'background 0.15s',
        }}
      >
        {/* Three dots — visual affordance for the drag handle. */}
        <span style={{ width: 3, height: 3, borderRadius: 2, background: '#6366f1' }} />
        <span style={{ width: 3, height: 3, borderRadius: 2, background: '#6366f1' }} />
        <span style={{ width: 3, height: 3, borderRadius: 2, background: '#6366f1' }} />
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
        <ChapterPanel
          chapter={chapter}
          stats={stats.data}
          floating
          pinned
          onPrev={retreat}
          onNext={advance}
          onTogglePin={() => togglePin(false)}
          onClose={() => togglePin(false)}
        />
      </div>
    </div>
  );
}
