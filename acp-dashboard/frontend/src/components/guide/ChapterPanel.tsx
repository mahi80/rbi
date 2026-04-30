/**
 * ChapterPanel — single-chapter detail pane shown either inline on /guide
 * or wrapped inside the floating GuideCompanion that follows the user
 * across route changes.
 *
 * Composition top-to-bottom:
 *   - Header strip: ← Prev | Chapter N of 12 — title | Next → | (📌 ✕ if floating)
 *   - Section number + title + icon
 *   - Live data tile (real number from useGuideStats — agents, controls, etc.)
 *   - 3-line blurb
 *   - Optional inline mini-preview widget
 *   - Embedded Q narrator card (ChapterQCard) — opener + 3 starter prompts +
 *     free-form input. Powered by the existing /ai/ask endpoint.
 *   - "Open full page →" button — auto-pins the companion so it tags along
 *     to the destination page; appends ?q=help so FloatingMascot also
 *     auto-opens Q chat there.
 */
import { useNavigate } from 'react-router-dom';
import { Button, Statistic, Tooltip } from 'antd';
import {
  ArrowRightOutlined,
  LeftOutlined,
  RightOutlined,
  PushpinFilled,
  CloseOutlined,
} from '@ant-design/icons';
import ChapterQCard from './ChapterQCard';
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

// Re-export ChapterCard for any legacy importers.
export type { ChapterCard };

interface Props {
  chapter: ChapterCard;
  stats: GuideStats | undefined;
  /** Render without surrounding card chrome — for use inside GuideCompanion. */
  floating?: boolean;
  /** When provided, header strip shows Prev/Next buttons. */
  onPrev?: () => void;
  onNext?: () => void;
  /** When floating, show pin + close controls in the header. */
  pinned?: boolean;
  onTogglePin?: () => void;
  onClose?: () => void;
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
  onTogglePin,
  onClose,
}: Props) {
  const navigate = useNavigate();
  const stat = chapter.stat ? chapter.stat(stats) : undefined;
  const qPrompts = CHAPTER_Q_PROMPTS[chapter.id];
  const preview = renderMiniPreview(chapter.id, stats);
  const totalChapters = CHAPTERS.length;

  const onOpenFull = () => {
    // Auto-pin so the companion follows the user to the destination page.
    // ?q=help tells FloatingMascot on the destination to auto-open chat.
    // ?from=<chapterId> lets it look up the right pageOpener message.
    useGuideStore.getState().togglePin(true);
    navigate(`${chapter.href}?q=help&from=${chapter.id}`);
  };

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
      }}
    >
      {/* ── Header strip: Prev / chapter ribbon / Next  +  pin / close (floating) ── */}
      {(onPrev || onNext || floating) && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
            marginBottom: 14,
            paddingBottom: 10,
            borderBottom: '1px solid rgba(99, 102, 241, 0.18)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flex: 1, minWidth: 0 }}>
            {onPrev && (
              <Tooltip title="Previous chapter (←)">
                <Button
                  icon={<LeftOutlined />}
                  size="small"
                  type="text"
                  onClick={onPrev}
                  style={{ color: '#9096ab' }}
                />
              </Tooltip>
            )}
            <div
              style={{
                fontSize: 11,
                color: '#9096ab',
                letterSpacing: 0.5,
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                flex: 1,
                minWidth: 0,
                textAlign: 'center',
              }}
            >
              <span style={{ color: chapter.color, fontWeight: 600 }}>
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
                  style={{ color: '#9096ab' }}
                />
              </Tooltip>
            )}
          </div>
          {floating && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              {onTogglePin && (
                <Tooltip title="Dock back to /guide">
                  <Button
                    icon={<PushpinFilled />}
                    size="small"
                    type="text"
                    onClick={onTogglePin}
                    style={{ color: '#6366f1' }}
                  />
                </Tooltip>
              )}
              {onClose && (
                <Tooltip title="Close companion">
                  <Button
                    icon={<CloseOutlined />}
                    size="small"
                    type="text"
                    onClick={onClose}
                    style={{ color: '#9096ab' }}
                  />
                </Tooltip>
              )}
            </div>
          )}
        </div>
      )}

      {/* Header */}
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
              color: '#9096ab',
              letterSpacing: 1.2,
              textTransform: 'uppercase',
            }}
          >
            Chapter {chapter.num}
          </div>
          <div
            style={{
              color: '#ffffff',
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
            background: 'rgba(99, 102, 241, 0.08)',
            border: '1px solid rgba(99, 102, 241, 0.2)',
            borderRadius: 6,
            padding: '10px 14px',
            margin: '14px 0',
          }}
        >
          <Statistic
            title={
              <span style={{ color: '#9096ab', fontSize: 11 }}>
                {stat.label}
              </span>
            }
            value={stat.value}
            valueStyle={{
              color: stat.color || '#e2e5ed',
              fontSize: 24,
              fontWeight: 600,
            }}
          />
        </div>
      )}

      {/* Blurb */}
      <p
        style={{
          color: '#c7cad6',
          fontSize: 13,
          lineHeight: 1.6,
          margin: '0 0 12px',
        }}
      >
        {chapter.blurb}
      </p>

      {/* Optional mini preview */}
      {preview}

      {/* Q narrator card */}
      {qPrompts && <ChapterQCard chapterId={chapter.id} prompts={qPrompts} />}

      {/* Escape hatch */}
      <div style={{ marginTop: 'auto', paddingTop: 14 }}>
        <Tooltip title={`Navigate to ${chapter.href} — Q + companion tag along`}>
          <Button
            type="primary"
            block
            icon={<ArrowRightOutlined />}
            onClick={onOpenFull}
            style={{
              background: chapter.color,
              borderColor: chapter.color,
              color: '#0a0b10',
              fontWeight: 600,
            }}
          >
            {chapter.cta} (companion follows)
          </Button>
        </Tooltip>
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
