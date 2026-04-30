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
 * "Open full page →" appends ?q=help&from=<chapterId> so the FloatingMascot
 * on the destination page auto-opens with a page-aware Q opener.
 */
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Spin, Tag } from 'antd';
import {
  RocketOutlined,
  TeamOutlined,
  RobotOutlined,
  ApartmentOutlined,
  ExperimentOutlined,
  CheckCircleOutlined,
  EyeOutlined,
  SafetyCertificateOutlined,
  KeyOutlined,
  RadarChartOutlined,
  BookOutlined,
  BankOutlined,
} from '@ant-design/icons';
// 3D scene is lazy-split out so the page shell + chapter panel paint
// instantly. Three.js + drei (~500 KB gzipped) downloads in parallel and
// streams in once ready. The placeholder below the import shows a static
// gradient while the canvas loads.
const GuideOrbScene = lazy(() => import('../components/guide/GuideOrbScene'));
import type { GuideSection } from '../components/guide/GuideOrbScene';
import ChapterPanel, {
  type ChapterCard,
} from '../components/guide/ChapterPanel';
import AutoTourToggle from '../components/guide/AutoTourToggle';
import { useGuideStats } from '../api/hooks/useGuideStats';

const CHAPTERS: ChapterCard[] = [
  {
    num: 1,
    id: 'getting-started',
    title: 'Getting Started',
    color: '#6366f1',
    icon: <RocketOutlined />,
    blurb:
      'First login + license activation. SSO via Google or Microsoft. Activate the embedded PRO license for 50 agents and 36 controls.',
    cta: 'Activate license',
    href: '/license',
    stat: (s) => ({
      label: 'Controls available',
      value: s?.controls ?? '—',
      color: '#22c55e',
    }),
  },
  {
    num: 2,
    id: 'organization-setup',
    title: 'Organization Setup',
    color: '#8b5cf6',
    icon: <BankOutlined />,
    blurb:
      'Register your organization. Configure SSO domains, jurisdictions (EU + India + US for multi-region), and the regulatory frameworks you need to satisfy.',
    cta: 'Set up org',
    href: '/organization',
  },
  {
    num: 3,
    id: 'onboard',
    title: 'Onboard an Agent',
    color: '#ec4899',
    icon: <RobotOutlined />,
    blurb:
      '4-step wizard. Q advises in real time on tier / risk-class / control coverage as you fill the form. EU AI Act classification fires E001-E006 rules inline.',
    cta: 'Onboard now',
    href: '/onboard',
    stat: (s) => ({
      label: 'Production agents',
      value: s?.agents ?? '—',
      color: '#22c55e',
    }),
  },
  {
    num: 4,
    id: 'agent-mgmt',
    title: 'Agent Management',
    color: '#f97316',
    icon: <TeamOutlined />,
    blurb:
      'List + detail + actions: pause, override, kill, re-run, change tier. Per-agent monitor shows traces, controls firing, cost burn, heartbeat status.',
    cta: 'Open agents',
    href: '/agents',
  },
  {
    num: 5,
    id: 'governance-map',
    title: 'Governance Map',
    color: '#facc15',
    icon: <ApartmentOutlined />,
    blurb:
      'Topology view of every agent + sub-agent + tool call. Live pause/stop/kill from the graph. Q overlays alerts on the nodes that matter.',
    cta: 'Open map',
    href: '/governance-map',
  },
  {
    num: 6,
    id: 'simulation',
    title: 'Simulation',
    color: '#22c55e',
    icon: <ExperimentOutlined />,
    blurb:
      '3D pipeline visualizer. Pick an agent + a scenario (Approved / Data blocked / Risk blocked / Compliance hold) and watch the controls fire in sequence.',
    cta: 'Open simulation',
    href: '/simulation',
  },
  {
    num: 7,
    id: 'approvals',
    title: 'Approvals & Review Queue',
    color: '#10b981',
    icon: <CheckCircleOutlined />,
    blurb:
      'TIER_2 actions queue here for human-in-the-loop approval (Q5). Review with full context: trace, controls fired, recommendation, audit trail.',
    cta: 'Review queue',
    href: '/approvals',
    stat: (s) => ({
      label: 'Pending approvals',
      value: s?.pendingApprovals ?? '—',
      color: '#f97316',
    }),
  },
  {
    num: 8,
    id: 'monitoring',
    title: 'Monitoring',
    color: '#06b6d4',
    icon: <EyeOutlined />,
    blurb:
      'Controls dashboard, audit log, traces, cost center. Per-call replay. Drift detection with retraining triggers (Q10). Prometheus /metrics for Grafana.',
    cta: 'Open controls',
    href: '/controls',
  },
  {
    num: 9,
    id: 'compliance',
    title: 'Compliance & Security',
    color: '#3b82f6',
    icon: <SafetyCertificateOutlined />,
    blurb:
      'EU AI Act conformity pack (Article 43). RBI FREE-AI mappings. DLP/PII scanner. Q14 fairness. Q23 RedTeam. Q29 InjectionFirewall. One-click pack export.',
    cta: 'EU AI Act page',
    href: '/eu-ai-act',
    stat: (s) => ({
      label: 'High-risk agents',
      value: s?.euAiActHighRisk ?? '—',
      color: '#fa541c',
    }),
  },
  {
    num: 10,
    id: 'license',
    title: 'License & Global Policies',
    color: '#a855f7',
    icon: <KeyOutlined />,
    blurb:
      'License-key activation, agent-seat utilization, policy generation (Q2). Global policies cascade to every agent unless overridden at agent level.',
    cta: 'Open license',
    href: '/license',
  },
  {
    num: 11,
    id: 'cyber-risk',
    title: 'Cyber Risk',
    color: '#ef4444',
    icon: <RadarChartOutlined />,
    blurb:
      'Score, attack surface, threat detections, IR playbooks, AI threat intel feed, ₹ quantification. Hourly scan + Q-correlated alerts via mascot.',
    cta: 'Cyber Risk',
    href: '/cyber-risk',
    stat: (s) => ({
      label: 'Avg cyber risk score',
      value:
        s?.cyberRiskAvg == null ? '—' : `${s.cyberRiskAvg}/100`,
      color: '#ef4444',
    }),
  },
  {
    num: 12,
    id: 'control-reference',
    title: 'Control Reference',
    color: '#14b8a6',
    icon: <BookOutlined />,
    blurb:
      'All 36 Q-controls with config knobs + impact examples. Toggle a control on the fly via REST. Ask Q "how do I disable Q14 for one agent?" — it tells you.',
    cta: 'Open registry',
    href: '/ai-registry',
  },
];

const SECTIONS: GuideSection[] = CHAPTERS.map((c) => ({
  num: c.num,
  id: c.id,
  title: c.title,
  color: c.color,
}));

export default function Guide3D() {
  const stats = useGuideStats();
  const liveAgentCount = stats.data?.agents ?? 0;

  // Default to chapter 1 selected so the right panel always has content.
  const [selectedId, setSelectedId] = useState<string>('getting-started');
  const [autoTour, setAutoTour] = useState(false);

  const selectedChapter = useMemo<ChapterCard>(
    () =>
      CHAPTERS.find((c) => c.id === selectedId) ?? CHAPTERS[0],
    [selectedId],
  );

  // Cycle to the next chapter — used by Auto-tour and the right-arrow key.
  const advance = useCallback(() => {
    setSelectedId((prev) => {
      const idx = CHAPTERS.findIndex((c) => c.id === prev);
      const next = (idx + 1) % CHAPTERS.length;
      return CHAPTERS[next].id;
    });
  }, []);

  const retreat = useCallback(() => {
    setSelectedId((prev) => {
      const idx = CHAPTERS.findIndex((c) => c.id === prev);
      const next = (idx - 1 + CHAPTERS.length) % CHAPTERS.length;
      return CHAPTERS[next].id;
    });
  }, []);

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
              selectedId={selectedId}
              liveAgentCount={liveAgentCount}
              onSelect={setSelectedId}
            />
          </Suspense>
          <AutoTourToggle
            enabled={autoTour}
            onToggle={setAutoTour}
            onTick={advance}
          />
        </div>

        {/* Chapter panel — right zone */}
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
          gap: 20,
          padding: '12px 28px 14px',
          color: '#e2e5ed',
          borderTop: '1px solid rgba(99, 102, 241, 0.15)',
          background: 'rgba(10, 11, 16, 0.6)',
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
        <div style={{ fontSize: 11, color: '#9096ab', alignSelf: 'center' }}>
          Try Q chat: <Tag color="purple">"compliance pack for the loan agent"</Tag>
          <Tag color="purple">"what does article 14 require"</Tag>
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
