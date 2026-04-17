/**
 * Simulation page — Credit Card Underwriting Pipeline.
 *
 * 7-stage pipeline (Application -> KYC -> Bureau Check -> Risk Assessment
 * -> Compliance -> Decision -> Card Issuance) with 30 governance controls
 * mapped to stages. 4 scenario buttons demonstrate real-time control
 * intervention.
 *
 * Accepts governance config via URL search params (from onboarding form
 * "Preview Governance" button) or uses banking-grade defaults.
 */
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Tag, Space, Tooltip, Collapse } from 'antd';
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  WarningOutlined,
  PauseCircleOutlined,
  ExperimentOutlined,
  ReloadOutlined,
  InfoCircleOutlined,
} from '@ant-design/icons';
import CreditCardPipeline, { RiskGauge } from '../components/pipeline/CreditCardPipeline';
import {
  usePipelineStore, STAGES, CTRL,
  riskScore, riskLabel, monthlyCost,
  DEFAULT_GOV, type GovernanceConfig, type ScenarioName,
} from '../components/pipeline/pipelineStore';

function parseConfigFromURL(params: URLSearchParams): GovernanceConfig | null {
  if (!params.has('max_iterations') && !params.has('cost_budget')) return null;
  return {
    max_iterations: Number(params.get('max_iterations')) || DEFAULT_GOV.max_iterations,
    token_budget: Number(params.get('token_budget')) || DEFAULT_GOV.token_budget,
    cost_budget: Number(params.get('cost_budget')) || DEFAULT_GOV.cost_budget,
    autonomy_tier: params.get('autonomy_tier') || DEFAULT_GOV.autonomy_tier,
    bias_threshold: Number(params.get('bias_threshold')) || DEFAULT_GOV.bias_threshold,
    latency_target_ms: Number(params.get('latency_target_ms')) || DEFAULT_GOV.latency_target_ms,
    cvss_block_threshold: Number(params.get('cvss_block_threshold')) || DEFAULT_GOV.cvss_block_threshold,
    pre_deploy_red_team: params.get('pre_deploy_red_team') === 'true',
    hallucination_threshold: Number(params.get('hallucination_threshold')) || DEFAULT_GOV.hallucination_threshold,
    injection_sensitivity: Number(params.get('injection_sensitivity')) || DEFAULT_GOV.injection_sensitivity,
    tool_default_deny: params.get('tool_default_deny') === 'true',
    memory_pii_mode: params.get('memory_pii_mode') || DEFAULT_GOV.memory_pii_mode,
    memory_retention_days: Number(params.get('memory_retention_days')) || DEFAULT_GOV.memory_retention_days,
    rate_limit_global: Number(params.get('rate_limit_global')) || DEFAULT_GOV.rate_limit_global,
    default_classification: params.get('default_classification') || DEFAULT_GOV.default_classification,
    criticality: params.get('criticality') || DEFAULT_GOV.criticality,
  };
}

const SCENARIOS: { name: ScenarioName; label: string; icon: React.ReactNode; color: string; desc: string }[] = [
  { name: 'approved',        label: 'Approved',        icon: <CheckCircleOutlined />,  color: '#22c55e', desc: 'Happy path — all stages pass, card issued' },
  { name: 'kyc_fail',        label: 'KYC Failure',     icon: <CloseCircleOutlined />,  color: '#ef4444', desc: 'Identity mismatch — Q8 blocks at KYC' },
  { name: 'risk_block',      label: 'Risk Block',      icon: <WarningOutlined />,      color: '#f97316', desc: 'Bias detected — Q14 blocks at Risk Assessment' },
  { name: 'compliance_hold', label: 'Compliance Hold', icon: <PauseCircleOutlined />,  color: '#eab308', desc: 'RBI regulation — Q13 requires CIO sign-off' },
];

export default function Simulation3D() {
  const [searchParams] = useSearchParams();
  const { isRunning, runScenario, reset, config, setConfig, scenario } = usePipelineStore();
  const [showControls, setShowControls] = useState(false);

  useEffect(() => {
    const urlConfig = parseConfigFromURL(searchParams);
    if (urlConfig) setConfig(urlConfig);
  }, [searchParams, setConfig]);

  const score = useMemo(() => riskScore(config), [config]);
  const risk = useMemo(() => riskLabel(score), [score]);
  const cost = useMemo(() => monthlyCost(config), [config]);

  const run = (name: ScenarioName) => { if (!isRunning) runScenario(name); };

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', minHeight: 'calc(100vh - 64px)',
      background: 'linear-gradient(180deg, #0a0b10 0%, #0f1117 40%, #111318 100%)',
      margin: -24, padding: 0,
    }}>
      {/* ── Top bar ── */}
      <div style={{
        padding: '12px 20px',
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        background: 'rgba(15,17,23,0.8)', backdropFilter: 'blur(8px)',
        borderBottom: '1px solid rgba(99,102,241,0.2)',
      }}>
        <Space align="center" size={10} wrap>
          <ExperimentOutlined style={{ fontSize: 18, color: '#6366f1' }} />
          <span style={{ fontSize: 15, fontWeight: 600, color: '#e2e5ed' }}>
            Credit Card Underwriting Pipeline
          </span>
          <Tag color="blue">7 STAGES</Tag>
          <Tag color="purple">30 CONTROLS</Tag>
          {scenario !== 'none' && (
            <Tag color={SCENARIOS.find(s => s.name === scenario)?.color}>
              {SCENARIOS.find(s => s.name === scenario)?.label}
            </Tag>
          )}
        </Space>

        <Space size={16} align="center" wrap>
          <RiskGauge config={config} size={56} />
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: 9, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 0.5 }}>Monthly</div>
            <div style={{ fontSize: 16, fontWeight: 700, color: '#e2e5ed' }}>${cost.total}</div>
          </div>
          <Tag color={config.autonomy_tier === 'TIER_1' ? 'green' : config.autonomy_tier === 'TIER_2' ? 'blue' : 'red'}>
            {config.autonomy_tier}
          </Tag>
        </Space>
      </div>

      {/* ── Pipeline visualization (main area) ── */}
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '24px 12px', overflowX: 'auto' }}>
        <CreditCardPipeline />
      </div>

      {/* ── Bottom panel ── */}
      <div style={{
        padding: '14px 20px',
        background: 'rgba(15,17,23,0.88)', backdropFilter: 'blur(8px)',
        borderTop: '1px solid rgba(99,102,241,0.2)',
      }}>
        {/* Collapsible control mapping + config summary */}
        <div style={{ marginBottom: 12, display: 'flex', gap: 12, alignItems: 'flex-start', flexWrap: 'wrap' }}>
          {/* Config pills */}
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', fontSize: 11, color: '#6b7280', flex: 1, alignItems: 'center' }}>
            <span>Max Iter: <b style={{ color: '#e2e5ed' }}>{config.max_iterations}</b></span>
            <span>Budget: <b style={{ color: '#e2e5ed' }}>${config.cost_budget}</b></span>
            <span>Bias: <b style={{ color: '#e2e5ed' }}>{config.bias_threshold}</b></span>
            <span>CVSS: <b style={{ color: '#e2e5ed' }}>{config.cvss_block_threshold}</b></span>
            <span>Halluc: <b style={{ color: '#e2e5ed' }}>{config.hallucination_threshold}</b></span>
            <span>Rate: <b style={{ color: '#e2e5ed' }}>{config.rate_limit_global}/min</b></span>
            {config.pre_deploy_red_team && <Tag color="green" style={{ fontSize: 9, margin: 0 }}>RED TEAM</Tag>}
            {config.tool_default_deny && <Tag color="blue" style={{ fontSize: 9, margin: 0 }}>DEFAULT DENY</Tag>}
          </div>

          {/* Toggle control legend */}
          <Button
            size="small" type="text"
            icon={<InfoCircleOutlined />}
            onClick={() => setShowControls(v => !v)}
            style={{ color: '#6b7280', fontSize: 11 }}
          >
            {showControls ? 'Hide' : 'Show'} Control Map
          </Button>
        </div>

        {/* Expandable control mapping */}
        {showControls && (
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))',
            gap: 8, marginBottom: 14, maxHeight: 160, overflowY: 'auto',
            background: 'rgba(10,11,16,0.6)', borderRadius: 8, padding: 10,
          }}>
            {STAGES.map(stage => (
              <div key={stage.id}>
                <div style={{ fontWeight: 600, color: '#a5b4fc', fontSize: 10, textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 2 }}>
                  {stage.icon} {stage.name}
                </div>
                {stage.controls.map(q => (
                  <div key={q} style={{ fontSize: 11, color: '#9ca3af', paddingLeft: 6, lineHeight: 1.5 }}>
                    <span style={{ color: '#6366f1', fontWeight: 600 }}>{q}</span> {CTRL[q]}
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}

        {/* Scenario buttons */}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {SCENARIOS.map(sc => (
            <Tooltip title={sc.desc} key={sc.name}>
              <Button
                type="primary"
                icon={sc.icon}
                disabled={isRunning}
                onClick={() => run(sc.name)}
                style={{
                  flex: '1 1 140px', maxWidth: 220,
                  background: sc.color, borderColor: sc.color,
                  color: sc.color === '#eab308' ? '#000' : '#fff',
                }}
              >
                {sc.label}
              </Button>
            </Tooltip>
          ))}

          {isRunning && (
            <Button size="small" icon={<ReloadOutlined />} type="text" style={{ color: '#9ca3af' }} onClick={reset}>
              Reset
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
