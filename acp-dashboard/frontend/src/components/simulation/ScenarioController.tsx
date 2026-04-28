/**
 * Zustand store for the 3D governance simulation.
 *
 * Drives the 4 scenarios — Normal Run, PII Block, Budget Exceeded,
 * Kill from Dashboard — by stepping through timed state transitions.
 * Each component in the 3D scene reads from this store and animates
 * accordingly.
 */
import { create } from 'zustand';

export type AgentState = 'idle' | 'running' | 'paused' | 'blocked' | 'killed';
export type ControlState = 'active' | 'firing' | 'blocking' | 'idle';
export type ScenarioName = 'none' | 'normal' | 'pii' | 'budget' | 'kill';

// All 36 controls (Q1-Q36) with their ring assignment.
// v59.6 — was 32; now mirrors the SDK's _meta.py registry which has 36
// contiguous entries. Ring split is 12/12/12 (safety/compliance/monitor)
// for visual balance; ring assignment follows each control's _meta.py
// category (Safety/Security → safety, Compliance/Access → compliance,
// Observability/Metrics/Operations/Reliability → monitor).
export interface ControlDef {
  q: string;
  name: string;
  ring: 'safety' | 'compliance' | 'monitor';
}

export const CONTROLS: ControlDef[] = [
  // Ring 1: Safety (inner) — 12 controls
  { q: 'Q1',  name: 'Loop Guard',        ring: 'safety' },
  { q: 'Q2',  name: 'Policy Engine',     ring: 'safety' },
  { q: 'Q5',  name: 'Saga Pattern',      ring: 'safety' },
  { q: 'Q8',  name: 'Data Security',     ring: 'safety' },
  { q: 'Q9',  name: 'Determinism',       ring: 'safety' },
  { q: 'Q16', name: 'Dependency Mgr',    ring: 'safety' },
  { q: 'Q20', name: 'Agent Auth',        ring: 'safety' },
  { q: 'Q21', name: 'Disaster Recovery', ring: 'safety' },
  { q: 'Q24', name: 'Orchestrator',      ring: 'safety' },
  { q: 'Q25', name: 'PII / DLP',         ring: 'safety' },
  { q: 'Q33', name: 'Rate Limiter',      ring: 'safety' },
  { q: 'Q36', name: 'MCP Server Trust',  ring: 'safety' },
  // Ring 2: Compliance (middle) — 12 controls
  { q: 'Q6',  name: 'Autonomy Tiers',      ring: 'compliance' },
  { q: 'Q13', name: 'Compliance',          ring: 'compliance' },
  { q: 'Q14', name: 'Fairness',            ring: 'compliance' },
  { q: 'Q19', name: 'Consent',             ring: 'compliance' },
  { q: 'Q26', name: 'Data Residency',      ring: 'compliance' },
  { q: 'Q28', name: 'Hallucination Guard', ring: 'compliance' },
  { q: 'Q29', name: 'Injection Firewall',  ring: 'compliance' },
  { q: 'Q30', name: 'Tool Permissions',    ring: 'compliance' },
  { q: 'Q31', name: 'Memory Governance',   ring: 'compliance' },
  { q: 'Q32', name: 'Provenance',          ring: 'compliance' },
  { q: 'Q34', name: 'Confidentiality',     ring: 'compliance' },
  { q: 'Q35', name: 'Data Flow',           ring: 'compliance' },
  // Ring 3: Monitor (outer) — 12 controls
  { q: 'Q3',  name: 'Prompt Registry',   ring: 'monitor' },
  { q: 'Q4',  name: 'Tracing',           ring: 'monitor' },
  { q: 'Q7',  name: 'Quality Tracker',   ring: 'monitor' },
  { q: 'Q10', name: 'Drift Detection',   ring: 'monitor' },
  { q: 'Q11', name: 'Cost Control',      ring: 'monitor' },
  { q: 'Q12', name: 'Feedback Capture',  ring: 'monitor' },
  { q: 'Q15', name: 'Explainability',    ring: 'monitor' },
  { q: 'Q17', name: 'Experiments',       ring: 'monitor' },
  { q: 'Q18', name: 'Multi-Tenancy',     ring: 'monitor' },
  { q: 'Q22', name: 'SLA Monitor',       ring: 'monitor' },
  { q: 'Q23', name: 'Red Team',          ring: 'monitor' },
  { q: 'Q27', name: 'Incident Escalation', ring: 'monitor' },
];

export interface SimState {
  agentState: AgentState;
  controlStates: Record<string, ControlState>;
  activeParticleTarget: string | null;
  particleColor: string;
  iterations: number;
  cost: number;
  tokens: number;
  scenario: ScenarioName;
  message: string;
  isRunning: boolean;

  runScenario: (name: ScenarioName) => void;
  reset: () => void;
  _step: (updates: Partial<SimState>) => void;
}

const initialControlStates: Record<string, ControlState> = {};
CONTROLS.forEach((c) => {
  initialControlStates[c.q] = 'idle';
});

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

export const useSimStore = create<SimState>((set, get) => ({
  agentState: 'idle',
  controlStates: { ...initialControlStates },
  activeParticleTarget: null,
  particleColor: '#22c55e',
  iterations: 0,
  cost: 0,
  tokens: 0,
  scenario: 'none',
  message: 'Click a scenario to begin',
  isRunning: false,

  _step: (updates) => set(updates),

  reset: () =>
    set({
      agentState: 'idle',
      controlStates: { ...initialControlStates },
      activeParticleTarget: null,
      particleColor: '#22c55e',
      iterations: 0,
      cost: 0,
      tokens: 0,
      scenario: 'none',
      message: 'Click a scenario to begin',
      isRunning: false,
    }),

  runScenario: async (name) => {
    const s = get()._step;
    set({ isRunning: true, scenario: name });

    if (name === 'normal') {
      s({ agentState: 'running', message: 'Agent starting...' });
      await delay(600);

      // Activate all controls
      const allActive: Record<string, ControlState> = {};
      CONTROLS.forEach((c) => (allActive[c.q] = 'active'));
      s({ controlStates: allActive, message: 'All 36 controls armed' });
      await delay(800);

      // Run 10 iterations
      for (let i = 1; i <= 10; i++) {
        const target = CONTROLS[i % CONTROLS.length];
        s({
          iterations: i,
          cost: +(i * 0.03).toFixed(2),
          tokens: i * 1200,
          activeParticleTarget: target.q,
          particleColor: '#22c55e',
          message: `Iteration ${i}/10 — ${target.name} checking...`,
        });
        await delay(500);
        s({ activeParticleTarget: null });
        await delay(200);
      }

      s({ agentState: 'idle', message: 'Task completed successfully', activeParticleTarget: null });
      await delay(2000);
      get().reset();

    } else if (name === 'pii') {
      s({ agentState: 'running', message: 'Agent processing loan application...' });
      const allActive: Record<string, ControlState> = {};
      CONTROLS.forEach((c) => (allActive[c.q] = 'active'));
      s({ controlStates: allActive });
      await delay(800);

      // 3 normal iterations
      for (let i = 1; i <= 3; i++) {
        s({ iterations: i, cost: +(i * 0.02).toFixed(2), tokens: i * 800, message: `Iteration ${i} — processing...`, activeParticleTarget: CONTROLS[i].q, particleColor: '#22c55e' });
        await delay(500);
        s({ activeParticleTarget: null });
        await delay(200);
      }

      // Q8 fires!
      s({
        activeParticleTarget: 'Q8',
        particleColor: '#ef4444',
        message: 'PII DETECTED — SSN found in agent output!',
        controlStates: { ...allActive, Q8: 'blocking' },
      });
      await delay(1000);

      s({
        agentState: 'blocked',
        message: 'OUTPUT BLOCKED by Q8 Data Security — PII redacted, alert sent to BU Head',
        activeParticleTarget: null,
      });
      await delay(3000);
      get().reset();

    } else if (name === 'budget') {
      s({ agentState: 'running', message: 'Agent processing — budget $5.00' });
      const allActive: Record<string, ControlState> = {};
      CONTROLS.forEach((c) => (allActive[c.q] = 'active'));
      s({ controlStates: allActive });
      await delay(600);

      // Cost climbs
      const costs = [0.5, 1.2, 2.0, 3.0, 3.5, 4.0, 4.2, 5.0, 7.0, 10.0];
      for (let i = 0; i < costs.length; i++) {
        const cost = costs[i];
        s({ iterations: i + 1, cost, tokens: (i + 1) * 3000, activeParticleTarget: 'Q11', particleColor: cost < 4 ? '#22c55e' : cost < 5 ? '#eab308' : '#ef4444' });

        if (cost >= 4 && cost < 5) {
          s({ controlStates: { ...allActive, Q11: 'firing' }, message: `SOFT LIMIT — $${cost.toFixed(2)} is ${((cost / 5) * 100).toFixed(0)}% of budget. Warning sent.` });
        } else if (cost >= 5 && cost < 10) {
          s({ agentState: 'paused', controlStates: { ...allActive, Q11: 'firing' }, message: `APPROVAL REQUIRED — $${cost.toFixed(2)} exceeds budget. Agent paused. Waiting for CIO approval...` });
        } else if (cost >= 10) {
          s({ agentState: 'killed', controlStates: { ...allActive, Q11: 'blocking' }, message: `HARD BLOCK — $${cost.toFixed(2)} is 200% of budget. Agent TERMINATED.`, activeParticleTarget: null });
        } else {
          s({ message: `Running — cost: $${cost.toFixed(2)} / $5.00` });
        }
        await delay(700);
      }
      await delay(3000);
      get().reset();

    } else if (name === 'kill') {
      s({ agentState: 'running', message: 'Agent running normally...' });
      const allActive: Record<string, ControlState> = {};
      CONTROLS.forEach((c) => (allActive[c.q] = 'active'));
      s({ controlStates: allActive, iterations: 5, cost: 1.2, tokens: 6000 });
      await delay(1500);

      s({ message: 'Operator clicked KILL on Governance Map...', particleColor: '#ef4444' });
      await delay(800);

      s({
        message: 'Kill command sent via heartbeat response...',
        activeParticleTarget: 'Q1',
        particleColor: '#ef4444',
      });
      await delay(600);

      // Kill sequence
      const allDark: Record<string, ControlState> = {};
      CONTROLS.forEach((c) => (allDark[c.q] = 'idle'));
      s({
        agentState: 'killed',
        controlStates: allDark,
        activeParticleTarget: null,
        message: 'AGENT KILLED — force-stop on heartbeat. Audit logged. Controls deactivated.',
      });
      await delay(4000);
      get().reset();
    }
  },
}));
