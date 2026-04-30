/**
 * Single source of truth for the 12 guide chapters.
 *
 * Used by:
 *  - pages/Guide3D — renders the 3D stage + chapter panel
 *  - components/guide/GuideCompanion — floating panel that survives route changes
 *  - components/guide/GuideOrbScene — 3D nodes with chapter codes
 *
 * Each chapter ships with:
 *  - num   — 1..12 ordering (legacy field)
 *  - code  — 2-letter abbreviation drawn on the 3D sphere (replaces raw numbers
 *            for a more professional visual)
 *  - id    — anchor + URL-routing key
 *  - title — full chapter name
 *  - color — accent for the sphere + panel header
 *  - icon  — antd icon for the panel
 *  - blurb — chapter description
 *  - cta   — text on the "Open full page" button
 *  - href  — destination route
 *  - stat  — optional live-data extractor (uses GuideStats from useGuideStats)
 */
import type { ReactNode } from 'react';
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
import type { GuideStats } from '../api/hooks/useGuideStats';

export interface ChapterCard {
  num: number;
  code: string;
  id: string;
  title: string;
  color: string;
  icon: ReactNode;
  blurb: string;
  cta: string;
  href: string;
  stat?: (s: GuideStats | undefined) => {
    label: string;
    value: string | number;
    color?: string;
  };
}

export const CHAPTERS: ChapterCard[] = [
  {
    num: 1,
    code: 'GS',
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
    code: 'OS',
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
    code: 'ON',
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
    code: 'AG',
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
    code: 'GM',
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
    code: 'SM',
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
    code: 'AP',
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
    code: 'MN',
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
    code: 'CO',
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
    code: 'LC',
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
    code: 'CR',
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
      value: s?.cyberRiskAvg == null ? '—' : `${s.cyberRiskAvg}/100`,
      color: '#ef4444',
    }),
  },
  {
    num: 12,
    code: 'CT',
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

export const SECTIONS = CHAPTERS.map((c) => ({
  num: c.num,
  code: c.code,
  id: c.id,
  title: c.title,
  color: c.color,
}));
