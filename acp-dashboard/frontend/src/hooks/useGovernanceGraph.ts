import { useMemo } from 'react';
import dagre from '@dagrejs/dagre';
import type { Node, Edge } from '@xyflow/react';
import type { Agent, SubAgent, Process, ControlStatus } from '../api/types';

export interface FilterState {
  bu: string;
  framework: string;
  tier: string;
  status: string;
}

export type GroupBy = 'none' | 'bu' | 'process';
export type LayoutDir = 'TB' | 'LR';

type ControlState = 'active' | 'warning' | 'inactive';

export interface AgentNodeData {
  agent: Agent;
  controlStates: { q6: ControlState; q11: ControlState; q18: ControlState; q24: ControlState };
  isWorkflowParent: boolean;
  expanded: boolean;
  [key: string]: unknown;
}

export interface SubAgentNodeData {
  subAgent: SubAgent;
  parentAgentId: string;
  parentAgentName: string;
  [key: string]: unknown;
}

export interface ProcessGroupNodeData {
  label: string;
  agentCount: number;
  totalCost: number;
  status: string;
  [key: string]: unknown;
}

const AGENT_W = 240;
const AGENT_H = 140;
const SUB_W = 170;
const SUB_H = 90;
const GROUP_PADDING = 40;

function controlState(controls: ControlStatus[], agentId: string, qName: string): ControlState {
  const match = controls.find(c => c.agent_id === agentId && c.control_name === qName);
  return match?.status ?? 'inactive';
}

function buildLayout(
  nodes: Node[],
  edges: Edge[],
  dir: LayoutDir,
): Node[] {
  if (nodes.length === 0) return nodes;

  // Find which nodes are connected (have edges)
  const connectedIds = new Set<string>();
  for (const e of edges) {
    connectedIds.add(e.source);
    connectedIds.add(e.target);
  }

  const connectedNodes = nodes.filter(n => connectedIds.has(n.id));
  const standaloneNodes = nodes.filter(n => !connectedIds.has(n.id));

  const positioned = new Map<string, { x: number; y: number }>();

  // Layout connected nodes with dagre
  if (connectedNodes.length > 0 && edges.length > 0) {
    const g = new dagre.graphlib.Graph();
    g.setDefaultEdgeLabel(() => ({}));
    g.setGraph({ rankdir: dir, ranksep: 100, nodesep: 50, marginx: 40, marginy: 40 });
    for (const n of connectedNodes) {
      const w = n.type === 'subAgentNode' ? SUB_W : n.type === 'processGroupNode' ? 400 : AGENT_W;
      const h = n.type === 'subAgentNode' ? SUB_H : n.type === 'processGroupNode' ? 200 : AGENT_H;
      g.setNode(n.id, { width: w, height: h });
    }
    for (const e of edges) {
      if (connectedIds.has(e.source) && connectedIds.has(e.target)) {
        g.setEdge(e.source, e.target);
      }
    }
    dagre.layout(g);
    for (const n of connectedNodes) {
      const pos = g.node(n.id);
      positioned.set(n.id, { x: pos.x - (pos.width / 2), y: pos.y - (pos.height / 2) });
    }
  }

  // Layout standalone nodes in a grid
  if (standaloneNodes.length > 0) {
    const cols = Math.max(2, Math.ceil(Math.sqrt(standaloneNodes.length)));
    const gapX = AGENT_W + 40;
    const gapY = AGENT_H + 30;

    // Offset grid below dagre output
    let startY = 0;
    if (positioned.size > 0) {
      startY = Math.max(...Array.from(positioned.values()).map(p => p.y)) + AGENT_H + 60;
    }

    for (let i = 0; i < standaloneNodes.length; i++) {
      const col = i % cols;
      const row = Math.floor(i / cols);
      positioned.set(standaloneNodes[i].id, { x: col * gapX, y: startY + row * gapY });
    }
  }

  return nodes.map(n => ({
    ...n,
    position: positioned.get(n.id) || { x: 0, y: 0 },
  }));
}

export function useGovernanceGraph(
  agents: Agent[],
  processes: Process[],
  controls: ControlStatus[],
  filters: FilterState,
  groupBy: GroupBy,
  layoutDir: LayoutDir,
  expandedWorkflows: Set<string>,
) {
  return useMemo(() => {
    // 1. Filter
    const filtered = agents.filter(a =>
      (filters.bu === 'all' || a.bu === filters.bu) &&
      (filters.framework === 'all' || a.framework === filters.framework) &&
      (filters.tier === 'all' || a.autonomy_tier === filters.tier) &&
      (filters.status === 'all' || a.status === filters.status),
    );

    const nodes: Node[] = [];
    const edges: Edge[] = [];

    // 2. Group nodes
    if (groupBy === 'bu') {
      const buGroups = new Map<string, Agent[]>();
      for (const a of filtered) {
        const key = a.bu || 'Ungrouped';
        if (!buGroups.has(key)) buGroups.set(key, []);
        buGroups.get(key)!.push(a);
      }
      for (const [bu, groupAgents] of buGroups) {
        nodes.push({
          id: `group-${bu}`,
          type: 'processGroupNode',
          position: { x: 0, y: 0 },
          data: {
            label: bu,
            agentCount: groupAgents.length,
            totalCost: groupAgents.reduce((s, a) => s + (a.cost_usd || 0), 0),
            status: groupAgents.some(a => a.status === 'failed') ? 'degraded' : 'active',
          } satisfies ProcessGroupNodeData,
        });
      }
    } else if (groupBy === 'process') {
      const procMap = new Map<string, { proc: Process; agents: Agent[] }>();
      for (const p of processes) {
        if (!procMap.has(p.id)) procMap.set(p.id, { proc: p, agents: [] });
      }
      for (const a of filtered) {
        const matchProc = processes.find(p => p.agent_id === a.id);
        if (matchProc && procMap.has(matchProc.id)) {
          procMap.get(matchProc.id)!.agents.push(a);
        }
      }
      for (const [pid, { proc, agents: pAgents }] of procMap) {
        if (pAgents.length === 0) continue;
        nodes.push({
          id: `group-${pid}`,
          type: 'processGroupNode',
          position: { x: 0, y: 0 },
          data: {
            label: proc.name,
            agentCount: pAgents.length,
            totalCost: pAgents.reduce((s, a) => s + (a.cost_usd || 0), 0),
            status: proc.status || 'active',
          } satisfies ProcessGroupNodeData,
        });
      }
    }

    // 3. Agent nodes
    for (const a of filtered) {
      const isWf = a.is_workflow && a.sub_agents && a.sub_agents.length > 0;
      const expanded = expandedWorkflows.has(a.id);

      nodes.push({
        id: a.id,
        type: 'agentNode',
        position: { x: 0, y: 0 },
        data: {
          agent: a,
          controlStates: {
            q6: controlState(controls, a.id, 'Q6'),
            q11: controlState(controls, a.id, 'Q11'),
            q18: controlState(controls, a.id, 'Q18'),
            q24: controlState(controls, a.id, 'Q24'),
          },
          isWorkflowParent: !!isWf,
          expanded,
        } satisfies AgentNodeData,
      });

      // Link to group
      if (groupBy === 'bu' && a.bu) {
        edges.push({
          id: `e-group-${a.bu}-${a.id}`,
          source: `group-${a.bu}`,
          target: a.id,
          type: 'smoothstep',
          style: { stroke: '#c7d2fe', strokeWidth: 1 },
          animated: false,
        });
      } else if (groupBy === 'process') {
        const matchProc = processes.find(p => p.agent_id === a.id);
        if (matchProc) {
          edges.push({
            id: `e-group-${matchProc.id}-${a.id}`,
            source: `group-${matchProc.id}`,
            target: a.id,
            type: 'smoothstep',
            style: { stroke: '#c7d2fe', strokeWidth: 1 },
            animated: false,
          });
        }
      }

      // 4. Sub-agent nodes (if expanded) — use real edges from scan if available
      if (isWf && expanded) {
        const subs = a.sub_agents;
        const realEdges = a.workflow_edges || [];

        // Create sub-agent nodes
        for (const sa of subs) {
          const nodeId = `${a.id}__sub__${sa.name}`;
          nodes.push({
            id: nodeId,
            type: 'subAgentNode',
            position: { x: 0, y: 0 },
            data: {
              subAgent: sa,
              parentAgentId: a.id,
              parentAgentName: a.name,
            } satisfies SubAgentNodeData,
          });
        }

        // Build edges from detected topology or fallback to parallel fan-out
        if (realEdges.length > 0) {
          // Use real edges from code scan (LangGraph add_edge, CrewAI process)
          const subNameSet = new Set(subs.map(s => s.name));
          for (const re of realEdges) {
            const srcId = subNameSet.has(re.source)
              ? `${a.id}__sub__${re.source}` : a.id;
            const tgtId = subNameSet.has(re.target)
              ? `${a.id}__sub__${re.target}` : a.id;
            if (srcId !== tgtId) {
              edges.push({
                id: `e-${srcId}-${tgtId}`,
                source: srcId,
                target: tgtId,
                type: 'smoothstep',
                animated: true,
                style: {
                  stroke: re.type === 'conditional' ? '#ea580c' : '#6366f1',
                  strokeWidth: 1.5,
                  strokeDasharray: re.type === 'conditional' ? '5,5' : undefined,
                },
              });
            }
          }
          // Connect parent to any sub-agent that has no incoming edge from another sub-agent
          const targetsFromSubs = new Set(
            realEdges.filter(e => subNameSet.has(e.source)).map(e => e.target),
          );
          for (const sa of subs) {
            if (!targetsFromSubs.has(sa.name)) {
              const nodeId = `${a.id}__sub__${sa.name}`;
              edges.push({
                id: `e-${a.id}-${nodeId}`,
                source: a.id,
                target: nodeId,
                type: 'smoothstep',
                animated: sa.status === 'active',
                style: { stroke: '#6366f1', strokeWidth: 1.5 },
              });
            }
          }
        } else {
          // Fallback: parallel fan-out from parent
          for (const sa of subs) {
            const nodeId = `${a.id}__sub__${sa.name}`;
            edges.push({
              id: `e-${a.id}-${nodeId}`,
              source: a.id,
              target: nodeId,
              type: 'smoothstep',
              animated: sa.status === 'active',
              style: { stroke: '#6366f1', strokeWidth: 1.5 },
            });
          }
        }
      }
    }

    // 5. Layout with dagre
    const laidOut = buildLayout(nodes, edges, layoutDir);

    return { nodes: laidOut, edges };
  }, [agents, processes, controls, filters, groupBy, layoutDir, expandedWorkflows]);
}
