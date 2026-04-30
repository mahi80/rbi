/**
 * Guide3D — single-window interactive operator guide.
 *
 * Two-zone, no-scroll stage:
 *
 *   ┌──────────────────────────────────────────────┐
 *   │ HERO: title + tagline                        │
 *   ├────────────────────────────┬─────────────────┤
 *   │                            │                 │
 *   │  3D STAGE                  │  CHAPTER PANEL  │
 *   │  (12 nodes orbit a         │  (selected      │
 *   │   central agent orb)       │   chapter +     │
 *   │                            │   live tile +   │
 *   │   click → updates panel    │   mini preview  │
 *   │                            │   + Q card +    │
 *   │                            │   Open-full CTA)│
 *   │                            │                 │
 *   ├────────────────────────────┴─────────────────┤
 *   │ STATS STRIP (5 live numbers, always visible) │
 *   └──────────────────────────────────────────────┘
 *
 * Clicking a chapter node updates the right panel only — the canvas keeps
 * spinning, the orb keeps glowing. ← / → cycles chapters; Esc deselects.
 * Auto-tour toggle (top-right of canvas) cycles every 8s for demos.
 *
 * The chapter selection + pin state lives in useGuideStore so the floating
 * GuideCompanion (mounted at app shell level) stays in sync with this page.
 * When the companion is pinned, the inline panel hides and a docked-out
 * placeholder takes its place — the user can see the floating window over
 * any other page in the app.
 *
 * "Open full page →" appends ?q=help&from=<chapterId> so the FloatingMascot
 * on the destination page auto-opens with a page-aware Q opener.
 */
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { Spin } from 'antd';
// 3D scene is lazy-split out so the page shell + chapter panel paint
// instantly. Three.js + drei (~500 KB gzipped) downloads in parallel and
// streams in once ready. The placeholder below the import shows a static
// gradient while the canvas loads.
const GuideOrbScene = lazy(() => import('../components/guide/GuideOrbScene'));
import ChapterPanel from '../components/guide/ChapterPanel';
import AutoTourToggle from '../components/guide/AutoTourToggle';
import { useGuideStats } from '../api/hooks/useGuideStats';
import { CHAPTERS, SECTIONS } from '../data/guide_chapters';
import { useGuideStore } from '../store/useGuideStore';

export default function Guide3D() {
  const stats = useGuideStats();
  const liveAgentCount = stats.data?.agents ?? 0;

  // Chapter selection lives in the cross-route store. The 3D scene, the
  // inline panel here, and the Guide tab in the mascot panel all read/write
  // the same currentChapterId so they never disagree.
  const currentChapterId = useGuideStore((s) => s.currentChapterId);
  const setCurrentChapter = useGuideStore((s) => s.setCurrentChapter);
  const advance = useGuideStore((s) => s.advance);
  const retreat = useGuideStore((s) => s.retreat);

  const [autoTour, setAutoTour] = useState(false);

  const selectedChapter = useMemo(
    () => CHAPTERS.find((c) => c.id === currentChapterId) ?? CHAPTERS[0],
    [currentChapterId],
  );

  // Keyboard shortcuts — scoped to this page.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Don't capture keys when the user is typing in the Q card input.
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        advance();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        retreat();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [advance, retreat]);

  return (
    <div
      style={{
        background:
          'linear-gradient(180deg, #0a0b10 0%, #14151c 80%, #1a1d2e 100%)',
        height: 'calc(100vh - 64px)',
        margin: '-24px',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
      }}
    >
      {/* ── HERO HEAD ───────────────────────────────────────── */}
      <div
        style={{
          padding: '14px 28px 8px',
          color: '#e2e5ed',
          flexShrink: 0,
        }}
      >
        <div style={{ fontSize: 11, color: '#9096ab', letterSpacing: 1.5 }}>
          AEGIS · ACP GOVERNANCE PLATFORM
        </div>
        <div
          style={{
            fontSize: 22,
            fontWeight: 700,
            color: '#ffffff',
            marginTop: 2,
            lineHeight: 1.2,
          }}
        >
          The interactive operator guide
        </div>
        <div style={{ fontSize: 12, color: '#9096ab', marginTop: 2 }}>
          Click any orbiting node — the panel updates without leaving the
          guide. ← / → to cycle. Q tags along when you click "Open full page".
        </div>
      </div>

      {/* ── TWO-ZONE STAGE ──────────────────────────────────── */}
      <div
        style={{
          flex: 1,
          display: 'flex',
          minHeight: 0,
          padding: '0 16px',
          gap: 14,
        }}
      >
        {/* 3D canvas — left zone */}
        <div
          style={{
            flex: '1 1 60%',
            minWidth: 0,
            position: 'relative',
            border: '1px solid rgba(99, 102, 241, 0.25)',
            borderRadius: 12,
            overflow: 'hidden',
          }}
        >
          <Suspense fallback={<GuideScenePlaceholder />}>
            <GuideOrbScene
              sections={SECTIONS}
              selectedId={currentChapterId}
              liveAgentCount={liveAgentCount}
              onSelect={setCurrentChapter}
            />
          </Suspense>
          <AutoTourToggle
            enabled={autoTour}
            onToggle={setAutoTour}
            onTick={advance}
          />
        </div>

        {/* Chapter panel — right zone, always visible on /guide. The mascot
            panel's Guide tab is a separate surface for off-page navigation. */}
        <div
          style={{
            flex: '0 0 420px',
            minWidth: 360,
            maxWidth: 480,
            display: 'flex',
            flexDirection: 'column',
          }}
        >
          <ChapterPanel chapter={selectedChapter} stats={stats.data} />
        </div>
      </div>

      {/* ── STATS STRIP (always visible) ───────────────────── */}
      <div
        style={{
          flexShrink: 0,
          display: 'flex',
          alignItems: 'center',
          gap: 24,
          padding: '12px 28px 14px',
          color: '#e2e5ed',
          borderTop: '1px solid rgba(99, 102, 241, 0.15)',
          background: 'rgba(10, 11, 16, 0.6)',
          flexWrap: 'nowrap',
          overflow: 'hidden',
        }}
      >
        <FooterStat label="Production agents" value={stats.data?.agents} loading={stats.isLoading} />
        <FooterStat label="Controls" value={stats.data?.controls} loading={stats.isLoading} />
        <FooterStat
          label="EU AI Act high-risk"
          value={stats.data?.euAiActHighRisk}
          loading={stats.isLoading}
          highlight
        />
        <FooterStat
          label="Audit-ready (≥85%)"
          value={
            stats.data
              ? `${stats.data.euAiActAuditReady}/${stats.data.euAiActHighRisk || 0}`
              : undefined
          }
          loading={stats.isLoading}
        />
        <FooterStat label="Pending approvals" value={stats.data?.pendingApprovals} loading={stats.isLoading} />
        <div style={{ flex: 1 }} />
        <div
          style={{
            fontSize: 11,
            color: '#9096ab',
            whiteSpace: 'nowrap',
            display: 'flex',
            alignItems: 'center',
            gap: 14,
          }}
        >
          <span>← / → cycle</span>
          <span style={{ opacity: 0.4 }}>·</span>
          <span>Click a sphere to open it</span>
          <span style={{ opacity: 0.4 }}>·</span>
          <span>Q lives in the bottom-right mascot</span>
        </div>
      </div>
    </div>
  );
}

function GuideScenePlaceholder() {
  // Static placeholder shown while the 3D bundle (three.js + drei,
  // ~500 KB gzipped) is still streaming in. Mirrors the canvas's dark
  // background so the page doesn't flash white. Disappears the moment
  // GuideOrbScene resolves — usually <1s on a warm cache.
  return (
    <div
      style={{
        width: '100%',
        height: '100%',
        background:
          'radial-gradient(circle at 50% 50%, #1a1d2e 0%, #0a0b10 70%)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        color: '#9096ab',
        fontSize: 12,
        gap: 16,
      }}
    >
      <div
        style={{
          width: 80,
          height: 80,
          borderRadius: 40,
          background: 'radial-gradient(circle, #6366f1 0%, transparent 70%)',
          opacity: 0.6,
          animation: 'guideOrbPulse 2s ease-in-out infinite',
        }}
      />
      <div>Loading 3D scene…</div>
      <style>
        {`@keyframes guideOrbPulse {
          0%, 100% { transform: scale(1); opacity: 0.5; }
          50% { transform: scale(1.15); opacity: 0.85; }
        }`}
      </style>
    </div>
  );
}

function FooterStat({
  label,
  value,
  loading,
  highlight,
}: {
  label: string;
  value: string | number | undefined;
  loading?: boolean;
  highlight?: boolean;
}) {
  return (
    <div style={{ minWidth: 100 }}>
      <div
        style={{
          fontSize: 10,
          color: '#9096ab',
          letterSpacing: 0.6,
          textTransform: 'uppercase',
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontSize: 18,
          fontWeight: 700,
          color: highlight ? '#fa541c' : '#ffffff',
          marginTop: 1,
        }}
      >
        {loading ? <Spin size="small" /> : (value ?? '—')}
      </div>
    </div>
  );
}
