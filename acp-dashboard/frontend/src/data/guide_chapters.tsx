/**
 * Single source of truth for the 12 guide chapters.
 *
 * Used by:
 *  - pages/Guide3D — renders the 3D stage + chapter panel
 *  - components/MascotChatPanel — Guide tab inside the mascot
 *  - components/guide/GuideOrbScene — 3D nodes with chapter codes + popup
 *
 * Each chapter ships with:
 *  - num         — 1..12 ordering
 *  - code        — 2-letter abbreviation drawn on the 3D sphere
 *  - id          — anchor + URL-routing key
 *  - title       — full chapter name
 *  - color       — accent for the sphere + panel header
 *  - icon        — antd icon for the panel
 *  - blurb       — chapter description (longer paragraph for the panel)
 *  - cta         — text on the "Open full page" button
 *  - href        — destination route
 *  - purpose     — single-line "what's this for" used by the sphere popup
 *  - controls    — Q-control IDs this chapter governs
 *  - regulations — regulatory clauses this chapter helps satisfy
 *  - stat        — optional live-data extractor (uses GuideStats)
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
  /** Single-line "what is this for" — shown in the sphere popup. */
  purpose: string;
  /** Q-control IDs this chapter governs (e.g. ["Q5 HumanInLoop"]). */
  controls: string[];
  /** Regulatory clauses this chapter helps the operator satisfy. */
  regulations: string[];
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
    purpose:
      'First-time setup. Activate the embedded license and unlock the 36-control governance pack.',
    controls: ['License-cap enforcement'],
    regulations: [
      'EU AI Act Art 8 — Quality management',
      'Establishes you as the "deployer" of record',
    ],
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
    purpose:
      'Configure jurisdictions and pick the regulatory frameworks the platform should enforce.',
    controls: ['Q1 OrgPolicy'],
    regulations: [
      'GDPR Art 30 — Records of processing',
      'EU AI Act Art 8 — Quality management',
      'NIST AI RMF Govern 1.1',
    ],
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
    purpose:
      'Register a new agent. Q classifies its tier, risk class, and required controls in real time.',
    controls: ['Q2 PolicyEngine', 'Q3 RiskClassification'],
    regulations: [
      'EU AI Act Art 6 — Risk classification',
      'EU AI Act Art 9 — Risk management',
      'RBI FREE-AI Rec 14',
    ],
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
    purpose:
      'Pause, override, kill, re-run, or re-tier any agent. Per-agent monitor shows live traces.',
    controls: ['Q4 Lifecycle', 'Q21 Pause', 'Q24 KillSwitch'],
    regulations: [
      'EU AI Act Art 17 — Quality management system',
      'NIST AI RMF Manage',
    ],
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
    purpose:
      'See the topology of every agent, sub-agent, and tool call. Pause or stop from the graph.',
    controls: ['Q35 GovernanceMap', 'Q21 Pause'],
    regulations: [
      'EU AI Act Art 12 — Logging',
      'ISO 42001 — AI management system',
    ],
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
    purpose:
      'Replay an agent against a scenario and watch every control fire in sequence (test mode).',
    controls: ['All 36 Q-controls (test mode)'],
    regulations: [
      'EU AI Act Art 13 — Transparency',
      'NIST AI RMF Map 5.1',
    ],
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
    purpose:
      'Human-in-the-loop gate. TIER_2 actions stop here for review with full trace + recommendation.',
    controls: ['Q5 HumanInLoop'],
    regulations: [
      'EU AI Act Art 14 — Human oversight',
      'RBI FREE-AI Rec 19',
      'NIST AI RMF Govern 1.7',
    ],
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
    purpose:
      'Live controls dashboard, audit log, cost burn, drift detection. Prometheus /metrics for Grafana.',
    controls: ['Q10 Drift', 'Q12 Trace', 'Q22 Cost', 'Q31 PII'],
    regulations: [
      'EU AI Act Art 12 — Logging',
      'EU AI Act Art 15 — Accuracy',
      'NIST AI RMF Measure',
    ],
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
    purpose:
      'One-click conformity pack: EU AI Act, RBI FREE-AI, GDPR. Fairness, PII, red-team, injection firewall.',
    controls: ['Q14 Fairness', 'Q23 RedTeam', 'Q29 InjectionFirewall', 'Q31 PII'],
    regulations: [
      'EU AI Act Art 9–15 + Art 43 — Conformity assessment',
      'GDPR Art 22 — Automated decisions',
      'RBI FREE-AI Rec 7',
    ],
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
    purpose:
      'Activate the license and set global policies that cascade to every agent unless overridden.',
    controls: ['Q1 OrgPolicy', 'License-cap enforcement'],
    regulations: ['EU AI Act Art 8 — Quality management'],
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
    purpose:
      'Score AI cyber risk, surface threats, run IR playbooks, quantify exposure in ₹.',
    controls: ['Q33 ThreatIntel', 'Q34 CyberRiskScore', 'Q36 MCPServerTrust'],
    regulations: [
      'EU AI Act Art 15 — Cybersecurity',
      'NIST CSF',
      'RBI FREE-AI Rec 22',
    ],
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
    purpose:
      'Reference for all 36 Q-controls. Config knobs, impact examples, runtime toggles via REST.',
    controls: ['Q1–Q36 (all 36 governance controls)'],
    regulations: [
      'Cross-mapped to 8 frameworks: EU AI Act, GDPR, OWASP, NIST AI RMF, RBI FREE-AI, UK AI, ISO 42001',
    ],
  },
];

export const SECTIONS = CHAPTERS.map((c) => ({
  num: c.num,
  code: c.code,
  id: c.id,
  title: c.title,
  color: c.color,
  purpose: c.purpose,
  controls: c.controls,
  regulations: c.regulations,
  href: c.href,
  cta: c.cta,
}));
