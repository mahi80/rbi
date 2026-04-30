/**
 * Guide3D — interactive 3D operator guide.
 *
 * Replaces the static /guide HTML page with a React route that opens with a
 * 3D scene (orbiting section nodes around a glowing agent orb), then below
 * the canvas renders 12 chapter cards with live data tiles + deep-links to
 * the actual dashboard pages.
 *
 * Visual language matches /simulation: dark background, indigo brand glow,
 * star field, OrbitControls with auto-rotate. Built on @react-three/fiber +
 * @react-three/drei (already shipping with /simulation, no new deps).
 */
import { useNavigate } from 'react-router-dom';
import { Card, Row, Col, Statistic, Tag, Button, Space, Tooltip, Spin } from 'antd';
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
  ArrowRightOutlined,
  BankOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import GuideOrbScene, {
  type GuideSection,
} from '../components/guide/GuideOrbScene';
import { useGuideStats } from '../api/hooks/useGuideStats';

interface ChapterCard {
  num: number;
  id: string;
  title: string;
  color: string;
  icon: React.ReactNode;
  blurb: string;
  cta: string;
  href: string;
  stat?: (s: ReturnType<typeof useGuideStats>['data']) => {
    label: string;
    value: string | number;
    color?: string;
  };
}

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
  const navigate = useNavigate();
  const stats = useGuideStats();
  const liveAgentCount = stats.data?.agents ?? 0;

  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div
      style={{
        background:
          'linear-gradient(180deg, #0a0b10 0%, #14151c 80%, #1a1d2e 100%)',
        minHeight: 'calc(100vh - 64px)',
        margin: '-24px',
        padding: 0,
      }}
    >
      {/* ── 3D Hero ───────────────────────────────────────── */}
      <div
        style={{
          height: '70vh',
          minHeight: 480,
          position: 'relative',
          borderBottom: '1px solid rgba(99, 102, 241, 0.25)',
        }}
      >
        <GuideOrbScene
          sections={SECTIONS}
          liveAgentCount={liveAgentCount}
          onSelect={scrollToSection}
        />
        {/* Hero overlay text */}
        <div
          style={{
            position: 'absolute',
            top: 24,
            left: 32,
            color: '#e2e5ed',
            zIndex: 10,
            pointerEvents: 'none',
          }}
        >
          <div style={{ fontSize: 12, color: '#9096ab', letterSpacing: 1.5 }}>
            AEGIS · ACP GOVERNANCE PLATFORM
          </div>
          <div
            style={{
              fontSize: 32,
              fontWeight: 700,
              color: '#ffffff',
              marginTop: 4,
              lineHeight: 1.15,
            }}
          >
            The interactive operator guide
          </div>
          <div style={{ fontSize: 14, color: '#9096ab', maxWidth: 640, marginTop: 8 }}>
            Click any orbiting node to jump to that chapter. Drag the canvas to
            rotate. Each chapter pulls live numbers from your platform — the
            counts you see are not screenshots.
          </div>
        </div>
        {/* Hero stats strip */}
        <div
          style={{
            position: 'absolute',
            bottom: 24,
            left: 32,
            right: 32,
            display: 'flex',
            gap: 24,
            color: '#e2e5ed',
            zIndex: 10,
            pointerEvents: 'none',
          }}
        >
          <HeroStat label="Production agents" value={stats.data?.agents} loading={stats.isLoading} />
          <HeroStat label="Controls" value={stats.data?.controls} loading={stats.isLoading} />
          <HeroStat
            label="EU AI Act high-risk"
            value={stats.data?.euAiActHighRisk}
            loading={stats.isLoading}
            highlight
          />
          <HeroStat
            label="Audit-ready (≥85%)"
            value={
              stats.data
                ? `${stats.data.euAiActAuditReady}/${stats.data.euAiActHighRisk || 0}`
                : undefined
            }
            loading={stats.isLoading}
          />
          <HeroStat label="Pending approvals" value={stats.data?.pendingApprovals} loading={stats.isLoading} />
        </div>
      </div>

      {/* ── Chapter cards ─────────────────────────────────── */}
      <div style={{ padding: '32px 40px 80px', color: '#e2e5ed' }}>
        <Row gutter={[20, 20]}>
          {CHAPTERS.map((c) => {
            const stat = c.stat ? c.stat(stats.data) : undefined;
            return (
              <Col key={c.id} xs={24} md={12} xxl={8} id={c.id}>
                <Card
                  hoverable
                  style={{
                    background: 'rgba(20, 21, 28, 0.85)',
                    border: `1px solid ${c.color}33`,
                    color: '#e2e5ed',
                  }}
                  styles={{
                    body: { color: '#e2e5ed' },
                  }}
                >
                  <Space align="start" style={{ width: '100%' }}>
                    <div
                      style={{
                        width: 48,
                        height: 48,
                        borderRadius: 24,
                        background: c.color,
                        color: '#0a0b10',
                        fontSize: 20,
                        fontWeight: 700,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        flexShrink: 0,
                      }}
                    >
                      {c.num}
                    </div>
                    <div style={{ flex: 1 }}>
                      <Space size={8}>
                        <span
                          style={{
                            color: c.color,
                            fontSize: 18,
                            display: 'inline-flex',
                            alignItems: 'center',
                          }}
                        >
                          {c.icon}
                        </span>
                        <span style={{ color: '#ffffff', fontSize: 17, fontWeight: 600 }}>
                          {c.title}
                        </span>
                      </Space>
                      <p
                        style={{
                          margin: '8px 0 12px',
                          color: '#9096ab',
                          fontSize: 13,
                          lineHeight: 1.55,
                        }}
                      >
                        {c.blurb}
                      </p>
                      {stat && (
                        <div
                          style={{
                            background: 'rgba(99, 102, 241, 0.08)',
                            padding: '10px 14px',
                            borderRadius: 6,
                            marginBottom: 12,
                            border: '1px solid rgba(99, 102, 241, 0.2)',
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
                              fontSize: 22,
                              fontWeight: 600,
                            }}
                          />
                        </div>
                      )}
                      <Tooltip title={`Navigate to ${c.href}`}>
                        <Button
                          type="primary"
                          ghost
                          icon={<ArrowRightOutlined />}
                          onClick={() => navigate(c.href)}
                          style={{ borderColor: c.color, color: c.color }}
                        >
                          {c.cta}
                        </Button>
                      </Tooltip>
                    </div>
                  </Space>
                </Card>
              </Col>
            );
          })}
        </Row>

        {/* Footer hint */}
        <div
          style={{
            marginTop: 48,
            textAlign: 'center',
            color: '#9096ab',
            fontSize: 12,
          }}
        >
          Need to ask in plain English? Click the floating mascot bottom-right
          and try: <Tag color="purple">"compliance pack for the loan agent"</Tag>{' '}
          <Tag color="purple">"what does article 14 require"</Tag>{' '}
          <Tag color="purple">"how many TIER_2 agents are running?"</Tag>
        </div>
      </div>
    </div>
  );
}

function HeroStat({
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
    <div style={{ minWidth: 110 }}>
      <div
        style={{
          fontSize: 11,
          color: '#9096ab',
          letterSpacing: 0.6,
          textTransform: 'uppercase',
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontSize: 24,
          fontWeight: 700,
          color: highlight ? '#fa541c' : '#ffffff',
          marginTop: 2,
        }}
      >
        {loading ? <Spin size="small" /> : (value ?? '—')}
      </div>
    </div>
  );
}
