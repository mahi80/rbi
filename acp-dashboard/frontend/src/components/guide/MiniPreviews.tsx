/**
 * MiniPreviews — small interactive widgets shown inside ChapterPanel.
 *
 * Most chapters get just text + live data tile. The selected few below
 * opt-in to a small animated preview so the panel feels alive without
 * embedding the full destination page.
 *
 * Currently: Onboard (3-question wizard preview), Simulation (4-stage
 * pipeline), Compliance (3-tier badge row), Cyber Risk (score gauge).
 *
 * Each mini preview is small (< 80 lines) and pure-presentational —
 * no API calls; the `live` props it accepts come from useGuideStats
 * which the ChapterPanel already has.
 */
import { useEffect, useState } from 'react';
import { Tag, Progress, Steps } from 'antd';
import {
  CheckCircleFilled,
  WarningFilled,
  CloseCircleFilled,
} from '@ant-design/icons';

interface OnboardPreviewProps {
  /** Production agent count for the trailing "X agents already onboarded" line */
  agents: number;
}

export function OnboardPreview({ agents }: OnboardPreviewProps) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setStep((s) => (s + 1) % 4), 1800);
    return () => clearInterval(t);
  }, []);
  return (
    <div
      style={{
        background: 'rgba(20, 21, 28, 0.7)',
        border: '1px solid rgba(99, 102, 241, 0.2)',
        borderRadius: 6,
        padding: 12,
      }}
    >
      <div style={{ fontSize: 11, color: '#9096ab', marginBottom: 8 }}>
        4-STEP WIZARD (live preview)
      </div>
      <Steps
        size="small"
        current={step}
        items={[
          { title: 'Identity' },
          { title: 'Risk' },
          { title: 'Controls' },
          { title: 'Submit' },
        ]}
        style={{ marginBottom: 8 }}
      />
      <div style={{ fontSize: 11, color: '#9096ab' }}>
        {agents} {agents === 1 ? 'agent' : 'agents'} already onboarded
      </div>
    </div>
  );
}

const STAGES = ['Intake', 'KYC + PII', 'Risk + Bias', 'Decision'];

interface SimulationPreviewProps {
  /** Optional state — defaults to "Approved" */
  scenario?: 'approved' | 'data_blocked' | 'risk_blocked';
}

export function SimulationPreview({ scenario = 'approved' }: SimulationPreviewProps) {
  const [active, setActive] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setActive((s) => (s + 1) % STAGES.length), 1200);
    return () => clearInterval(t);
  }, []);

  const blockAt =
    scenario === 'data_blocked' ? 1 : scenario === 'risk_blocked' ? 2 : -1;

  return (
    <div
      style={{
        background: 'rgba(20, 21, 28, 0.7)',
        border: '1px solid rgba(99, 102, 241, 0.2)',
        borderRadius: 6,
        padding: 12,
      }}
    >
      <div style={{ fontSize: 11, color: '#9096ab', marginBottom: 10 }}>
        PIPELINE — {scenario.toUpperCase().replace('_', ' ')}
      </div>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        {STAGES.map((stage, i) => {
          const isBlocked = blockAt === i;
          const isPast = i < active;
          const isActive = i === active;
          const color = isBlocked
            ? '#ef4444'
            : isPast
            ? '#22c55e'
            : isActive
            ? '#6366f1'
            : '#3a3d4d';
          return (
            <div key={stage} style={{ display: 'flex', alignItems: 'center', flex: 1 }}>
              <div
                style={{
                  width: '100%',
                  background: color,
                  height: 26,
                  borderRadius: 4,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: 10,
                  color: isPast || isActive || isBlocked ? '#0a0b10' : '#9096ab',
                  fontWeight: 600,
                  transition: 'background 200ms',
                }}
              >
                {stage}
              </div>
              {i < STAGES.length - 1 && (
                <div
                  style={{ width: 6, height: 2, background: isPast ? '#22c55e' : '#3a3d4d' }}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

interface CompliancePreviewProps {
  highRisk: number;
  auditReady: number;
  unclassified: number;
}

export function CompliancePreview({
  highRisk,
  auditReady,
  unclassified,
}: CompliancePreviewProps) {
  return (
    <div
      style={{
        background: 'rgba(20, 21, 28, 0.7)',
        border: '1px solid rgba(99, 102, 241, 0.2)',
        borderRadius: 6,
        padding: 12,
      }}
    >
      <div style={{ fontSize: 11, color: '#9096ab', marginBottom: 8 }}>
        EU AI ACT TIER BREAKDOWN (live)
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <Tag
          icon={<WarningFilled />}
          color="volcano"
          style={{ fontSize: 13, padding: '4px 10px' }}
        >
          High-risk: {highRisk}
        </Tag>
        <Tag
          icon={<CheckCircleFilled />}
          color="green"
          style={{ fontSize: 13, padding: '4px 10px' }}
        >
          Audit-ready (≥85%): {auditReady}
        </Tag>
        <Tag
          icon={<CloseCircleFilled />}
          color="default"
          style={{ fontSize: 13, padding: '4px 10px' }}
        >
          Unclassified: {unclassified}
        </Tag>
      </div>
    </div>
  );
}

interface CyberRiskPreviewProps {
  score: number | null;
}

export function CyberRiskPreview({ score }: CyberRiskPreviewProps) {
  return (
    <div
      style={{
        background: 'rgba(20, 21, 28, 0.7)',
        border: '1px solid rgba(99, 102, 241, 0.2)',
        borderRadius: 6,
        padding: 12,
      }}
    >
      <div style={{ fontSize: 11, color: '#9096ab', marginBottom: 8 }}>
        CYBER RISK SCORE (avg, lower = better)
      </div>
      {score == null ? (
        <div style={{ color: '#9096ab', fontSize: 12 }}>
          Not yet computed — needs at least one onboarded agent.
        </div>
      ) : (
        <Progress
          percent={Math.min(100, score)}
          status={score >= 70 ? 'exception' : score >= 40 ? 'normal' : 'success'}
          format={(p) => (
            <span style={{ color: '#e2e5ed' }}>{p}/100</span>
          )}
        />
      )}
    </div>
  );
}
