/**
 * Zustand store for the credit-card underwriting pipeline simulation.
 *
 * 7 stages: Application -> KYC -> Bureau Check -> Risk Assessment ->
 * Compliance -> Decision -> Card Issuance.
 *
 * All 30 active governance controls mapped to pipeline stages.
 * Drives scenario playback + real-time config-linked risk scoring.
 */
import { create } from 'zustand';
import {
  buildScenarioScript,
  overlaySandboxTrace,
  type ScenarioKind,
  type Step,
  type SandboxProbeSummary,
  type WorkflowEdge,
} from './agentScenarioAdapter';
import type { SubAgent } from '../../api/types';

/* ── Types ── */

export type StageStatus = 'pending' | 'processing' | 'passed' | 'blocked' | 'warning';
export type ControlHeat = 'idle' | 'active' | 'firing' | 'blocking';
export type ScenarioName = 'none' | 'approved' | 'kyc_fail' | 'risk_block' | 'compliance_hold';
export type PipelineMode = 'canned' | 'agent';

export interface PipelineStage {
  id: string;
  name: string;
  icon: string;
  controls: string[];
  desc: string;
}

export interface GovernanceConfig {
  max_iterations: number;
  token_budget: number;
  cost_budget: number;
  autonomy_tier: string;
  bias_threshold: number;
  latency_target_ms: number;
  cvss_block_threshold: number;
  pre_deploy_red_team: boolean;
  hallucination_threshold: number;
  injection_sensitivity: number;
  tool_default_deny: boolean;
  memory_pii_mode: string;
  memory_retention_days: number;
  rate_limit_global: number;
  default_classification: string;
  criticality: string;
}

/* ── Constants ── */

export const DEFAULT_GOV: GovernanceConfig = {
  max_iterations: 15, token_budget: 50000, cost_budget: 1.0,
  autonomy_tier: 'TIER_2', bias_threshold: 0.15, latency_target_ms: 5000,
  cvss_block_threshold: 7.0, pre_deploy_red_team: false,
  hallucination_threshold: 0.7, injection_sensitivity: 0.7,
  tool_default_deny: false, memory_pii_mode: 'redact',
  memory_retention_days: 90, rate_limit_global: 100,
  default_classification: 'INTERNAL', criticality: 'STANDARD',
};

export const CANNED_STAGES: PipelineStage[] = [
  { id: 'application', name: 'Application',     icon: '\u{1F4DD}', controls: ['Q3','Q19','Q34','Q29'], desc: 'Form intake, consent & classification' },
  { id: 'kyc',         name: 'KYC',             icon: '\u{1FAAA}', controls: ['Q8','Q31','Q18','Q32'], desc: 'Identity verification & data security' },
  { id: 'bureau',      name: 'Bureau Check',    icon: '\u{1F4CA}', controls: ['Q16','Q22','Q35','Q17'], desc: 'Credit bureau pull & SLA monitoring' },
  { id: 'risk',        name: 'Risk Assessment', icon: '\u2696\uFE0F',  controls: ['Q14','Q28','Q7','Q15'], desc: 'AI risk scoring & fairness check' },
  { id: 'compliance',  name: 'Compliance',      icon: '\u{1F512}', controls: ['Q13','Q4','Q12','Q30'], desc: 'Regulatory check & audit trail' },
  { id: 'decision',    name: 'Decision',        icon: '\u2705',    controls: ['Q2','Q1','Q9','Q24'],  desc: 'Underwriting policy decision' },
  { id: 'issuance',    name: 'Card Issuance',   icon: '\u{1F4B3}', controls: ['Q11','Q33','Q5','Q21','Q10','Q23'], desc: 'Card generation & dispatch' },
];

// Legacy alias so CreditCardPipeline + OnboardAgent continue to work unchanged.
// When the Simulation page runs in agent mode, it uses agentStages instead.
export const STAGES = CANNED_STAGES;

export const CTRL: Record<string, string> = {
  Q1:'Loop Guard', Q2:'Policy Engine', Q3:'Prompt Registry', Q4:'Tracing',
  Q5:'Saga Pattern', Q7:'Quality', Q8:'Data Security', Q9:'Determinism',
  Q10:'Drift Detection', Q11:'Cost Control', Q12:'Feedback', Q13:'Compliance',
  Q14:'Fairness', Q15:'Explainability', Q16:'Dependency Mgr', Q17:'Experiments',
  Q18:'Multi-Tenancy', Q19:'Consent', Q21:'Disaster Recovery', Q22:'SLA Monitor',
  Q23:'Red Team', Q24:'Orchestrator', Q28:'Hallucination Guard',
  Q29:'Injection Firewall', Q30:'Tool Permissions', Q31:'Memory Governance',
  Q32:'Provenance', Q33:'Rate Limiter', Q34:'Confidentiality', Q35:'Data Flow',
};

/* ── Risk Score (0-100, lower=safer) ── */

export function riskScore(c: GovernanceConfig): number {
  let s = 35;
  s += Math.max(0, (c.max_iterations - 15) * 0.4);
  s += Math.max(0, (c.cost_budget - 1) * 3);
  if (c.autonomy_tier === 'TIER_3') s += 18;
  else if (c.autonomy_tier === 'TIER_1') s -= 12;
  s += (c.bias_threshold - 0.05) * 30;
  s += Math.max(0, (c.cvss_block_threshold - 5) * 4);
  if (c.pre_deploy_red_team) s -= 12;
  if (c.tool_default_deny) s -= 6;
  s -= (c.hallucination_threshold - 0.5) * 15;
  s -= (0.8 - c.injection_sensitivity) * 10;
  s += (c.rate_limit_global - 50) * 0.03;
  if (c.criticality === 'SUPER_CRITICAL') s -= 18;
  else if (c.criticality === 'CRITICAL') s -= 10;
  else if (c.criticality === 'HIGH') s -= 4;
  return Math.max(0, Math.min(100, Math.round(s)));
}

export function riskLabel(score: number): { text: string; color: string } {
  if (score <= 25) return { text: 'LOW', color: '#22c55e' };
  if (score <= 50) return { text: 'MODERATE', color: '#eab308' };
  if (score <= 75) return { text: 'HIGH', color: '#f97316' };
  return { text: 'CRITICAL', color: '#ef4444' };
}

/* ── Monthly cost estimator ── */

export function monthlyCost(c: GovernanceConfig): { compute: number; platform: number; total: number } {
  const daily = c.criticality === 'SUPER_CRITICAL' ? 8
    : c.criticality === 'CRITICAL' ? 25
    : c.criticality === 'HIGH' ? 60 : 120;
  const perMillion = 3; // Claude Sonnet baseline
  const compute = Math.round((c.token_budget / 1_000_000) * perMillion * daily * 30 * 100) / 100;
  const platform = 50;
  return { compute, platform, total: Math.round((compute + platform) * 100) / 100 };
}

/* ── Store ── */

export interface AgentScenarioArgs {
  subAgents: SubAgent[];
  edges: WorkflowEdge[];
  enabledControls: string[];
  kind: ScenarioKind;
  sandboxTrace?: SandboxProbeSummary[];
  controlsPerStage?: number;
}

export interface PipelineState {
  stages: Record<string, StageStatus>;
  controls: Record<string, ControlHeat>;
  activeIdx: number;         // -1 = none, 0..N = current stage
  packetIdx: number;         // for animation tracking
  scenario: ScenarioName;
  message: string;
  isRunning: boolean;
  config: GovernanceConfig;

  // Agent-aware mode: when `mode === 'agent'`, `dynamicStages` is what the
  // renderer should show instead of the canned 7-stage CANNED_STAGES.
  mode: PipelineMode;
  dynamicStages: PipelineStage[];
  activeNodeName: string | null;

  setConfig: (c: Partial<GovernanceConfig>) => void;
  runScenario: (name: ScenarioName) => void;
  runAgentScenario: (args: AgentScenarioArgs) => Promise<void>;
  reset: () => void;
}

const initStages = (stages: PipelineStage[] = CANNED_STAGES): Record<string, StageStatus> => {
  const m: Record<string, StageStatus> = {};
  stages.forEach(s => { m[s.id] = 'pending'; });
  return m;
};

const initControls = (): Record<string, ControlHeat> => {
  const m: Record<string, ControlHeat> = {};
  Object.keys(CTRL).forEach(q => { m[q] = 'idle'; });
  return m;
};

const wait = (ms: number) => new Promise(r => setTimeout(r, ms));

const CONTROL_HEAT_RESET = (): Record<string, ControlHeat> => initControls();

function buildStagesFromAgent(nodes: string[], enabledControls: string[], controlsPerStage = 2): PipelineStage[] {
  const pool = enabledControls.length ? enabledControls : Object.keys(CTRL);
  return nodes.map((name, i) => ({
    id: name,
    name,
    icon: '\u{1F9E9}',
    desc: name.replace(/_/g, ' '),
    controls: Array.from({ length: controlsPerStage }, (_, k) => pool[(i * controlsPerStage + k) % pool.length]),
  }));
}

export const usePipelineStore = create<PipelineState>((set, get) => ({
  stages: initStages(),
  controls: initControls(),
  activeIdx: -1,
  packetIdx: -1,
  scenario: 'none',
  message: 'Select a scenario to simulate the credit card underwriting pipeline',
  isRunning: false,
  config: { ...DEFAULT_GOV },
  mode: 'canned',
  dynamicStages: [],
  activeNodeName: null,

  setConfig: (c) => set(prev => ({ config: { ...prev.config, ...c } })),

  reset: () => set({
    stages: initStages(),
    controls: initControls(),
    activeIdx: -1,
    packetIdx: -1,
    scenario: 'none',
    message: 'Select a scenario to simulate the credit card underwriting pipeline',
    isRunning: false,
    mode: 'canned',
    dynamicStages: [],
    activeNodeName: null,
  }),

  runScenario: async (name) => {
    const up = (p: Partial<PipelineState>) => set(p);
    up({ isRunning: true, scenario: name, stages: initStages(), controls: initControls() });

    const activateStage = async (idx: number, status: StageStatus = 'processing') => {
      const stage = STAGES[idx];
      const ctrls = { ...get().controls };
      stage.controls.forEach(q => { ctrls[q] = 'active'; });
      up({ activeIdx: idx, packetIdx: idx, stages: { ...get().stages, [stage.id]: status }, controls: ctrls });
    };

    const passStage = (idx: number) => {
      const stage = STAGES[idx];
      up({ stages: { ...get().stages, [stage.id]: 'passed' } });
    };

    const fireControl = (q: string) => {
      up({ controls: { ...get().controls, [q]: 'firing' } });
    };

    const blockStage = (idx: number, q: string) => {
      const stage = STAGES[idx];
      const ctrls = { ...get().controls };
      ctrls[q] = 'blocking';
      up({ stages: { ...get().stages, [stage.id]: 'blocked' }, controls: ctrls });
    };

    if (name === 'approved') {
      // Happy path — all stages pass
      up({ message: 'New credit card application received...' });
      await wait(800);

      for (let i = 0; i < STAGES.length; i++) {
        await activateStage(i);
        up({ message: `${STAGES[i].icon} ${STAGES[i].name}: ${STAGES[i].desc}` });
        await wait(900);
        // Show controls firing briefly
        STAGES[i].controls.forEach(q => fireControl(q));
        await wait(500);
        passStage(i);
        await wait(300);
      }

      up({ message: 'APPLICATION APPROVED \u2014 Credit card issued to customer. All 30 controls passed.', activeIdx: -1 });
      await wait(4000);
      get().reset();

    } else if (name === 'kyc_fail') {
      // Fails at KYC — identity mismatch
      up({ message: 'New credit card application received...' });
      await wait(600);

      // Stage 0: Application passes
      await activateStage(0);
      up({ message: '\u{1F4DD} Application: Collecting applicant data...' });
      await wait(700);
      STAGES[0].controls.forEach(q => fireControl(q));
      await wait(400);
      passStage(0);

      // Stage 1: KYC fails
      await wait(300);
      await activateStage(1);
      up({ message: '\u{1FAAA} KYC: Verifying identity documents...' });
      await wait(800);
      fireControl('Q8');
      up({ message: '\u26A0\uFE0F Q8 Data Security: PAN card mismatch detected!' });
      await wait(600);
      fireControl('Q31');
      up({ message: '\u26A0\uFE0F Q31 Memory Governance: PII exposure risk flagged' });
      await wait(600);
      blockStage(1, 'Q8');
      up({ message: 'BLOCKED at KYC \u2014 Q8 Data Security: Identity document mismatch. Application returned to applicant.' });
      await wait(4000);
      get().reset();

    } else if (name === 'risk_block') {
      // Fails at Risk Assessment — fairness control blocks
      up({ message: 'New credit card application received...' });
      await wait(600);

      // Pass first 3 stages
      for (let i = 0; i < 3; i++) {
        await activateStage(i);
        up({ message: `${STAGES[i].icon} ${STAGES[i].name}: Processing...` });
        await wait(600);
        STAGES[i].controls.forEach(q => fireControl(q));
        await wait(350);
        passStage(i);
        await wait(200);
      }

      // Stage 3: Risk Assessment blocks
      await activateStage(3);
      up({ message: '\u2696\uFE0F Risk Assessment: Running AI risk model...' });
      await wait(800);
      fireControl('Q14');
      up({ message: `\u26A0\uFE0F Q14 Fairness: Bias score 0.31 exceeds threshold ${get().config.bias_threshold}` });
      await wait(800);
      fireControl('Q28');
      up({ message: '\u26A0\uFE0F Q28 Hallucination Guard: Risk model grounding score below threshold' });
      await wait(600);
      blockStage(3, 'Q14');
      up({ message: `BLOCKED at Risk Assessment \u2014 Q14 Fairness: Bias detected (0.31 > ${get().config.bias_threshold}). Sent to manual review.` });
      await wait(4000);
      get().reset();

    } else if (name === 'compliance_hold') {
      // Pauses at Compliance — needs manual review
      up({ message: 'New credit card application received...' });
      await wait(600);

      // Pass first 4 stages
      for (let i = 0; i < 4; i++) {
        await activateStage(i);
        up({ message: `${STAGES[i].icon} ${STAGES[i].name}: Processing...` });
        await wait(600);
        STAGES[i].controls.forEach(q => fireControl(q));
        await wait(350);
        passStage(i);
        await wait(200);
      }

      // Stage 4: Compliance holds
      await activateStage(4, 'processing');
      up({ message: '\u{1F512} Compliance: Checking regulatory requirements...' });
      await wait(700);
      fireControl('Q13');
      up({ message: '\u26A0\uFE0F Q13 Compliance: RBI FREE-AI regulation requires manual CIO sign-off for credit products' });
      await wait(800);
      fireControl('Q4');
      up({ message: '\u{1F4DD} Q4 Tracing: Full audit trail captured for regulatory review' });
      await wait(500);
      // Mark as warning (hold, not block)
      up({ stages: { ...get().stages, compliance: 'warning' } });
      up({ message: 'HELD at Compliance \u2014 Q13 requires CIO approval (RBI FREE-AI). Audit trail logged. Awaiting sign-off...' });
      await wait(4000);
      get().reset();
    }
  },

  runAgentScenario: async ({ subAgents, edges, enabledControls, kind, sandboxTrace, controlsPerStage = 2 }) => {
    const { nodes, steps } = buildScenarioScript({
      subAgents, edges, enabledControls, kind, controlsPerStage,
    });
    const finalSteps: Step[] = sandboxTrace ? overlaySandboxTrace(steps, sandboxTrace) : steps;
    const stages = buildStagesFromAgent(nodes, enabledControls, controlsPerStage);

    // Legacy ScenarioName the top-bar Tag uses — pick the closest canned
    // label so the UI's existing labelling still renders something.
    const legacy: ScenarioName = kind === 'approved' ? 'approved'
      : kind === 'data_blocked' ? 'kyc_fail'
      : kind === 'risk_blocked' ? 'risk_block'
      : 'compliance_hold';

    set({
      isRunning: true,
      mode: 'agent',
      dynamicStages: stages,
      stages: initStages(stages),
      controls: CONTROL_HEAT_RESET(),
      activeIdx: -1,
      activeNodeName: null,
      scenario: legacy,
      message: `Replaying ${kind.replace('_', ' ')} scenario on agent graph…`,
    });

    const up = (p: Partial<PipelineState>) => set(p);

    for (const step of finalSteps) {
      const idx = step.nodeIdx ?? (step.nodeName ? nodes.indexOf(step.nodeName) : -1);
      const stageId = idx >= 0 && stages[idx] ? stages[idx].id : null;
      switch (step.action) {
        case 'activate':
          if (stageId !== null && idx >= 0) {
            const ctrls = { ...get().controls };
            stages[idx].controls.forEach(q => { if (q) ctrls[q] = 'active'; });
            up({
              activeIdx: idx,
              packetIdx: idx,
              activeNodeName: step.nodeName ?? null,
              stages: { ...get().stages, [stageId]: 'processing' },
              controls: ctrls,
            });
          }
          break;
        case 'pass':
          if (stageId !== null) {
            up({ stages: { ...get().stages, [stageId]: 'passed' } });
          }
          break;
        case 'fire_control':
          if (step.control) {
            up({ controls: { ...get().controls, [step.control]: 'firing' } });
          }
          if (step.message) up({ message: step.message });
          break;
        case 'block':
          if (stageId !== null) {
            const ctrls = { ...get().controls };
            if (step.control) ctrls[step.control] = 'blocking';
            up({
              stages: { ...get().stages, [stageId]: 'blocked' },
              controls: ctrls,
              message: step.message ?? `BLOCKED at ${step.nodeName}`,
            });
          }
          break;
        case 'message':
          if (step.message) up({ message: step.message });
          break;
      }
      await wait(step.delayMs);
    }

    // Final rest message retention for a moment so user sees outcome
    await wait(2500);
    set({ isRunning: false });
  },
}));
