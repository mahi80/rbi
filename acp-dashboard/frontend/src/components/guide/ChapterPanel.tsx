/**
 * ChapterPanel — the right-hand detail pane for the redesigned /guide.
 *
 * Replaces the scrollable 12-card grid with a single-chapter view that
 * cross-fades between chapters when the user clicks an orbit node.
 *
 * Composition top-to-bottom:
 *   - Section number + title + icon
 *   - Live data tile (real number from useGuideStats — agents, controls, etc.)
 *   - 3-line blurb
 *   - Optional inline mini-preview widget
 *   - Embedded Q narrator card (ChapterQCard) — opener + 3 starter prompts +
 *     free-form input. Powered by the existing /ai/ask endpoint.
 *   - "Open full page →" button (escape hatch — appends ?q=help so Q tags
 *     along on the destination page)
 */
import { useNavigate } from 'react-router-dom';
import { Button, Statistic, Tooltip } from 'antd';
import { ArrowRightOutlined } from '@ant-design/icons';
import ChapterQCard from './ChapterQCard';
import {
  CompliancePreview,
  CyberRiskPreview,
  OnboardPreview,
  SimulationPreview,
} from './MiniPreviews';
import type { GuideStats } from '../../api/hooks/useGuideStats';
import { CHAPTER_Q_PROMPTS } from '../../data/chapter_q_prompts';

export interface ChapterCard {
  num: number;
  id: string;
  title: string;
  color: string;
  icon: React.ReactNode;
  blurb: string;
  cta: string;
  href: string;
  stat?: (s: GuideStats | undefined) => {
    label: string;
    value: string | number;
    color?: string;
  };
}

interface Props {
  chapter: ChapterCard;
  stats: GuideStats | undefined;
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

export default function ChapterPanel({ chapter, stats }: Props) {
  const navigate = useNavigate();
  const stat = chapter.stat ? chapter.stat(stats) : undefined;
  const qPrompts = CHAPTER_Q_PROMPTS[chapter.id];
  const preview = renderMiniPreview(chapter.id, stats);

  const onOpenFull = () => {
    // ?q=help tells FloatingMascot on the destination page to auto-open.
    // ?from=<chapterId> lets it look up the right pageOpener message.
    const url = `${chapter.href}?q=help&from=${chapter.id}`;
    navigate(url);
  };

  return (
    <div
      key={chapter.id} // remount on chapter change → fresh cross-fade
      style={{
        background: 'rgba(14, 15, 22, 0.92)',
        border: '1px solid rgba(99, 102, 241, 0.3)',
        borderRadius: 12,
        padding: 24,
        height: '100%',
        overflowY: 'auto',
        animation: 'chapterFadeIn 280ms ease-out',
      }}
    >
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 6 }}>
        <div
          style={{
            width: 44,
            height: 44,
            borderRadius: 22,
            background: chapter.color,
            color: '#0a0b10',
            fontSize: 18,
            fontWeight: 700,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          {chapter.num}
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
      <div style={{ marginTop: 14 }}>
        <Tooltip title={`Navigate to ${chapter.href} — Q will tag along to help`}>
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
            {chapter.cta} (Q tags along)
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
