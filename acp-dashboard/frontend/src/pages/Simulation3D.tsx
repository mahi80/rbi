/**
 * Simulation page — agent-aware pipeline visualization.
 *
 * When `?agent_id=` is present and resolves to a registered agent, the
 * page renders that agent's sub-agent graph as pipeline stages and plays
 * scenario animations (Approved / Data blocked / Risk blocked / Compliance
 * hold) against the real node names. Sandbox trace data overlays the
 * animation when a recent run exists.
 *
 * When no agent_id is provided (or no agents are registered), the page
 * falls through to the canned 7-stage credit card underwriting pipeline
 * — same behavior as before so product-tour deep-links keep working.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button, Empty, Segmented, Select, Space, Tag, Tooltip } from 'antd';
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  WarningOutlined,
  PauseCircleOutlined,
  ExperimentOutlined,
  ReloadOutlined,
  InfoCircleOutlined,
} from '@ant-design/icons';
import { message } from 'antd';
import CreditCardPipeline, { RiskGauge } from '../components/pipeline/CreditCardPipeline';
import { ReprobeProvider, type ReprobeHandler } from '../components/pipeline/ReprobeContext';
import SandboxSummaryCard from '../components/SandboxSummaryCard';
import SimulationScene from '../components/simulation/SimulationScene';
import {
  useSimStore,
  type ControlState,
  type ScenarioName as Sim3DScenarioName,
} from '../components/simulation/ScenarioController';
import api from '../api/client';
import {
  usePipelineStore, CANNED_STAGES, CTRL,
  riskScore, riskLabel, monthlyCost,
  DEFAULT_GOV, type GovernanceConfig, type ScenarioName,
} from '../components/pipeline/pipelineStore';
import type { ScenarioKind } from '../components/pipeline/agentScenarioAdapter';
import { useAgents } from '../api/hooks/useAgents';
import { useSandboxRuns, useSandboxRunDetail } from '../api/hooks/useSandboxRuns';
import type { Agent } from '../api/types';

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

interface CannedScenario {
  name: ScenarioName;
  label: string;
  icon: React.ReactNode;
  color: string;
  desc: string;
  agentKind: ScenarioKind;
}

const SCENARIOS: CannedScenario[] = [
  { name: 'approved',        label: 'Approved',        icon: <CheckCircleOutlined />, color: '#22c55e', desc: 'Happy path — all stages pass',                    agentKind: 'approved' },
  { name: 'kyc_fail',        label: 'Data Blocked',    icon: <CloseCircleOutlined />, color: '#ef4444', desc: 'Data gate fails — Q8/Q25 redaction or mismatch', agentKind: 'data_blocked' },
  { name: 'risk_block',      label: 'Risk Blocked',    icon: <WarningOutlined />,     color: '#f97316', desc: 'Bias or risk threshold breached — Q14/Q28',      agentKind: 'risk_blocked' },
  { name: 'compliance_hold', label: 'Compliance Hold', icon: <PauseCircleOutlined />, color: '#eab308', desc: 'Q13 requires manual CIO sign-off',              agentKind: 'compliance_hold' },
];

function extractEnabledControls(agent: Agent | undefined): string[] {
  if (!agent?.governance_config_json) return [];
  const gc = agent.governance_config_json as Record<string, unknown>;
  const raw = gc.enabled_controls;
  if (Array.isArray(raw)) return raw.filter((v): v is string => typeof v === 'string');
  return [];
}

export default function Simulation3D() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { isRunning, runScenario, runAgentScenario, reset, config, setConfig, scenario, mode, dynamicStages } = usePipelineStore();
  const [showControls, setShowControls] = useState(false);
  const [viewMode, setViewMode] = useState<'2d' | '3d'>('2d');

  const agentId = searchParams.get('agent_id');
  // Simulation page is the ONE view that intentionally includes sandbox/test
  // agents in its agent picker dropdown — everywhere else filters them out.
  const agentsQuery = useAgents('all', { includeTest: true });
  const agents = agentsQuery.data?.agents ?? [];
  const selectedAgent = agentId ? agents.find((a) => a.id === agentId) : undefined;
  const sandboxRunsQuery = useSandboxRuns(agentId, { limit: 1 });
  const latestRun = sandboxRunsQuery.data?.runs?.[0];
  // Only fetch probe detail for a completed run — in-flight runs stream via WS
  // and would cause needless query churn while the runner writes rows.
  const latestRunId = latestRun && latestRun.status === 'completed' ? latestRun.id : null;
  const latestRunDetail = useSandboxRunDetail(latestRunId);

  useEffect(() => {
    const urlConfig = parseConfigFromURL(searchParams);
    if (urlConfig) setConfig(urlConfig);
  }, [searchParams, setConfig]);

  // Click-to-reprobe handler — exposed via ReprobeProvider so any Q-dot
  // nested under CreditCardPipeline (see components/pipeline/ReprobeContext.tsx)
  // can call it without prop-drilling. null when no agent is selected.
  const reprobeHandler: ReprobeHandler | null = useMemo(() => {
    if (!agentId) return null;
    return async (stageId: string, q: string) => {
      try {
        const { data } = await api.post(
          `/api/agents/${agentId}/sub-agents/${encodeURIComponent(stageId)}/reprobe`,
          { control: q },
        );
        if (data?.run_id) {
          message.success(`Re-probe queued: ${q} on ${stageId} (run ${data.run_id})`);
          sandboxRunsQuery.refetch();
        } else {
          message.warning(`Re-probe failed: ${data?.error || 'unknown'}`);
        }
      } catch (e) {
        message.error('Re-probe call failed');
      }
    };
  }, [agentId, sandboxRunsQuery]);

  // When switching in or out of agent mode, reset the store so stale
  // animation state doesn't leak into the new view.
  useEffect(() => {
    reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId]);

  // 3D idle heartbeat — every few seconds, briefly flash one random control
  // to 'firing' then back to 'idle'. Gives the scene a "governance is live,
  // eyes and ears are awake" feel when no scenario is running. Guards
  // against stomping an active scenario's state.
  useEffect(() => {
    if (viewMode !== '3d') return;
    const id = setInterval(() => {
      const st = useSimStore.getState();
      if (st.scenario !== 'none' || st.isRunning) return;
      const qs = Object.keys(st.controlStates);
      if (!qs.length) return;
      const picked = qs[Math.floor(Math.random() * qs.length)];
      useSimStore.setState({
        controlStates: { ...st.controlStates, [picked]: 'firing' },
      });
      window.setTimeout(() => {
        const cur = useSimStore.getState();
        if (cur.scenario !== 'none' || cur.isRunning) return;
        useSimStore.setState({
          controlStates: { ...cur.controlStates, [picked]: 'idle' },
        });
      }, 900);
    }, 3200);
    return () => clearInterval(id);
  }, [viewMode]);

  // 3D-scene adapter: the scene emits (qNumber, state); the reprobe
  // handler expects (stageId, q). 3D view has no per-stage concept so
  // we fire on a synthetic "3d-overview" stage — the backend treats
  // this as "reprobe this control across all sub-agents".
  const handle3DControlClick = useCallback((qNumber: string, _state: ControlState) => {
    if (!reprobeHandler) {
      message.info('Pick an agent to enable click-to-reprobe');
      return;
    }
    reprobeHandler('3d-overview', qNumber);
  }, [reprobeHandler]);

  const score = useMemo(() => riskScore(config), [config]);
  const risk = useMemo(() => riskLabel(score), [score]);
  const cost = useMemo(() => monthlyCost(config), [config]);

  // Bridge scenario buttons to the 3D store so clicks animate BOTH views.
  // Mapping the 4 canned scenario names → the 4 preset 3D scripts in
  // ScenarioController.runScenario(). Agent-mode kind follows the same map.
  const runSim3DScenario = useSimStore((s) => s.runScenario);
  const SIM3D_FROM_CANNED: Partial<Record<ScenarioName, Sim3DScenarioName>> = {
    approved: 'normal',
    kyc_fail: 'pii',
    risk_block: 'budget',
    compliance_hold: 'kill',
  };
  const SIM3D_FROM_AGENT_KIND: Record<string, Sim3DScenarioName> = {
    approved: 'normal',
    data_blocked: 'pii',
    risk_blocked: 'budget',
    compliance_hold: 'kill',
  };

  const runCanned = (name: ScenarioName) => {
    if (isRunning) return;
    runScenario(name);
    // Fire the 3D scene in parallel — cheap, isolated store, no conflict.
    runSim3DScenario(SIM3D_FROM_CANNED[name] ?? 'normal');
  };

  const runAgent = async (kind: ScenarioKind) => {
    if (!selectedAgent || isRunning) return;
    const enabledControls = extractEnabledControls(selectedAgent);
    // Overlay real sandbox probe results onto the scripted scenario so
    // fire_control steps colour/label by observed outcome instead of a
    // synthetic default. Only used when a completed run is available.
    const probes = latestRunDetail.data?.probes ?? [];
    const trace = probes.length
      ? probes.map((p) => ({
          control_id: p.control_id,
          status: p.status,
          duration_ms: p.duration_ms,
        }))
      : undefined;
    // Fire the 3D scene in parallel — same rationale as runCanned.
    runSim3DScenario(SIM3D_FROM_AGENT_KIND[kind] ?? 'normal');
    await runAgentScenario({
      subAgents: selectedAgent.sub_agents || [],
      edges: selectedAgent.workflow_edges || [],
      enabledControls,
      kind,
      sandboxTrace: trace,
    });
  };

  const inAgentMode = !!selectedAgent;
  const activeStages = inAgentMode && dynamicStages.length > 0 ? dynamicStages : CANNED_STAGES;

  const stageCountTag = inAgentMode
    ? `${(selectedAgent.sub_agents || []).length} SUB-AGENTS`
    : '7 STAGES';
  // When governance_config.enabled_controls is empty/absent, the SDK
  // defaults to "all 36 active controls" (Q1-Q36) — showing the literal
  // string "N CONTROLS" reads as a typo to any viewer. Fall back to
  // "ALL 36 CONTROLS" instead. The "30 CONTROLS" pipeline-mode default
  // refers to the 30 stages of the credit-card underwriting demo
  // (unrelated to the Q-control registry).
  const enabledCount = inAgentMode ? extractEnabledControls(selectedAgent).length : 0;
  const controlCountTag = inAgentMode
    ? (enabledCount > 0 ? `${enabledCount} CONTROLS` : 'ALL 36 CONTROLS')
    : '30 CONTROLS';

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', minHeight: 'calc(100vh - 64px)',
      background: 'linear-gradient(180deg, #0a0b10 0%, #0f1117 40%, #111318 100%)',
      margin: -24, padding: 0, position: 'relative',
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
            {inAgentMode ? `Agent: ${selectedAgent.name}` : 'Credit Card Underwriting Pipeline'}
          </span>
          <Tag color="blue">{stageCountTag}</Tag>
          <Tag color="purple">{controlCountTag}</Tag>
          {scenario !== 'none' && (
            <Tag color={SCENARIOS.find(s => s.name === scenario)?.color}>
              {SCENARIOS.find(s => s.name === scenario)?.label}
            </Tag>
          )}

          {/* Agent picker */}
          {agents.length > 0 && (
            <Select
              size="small"
              style={{ minWidth: 200, marginLeft: 12 }}
              placeholder="Pick an agent…"
              value={agentId ?? undefined}
              allowClear
              onChange={(v) => {
                const next = new URLSearchParams(searchParams);
                if (v) next.set('agent_id', v); else next.delete('agent_id');
                setSearchParams(next);
              }}
              options={agents.map((a) => ({ value: a.id, label: `${a.name} (${a.bu})` }))}
            />
          )}
        </Space>

        <Space size={16} align="center" wrap>
          <Segmented
            size="small"
            options={[{ label: '2D', value: '2d' }, { label: '3D', value: '3d' }]}
            value={viewMode}
            onChange={(v) => setViewMode(v as '2d' | '3d')}
          />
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
        {inAgentMode && (selectedAgent.sub_agents?.length ?? 0) === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={<span style={{ color: '#9ca3af' }}>This agent has no sub-agents registered yet.</span>}
          />
        ) : viewMode === '3d' ? (
          <ReprobeProvider handler={reprobeHandler}>
            <div style={{ width: '100%', height: 'calc(100vh - 260px)', minHeight: 500 }}>
              <SimulationScene onControlClick={handle3DControlClick} />
            </div>
          </ReprobeProvider>
        ) : (
          <ReprobeProvider handler={reprobeHandler}>
            <CreditCardPipeline />
          </ReprobeProvider>
        )}
      </div>

      {/* ── Sandbox summary card (top-right, agent mode only) ── */}
      {inAgentMode && (
        <div style={{ position: 'absolute', top: 64, right: 18, zIndex: 10 }}>
          <SandboxSummaryCard agentId={selectedAgent.id} />
        </div>
      )}

      {/* ── Bottom panel ── */}
      <div style={{
        padding: '14px 20px',
        background: 'rgba(15,17,23,0.88)', backdropFilter: 'blur(8px)',
        borderTop: '1px solid rgba(99,102,241,0.2)',
      }}>
        <div style={{ marginBottom: 12, display: 'flex', gap: 12, alignItems: 'flex-start', flexWrap: 'wrap' }}>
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

          <Button
            size="small" type="text"
            icon={<InfoCircleOutlined />}
            onClick={() => setShowControls(v => !v)}
            style={{ color: '#6b7280', fontSize: 11 }}
          >
            {showControls ? 'Hide' : 'Show'} Control Map
          </Button>
        </div>

        {showControls && (
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))',
            gap: 8, marginBottom: 14, maxHeight: 160, overflowY: 'auto',
            background: 'rgba(10,11,16,0.6)', borderRadius: 8, padding: 10,
          }}>
            {activeStages.map(stage => (
              <div key={stage.id}>
                <div style={{ fontWeight: 600, color: '#a5b4fc', fontSize: 10, textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 2 }}>
                  {stage.icon} {stage.name}
                </div>
                {stage.controls.map(q => (
                  <div key={q} style={{ fontSize: 11, color: '#9ca3af', paddingLeft: 6, lineHeight: 1.5 }}>
                    <span style={{ color: '#6366f1', fontWeight: 600 }}>{q}</span> {CTRL[q] ?? ''}
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {SCENARIOS.map(sc => (
            <Tooltip title={sc.desc} key={sc.name}>
              <Button
                type="primary"
                icon={sc.icon}
                disabled={isRunning || (inAgentMode && (selectedAgent.sub_agents?.length ?? 0) === 0)}
                onClick={() => inAgentMode ? runAgent(sc.agentKind) : runCanned(sc.name)}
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

        <div style={{ marginTop: 8, fontSize: 10, color: '#6b7280', textAlign: 'center' }}>
          Risk score: <span style={{ color: risk.color, fontWeight: 700 }}>{score} ({risk.text})</span>
          {inAgentMode && (<> · mode: <span style={{ color: '#a5b4fc' }}>agent ({mode})</span></>)}
        </div>
      </div>
    </div>
  );
}
