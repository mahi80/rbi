/**
 * ChapterPanel — single-chapter detail pane shown either inline on /guide
 * or wrapped inside the Guide tab of the mascot panel.
 *
 * Composition top-to-bottom:
 *   - Header strip: ← Prev | "Code · Chapter N of 12" | Next →
 *   - Big chapter header (code badge + title + icon)
 *   - Live data tile (real number from useGuideStats)
 *   - 3-line blurb
 *   - Optional inline mini-preview widget
 *   - Q narrator card (inline mode only — when floating, the Chat tab
 *     of the mascot panel handles Q dialogue, no need for a duplicate)
 *   - Context-aware bottom CTA:
 *       - if NOT on chapter.href → "Go to <cta>" (navigates + opens Guide tab)
 *       - if already on chapter.href → "Done — Next: <next chapter>"
 *         (advances chapter + navigates to its href; gives the user a clear
 *          forward path through onboarding)
 */
import { useNavigate, useLocation } from 'react-router-dom';
import { useMemo } from 'react';
import { Button, Statistic, Tooltip } from 'antd';
import {
  ArrowRightOutlined,
  CheckCircleFilled,
  LeftOutlined,
  RightOutlined,
  ThunderboltFilled,
} from '@ant-design/icons';
import ChapterQCard from './ChapterQCard';
import QSmartInterview from './QSmartInterview';
import {
  CompliancePreview,
  CyberRiskPreview,
  OnboardPreview,
  SimulationPreview,
} from './MiniPreviews';
import type { GuideStats } from '../../api/hooks/useGuideStats';
import { CHAPTER_Q_PROMPTS } from '../../data/chapter_q_prompts';
import { CHAPTERS, type ChapterCard } from '../../data/guide_chapters';
import { useGuideStore } from '../../store/useGuideStore';

// Chapter IDs where Q's smart-interview configurator is available, mapped
// to the backend chapter key for the question tree.
// Phase 1 added 'onboard'. Phase 3 added 'organization-setup'.
const SMART_INTERVIEW_CHAPTERS: Record<string, 'onboard' | 'organization-setup'> = {
  'onboard': 'onboard',
  'organization-setup': 'organization-setup',
};

// Re-export ChapterCard for any legacy importers.
export type { ChapterCard };

interface Props {
  chapter: ChapterCard;
  stats: GuideStats | undefined;
  /** Render without surrounding card chrome — for use inside the mascot's
   *  Guide tab. Also drops the embedded Q card (redundant with Chat tab). */
  floating?: boolean;
  /** When provided, header strip shows Prev/Next buttons. */
  onPrev?: () => void;
  onNext?: () => void;
}

function renderMiniPreview(
  chapterId: string,
  stats: GuideStats | undefined,
): React.ReactNode {
  switch (chapterId) {
    case 'onboard':
      return <OnboardPreview agents={stats?.agents ?? 0} />;
    case 'simulation':
      return <SimulationPreview scenario="approved" />;
    case 'compliance':
      return (
        <CompliancePreview
          highRisk={stats?.euAiActHighRisk ?? 0}
          auditReady={stats?.euAiActAuditReady ?? 0}
          unclassified={stats?.euAiActUnclassified ?? 0}
        />
      );
    case 'cyber-risk':
      return <CyberRiskPreview score={stats?.cyberRiskAvg ?? null} />;
    default:
      return null;
  }
}

export default function ChapterPanel({
  chapter,
  stats,
  floating = false,
  onPrev,
  onNext,
}: Props) {
  const navigate = useNavigate();
  const location = useLocation();
  const stat = chapter.stat ? chapter.stat(stats) : undefined;
  const qPrompts = CHAPTER_Q_PROMPTS[chapter.id];
  const preview = renderMiniPreview(chapter.id, stats);
  const totalChapters = CHAPTERS.length;

  // Smart-interview mode — when active, replaces the chapter content with
  // Q's conversational configurator. Phase 5b lifted this to useGuideStore
  // so NextStepCard (in the journey UI) can also open the interview for
  // chapters that don't have a 🪄 button on a chapter card (e.g.
  // 'access-setup' lives in Admin, not in the 12-chapter list).
  const interviewChapterFromStore = useGuideStore((s) => s.interviewChapter);
  const setInterviewChapterStore = useGuideStore((s) => s.setInterviewChapter);
  const interviewChapterKey = SMART_INTERVIEW_CHAPTERS[chapter.id];
  const smartInterviewAvailable = !!interviewChapterKey;
  // Treat as showing the interview if the store has any interview chapter set.
  const showInterview = interviewChapterFromStore !== null;
  const activeInterviewChapter = interviewChapterFromStore;

  // Are we already on this chapter's destination? If so, show "Done →
  // Next chapter" instead of "Go to {cta}". The next-chapter pointer
  // gives the user a clear forward path through onboarding.
  const onChapterPage = location.pathname === chapter.href;
  const nextChapter = useMemo(() => {
    const idx = CHAPTERS.findIndex((c) => c.id === chapter.id);
    return CHAPTERS[(idx + 1) % CHAPTERS.length];
  }, [chapter.id]);

  const goToCurrentChapter = () => {
    // Open the mascot panel on the Guide tab so the chapter content
    // travels with the user; ?q=help wakes the mascot's auto-opener.
    useGuideStore.getState().setActiveTab('guide');
    navigate(`${chapter.href}?q=help&tab=guide&from=${chapter.id}`);
  };

  const completeAndNext = () => {
    // Advance the store so the panel + 3D scene + Guide tab all reflect
    // the next chapter, then navigate to its destination so the user keeps
    // moving through onboarding without a context switch.
    const store = useGuideStore.getState();
    store.setCurrentChapter(nextChapter.id);
    store.setActiveTab('guide');
    navigate(`${nextChapter.href}?q=help&tab=guide&from=${nextChapter.id}`);
  };

  // Smart-interview takes over the panel content when active. Same outer
  // chrome (so Prev/Next chapter ribbon stays visible) but the body is
  // QSmartInterview's chat bubbles instead of the chapter detail.
  if (showInterview && floating && activeInterviewChapter) {
    return (
      <div
        key={`${activeInterviewChapter}-interview`}
        style={{
          background: 'transparent',
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          color: '#0f172a',
        }}
      >
        <QSmartInterview
          chapter={activeInterviewChapter}
          onExit={() => setInterviewChapterStore(null)}
        />
      </div>
    );
  }

  return (
    <div
      key={chapter.id} // remount on chapter change → fresh cross-fade
      style={{
        background: floating ? 'transparent' : 'rgba(14, 15, 22, 0.92)',
        border: floating ? 'none' : '1px solid rgba(99, 102, 241, 0.3)',
        borderRadius: floating ? 0 : 12,
        padding: floating ? '14px 18px 18px' : 24,
        height: '100%',
        overflowY: 'auto',
        animation: 'chapterFadeIn 280ms ease-out',
        display: 'flex',
        flexDirection: 'column',
        color: floating ? '#0f172a' : undefined,
      }}
    >
      {/* ── Header strip: Prev / chapter ribbon / Next ── */}
      {(onPrev || onNext) && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            marginBottom: 14,
            paddingBottom: 10,
            borderBottom: floating
              ? '1px solid rgba(15, 23, 42, 0.08)'
              : '1px solid rgba(99, 102, 241, 0.18)',
          }}
        >
          {onPrev && (
            <Tooltip title="Previous chapter (←)">
              <Button
                icon={<LeftOutlined />}
                size="small"
                type="text"
                onClick={onPrev}
                style={{ color: floating ? '#475569' : '#9096ab' }}
              />
            </Tooltip>
          )}
          <div
            style={{
              fontSize: 11,
              color: floating ? '#475569' : '#9096ab',
              letterSpacing: 0.5,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              flex: 1,
              minWidth: 0,
              textAlign: 'center',
            }}
          >
            <span style={{ color: chapter.color, fontWeight: 700 }}>
              {chapter.code}
            </span>
            {' · '}Chapter {chapter.num} of {totalChapters}
          </div>
          {onNext && (
            <Tooltip title="Next chapter (→)">
              <Button
                icon={<RightOutlined />}
                size="small"
                type="text"
                onClick={onNext}
                style={{ color: floating ? '#475569' : '#9096ab' }}
              />
            </Tooltip>
          )}
        </div>
      )}

      {/* Big chapter header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 6 }}>
        <div
          style={{
            width: 44,
            height: 44,
            borderRadius: 22,
            background: chapter.color,
            color: '#0a0b10',
            fontSize: 14,
            fontWeight: 700,
            letterSpacing: 0.5,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          {chapter.code}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            style={{
              fontSize: 11,
              color: floating ? '#64748b' : '#9096ab',
              letterSpacing: 1.2,
              textTransform: 'uppercase',
            }}
          >
            Chapter {chapter.num}
          </div>
          <div
            style={{
              color: floating ? '#0f172a' : '#ffffff',
              fontSize: 20,
              fontWeight: 600,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <span style={{ color: chapter.color }}>{chapter.icon}</span>
            {chapter.title}
          </div>
        </div>
      </div>

      {/* Live data tile */}
      {stat && (
        <div
          style={{
            background: floating ? 'rgba(99, 102, 241, 0.06)' : 'rgba(99, 102, 241, 0.08)',
            border: floating
              ? '1px solid rgba(99, 102, 241, 0.18)'
              : '1px solid rgba(99, 102, 241, 0.2)',
            borderRadius: 6,
            padding: '10px 14px',
            margin: '14px 0',
          }}
        >
          <Statistic
            title={
              <span style={{ color: floating ? '#64748b' : '#9096ab', fontSize: 11 }}>
                {stat.label}
              </span>
            }
            value={stat.value}
            valueStyle={{
              color: stat.color || (floating ? '#0f172a' : '#e2e5ed'),
              fontSize: 24,
              fontWeight: 600,
            }}
          />
        </div>
      )}

      {/* Blurb */}
      <p
        style={{
          color: floating ? '#475569' : '#c7cad6',
          fontSize: 13,
          lineHeight: 1.6,
          margin: '0 0 12px',
        }}
      >
        {chapter.blurb}
      </p>

      {/* Optional mini preview */}
      {preview}

      {/* Q narrator card — inline mode only. When floating inside the mascot
          panel, the user can switch to the Chat tab for Q dialogue, no need
          for an embedded duplicate. */}
      {!floating && qPrompts && (
        <ChapterQCard chapterId={chapter.id} prompts={qPrompts} />
      )}

      {/* Q smart-interview — only in floating mode + chapters that support it. */}
      {smartInterviewAvailable && floating && interviewChapterKey && (
        <div style={{ marginTop: 14 }}>
          <Tooltip title="Q interviews you in 3-5 questions and pre-fills the form with the right tier, controls, and budget for your use case.">
            <Button
              block
              icon={<ThunderboltFilled />}
              onClick={() => setInterviewChapterStore(interviewChapterKey)}
              style={{
                background: 'rgba(99, 102, 241, 0.08)',
                border: '1.5px dashed rgba(99, 102, 241, 0.5)',
                color: '#6366f1',
                fontWeight: 600,
                height: 'auto',
                padding: '10px 14px',
                whiteSpace: 'normal',
                textAlign: 'left',
              }}
            >
              <div style={{ fontWeight: 700 }}>🪄 Help me configure</div>
              <div style={{ fontSize: 11, color: '#64748b', fontWeight: 400 }}>
                Q asks 3-5 questions and drafts the form for you
              </div>
            </Button>
          </Tooltip>
        </div>
      )}

      {/* Bottom CTA — context-aware */}
      <div style={{ marginTop: smartInterviewAvailable && floating ? 8 : 'auto', paddingTop: 14 }}>
        {onChapterPage ? (
          <Tooltip
            title={`Mark this chapter complete and continue to ${nextChapter.title}`}
          >
            <Button
              type="primary"
              block
              icon={<CheckCircleFilled />}
              onClick={completeAndNext}
              style={{
                background: '#16a34a',
                borderColor: '#16a34a',
                color: '#fff',
                fontWeight: 600,
              }}
            >
              Done — Next: {nextChapter.title}
            </Button>
          </Tooltip>
        ) : (
          <Tooltip title={`Open ${chapter.href} — Q tags along on the Guide tab`}>
            <Button
              type="primary"
              block
              icon={<ArrowRightOutlined />}
              onClick={goToCurrentChapter}
              style={{
                background: chapter.color,
                borderColor: chapter.color,
                color: '#0a0b10',
                fontWeight: 600,
              }}
            >
              {chapter.cta}
            </Button>
          </Tooltip>
        )}
      </div>

      {/* Cross-fade keyframe */}
      <style>
        {`@keyframes chapterFadeIn {
          from { opacity: 0; transform: translateY(8px); }
          to   { opacity: 1; transform: translateY(0); }
        }`}
      </style>
    </div>
  );
}
