/**
 * Pure-function adapter that converts an agent's sub-agent graph + enabled
 * controls into a playback script for the Simulation page.
 *
 * Works on the shape exposed by GET /api/agents/{id}:
 *   - sub_agents: {name, status, tier, role, calls, cost, budget}[]
 *   - workflow_edges: {source, target, type}[]
 *   - governance_config.enabled_controls: string[] (e.g. ["Q1","Q8",...])
 *
 * Produces a Step[] that the pipelineStore replays using its existing
 * activateStage / fireControl / blockStage primitives, but parameterised
 * over the agent's actual node names.
 */
import type { SubAgent } from '../../api/types';

export type ScenarioKind =
  | 'approved'
  | 'data_blocked'
  | 'risk_blocked'
  | 'compliance_hold';

export type StepAction = 'activate' | 'pass' | 'fire_control' | 'block' | 'message';

export interface Step {
  action: StepAction;
  nodeIdx?: number;
  nodeName?: string;
  control?: string;
  message?: string;
  delayMs: number;
}

export interface WorkflowEdge {
  source: string;
  target: string;
  type: string;
}

/**
 * BFS from START so branches (parallel paths) surface in a reasonable order
 * without needing a real topological sort. Ties broken by the order each
 * node was first discovered. If the graph has no START node (legacy data),
 * fall back to the order sub_agents arrived in.
 */
export function orderedNodes(subAgents: SubAgent[], edges: WorkflowEdge[]): string[] {
  const names = new Set(subAgents.map((s) => s.name));
  const adj = new Map<string, string[]>();
  for (const e of edges) {
    const list = adj.get(e.source) ?? [];
    list.push(e.target);
    adj.set(e.source, list);
  }
  const hasStart = edges.some((e) => e.source === 'START');
  if (!hasStart) return subAgents.map((s) => s.name);

  const visited = new Set<string>();
  const ordered: string[] = [];
  const queue: string[] = ['START'];
  while (queue.length) {
    const cur = queue.shift()!;
    if (visited.has(cur)) continue;
    visited.add(cur);
    if (names.has(cur)) ordered.push(cur);
    const next = adj.get(cur) ?? [];
    for (const n of next) if (!visited.has(n)) queue.push(n);
  }
  // Append any orphan sub-agents (not reachable from START)
  for (const s of subAgents) if (!visited.has(s.name)) ordered.push(s.name);
  return ordered;
}

const BLOCK_HEURISTIC: Record<ScenarioKind, string[]> = {
  approved: [],
  data_blocked: ['doc_verification', 'doc_collection', 'kyc', 'intake_loan_details'],
  risk_blocked: ['risk_assessment', 'fraud_detection', 'score_aggregation', 'risk'],
  compliance_hold: ['compliance', 'decision'],
};

const SCENARIO_CONTROLS: Record<ScenarioKind, string[]> = {
  approved: [],
  data_blocked: ['Q8', 'Q25', 'Q31'],
  risk_blocked: ['Q14', 'Q23', 'Q28'],
  compliance_hold: ['Q13', 'Q4'],
};

function firstExisting(candidates: string[], nodes: string[]): string | null {
  const lowered = new Map(nodes.map((n) => [n.toLowerCase(), n]));
  for (const c of candidates) {
    const hit = lowered.get(c.toLowerCase());
    if (hit) return hit;
    // Substring match as fallback ("doc_*" etc.)
    const prefix = c.toLowerCase();
    for (const n of nodes) {
      if (n.toLowerCase().startsWith(prefix)) return n;
    }
  }
  return null;
}

function resolveBlockNode(kind: ScenarioKind, nodes: string[]): string | null {
  if (kind === 'approved') return null;
  const exact = firstExisting(BLOCK_HEURISTIC[kind], nodes);
  if (exact) return exact;
  if (nodes.length === 0) return null;
  return nodes[Math.max(0, Math.floor(nodes.length * 0.7) - 1)];
}

export interface BuildScenarioArgs {
  subAgents: SubAgent[];
  edges: WorkflowEdge[];
  enabledControls: string[];
  kind: ScenarioKind;
  controlsPerStage?: number;
}

/**
 * Build a playback script for a scenario. The pipelineStore consumes this
 * and calls activateStage/fireControl/blockStage in the order the script
 * dictates.
 */
export function buildScenarioScript({
  subAgents,
  edges,
  enabledControls,
  kind,
  controlsPerStage = 2,
}: BuildScenarioArgs): { nodes: string[]; steps: Step[] } {
  const nodes = orderedNodes(subAgents, edges);
  const blockNode = resolveBlockNode(kind, nodes);
  const scenarioControls = SCENARIO_CONTROLS[kind].filter((q) =>
    enabledControls.includes(q),
  );

  const controlPool = enabledControls.length
    ? enabledControls
    : Object.keys(SCENARIO_CONTROLS).flatMap((k) => SCENARIO_CONTROLS[k as ScenarioKind]);

  const steps: Step[] = [];

  if (nodes.length === 0) {
    steps.push({
      action: 'message',
      message: 'Agent has no sub-agents defined — nothing to simulate.',
      delayMs: 800,
    });
    return { nodes, steps };
  }

  steps.push({ action: 'message', message: 'Synthetic invocation dispatched…', delayMs: 600 });

  for (let i = 0; i < nodes.length; i++) {
    const name = nodes[i];
    steps.push({ action: 'activate', nodeIdx: i, nodeName: name, delayMs: 500 });
    steps.push({
      action: 'message',
      nodeName: name,
      message: `Executing ${name}…`,
      delayMs: 400,
    });

    // Fire a couple of enabled controls per stage — bias toward ones that
    // are part of the scenario's signature when we're near the block node.
    const picks: string[] = [];
    if (name === blockNode && scenarioControls.length) {
      picks.push(...scenarioControls);
    } else {
      for (let k = 0; k < controlsPerStage && controlPool.length; k++) {
        picks.push(controlPool[(i * controlsPerStage + k) % controlPool.length]);
      }
    }
    for (const q of picks) {
      steps.push({ action: 'fire_control', nodeName: name, control: q, delayMs: 250 });
    }

    if (name === blockNode) {
      steps.push({
        action: 'block',
        nodeIdx: i,
        nodeName: name,
        control: scenarioControls[0] ?? picks[0] ?? 'Q13',
        message: blockMessage(kind, name, scenarioControls[0] ?? picks[0]),
        delayMs: 700,
      });
      break;
    }

    steps.push({ action: 'pass', nodeIdx: i, nodeName: name, delayMs: 250 });
  }

  if (kind === 'approved') {
    steps.push({
      action: 'message',
      message: 'AGENT RUN APPROVED — all governance controls passed.',
      delayMs: 600,
    });
  }

  return { nodes, steps };
}

function blockMessage(kind: ScenarioKind, node: string, control?: string): string {
  const q = control ?? '';
  switch (kind) {
    case 'data_blocked':
      return `BLOCKED at ${node} — ${q} Data/PII gate failed`;
    case 'risk_blocked':
      return `BLOCKED at ${node} — ${q} risk threshold breached`;
    case 'compliance_hold':
      return `HELD at ${node} — ${q} requires CIO sign-off`;
    default:
      return `BLOCKED at ${node}`;
  }
}

export interface SandboxProbeSummary {
  control_id: string;
  status: string; // pass|fail|skipped|timeout|...
  duration_ms?: number;
}

/**
 * Overlay real sandbox probe results on a scenario script. For any
 * fire_control step whose control matches a probe, swap its status
 * into the step metadata so the Simulation layer can colour it by
 * the *actual* observed outcome instead of the synthetic default.
 */
export function overlaySandboxTrace(
  steps: Step[],
  probes: SandboxProbeSummary[],
): Step[] {
  if (!probes.length) return steps;
  const byControl = new Map(probes.map((p) => [p.control_id, p]));
  return steps.map((s) => {
    if (s.action !== 'fire_control' || !s.control) return s;
    const match = byControl.get(s.control);
    if (!match) return s;
    return { ...s, message: `${s.control}: real sandbox result = ${match.status}` };
  });
}
