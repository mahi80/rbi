import { useMemo, useState } from 'react';
import {
  ReactFlow, Background, Controls, MiniMap, ReactFlowProvider,
  type Node, type Edge,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Card, Select, Space, Typography, Tag, Empty, Drawer, Descriptions, Alert, Checkbox } from 'antd';
import { NodeIndexOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import api from '../../api/client';
import { useAgents } from '../../api/hooks/useAgents';

const { Title, Text } = Typography;

type Exposure = 'pii_access' | 'financial' | 'external_network' | 'destructive';

interface SurfaceNode {
  id: string;
  type: 'agent' | 'tool' | 'mcp' | 'external' | 'datasource';
  label: string;
  x: number; y: number;
  exposure: Exposure[];
  extra: Record<string, unknown>;
}

interface SurfaceEdge {
  source: string; target: string; label?: string;
}

interface SurfaceResponse {
  agent_id: string;
  agent_name: string;
  agent_code: string;
  bu: string;
  score: number | null;
  nodes: SurfaceNode[];
  edges: SurfaceEdge[];
  aggregate: Record<string, number>;
}

const EXPOSURE_COLOR: Record<Exposure, string> = {
  pii_access: '#dc2626',
  financial: '#eab308',
  external_network: '#ea580c',
  destructive: '#7c3aed',
};

const NODE_BG: Record<SurfaceNode['type'], string> = {
  agent: '#6366f1',
  tool: '#0ea5e9',
  mcp: '#a855f7',
  external: '#f59e0b',
  datasource: '#14b8a6',
};

function exposureRingColor(node: SurfaceNode): string | undefined {
  if (node.exposure.length === 0) return undefined;
  // Priority: destructive > pii > financial > external_network
  for (const e of ['destructive', 'pii_access', 'financial', 'external_network'] as Exposure[]) {
    if (node.exposure.includes(e)) return EXPOSURE_COLOR[e];
  }
  return undefined;
}

function toFlowNode(n: SurfaceNode, highlight: Set<Exposure>): Node {
  const ringColor = exposureRingColor(n);
  const dimmed = highlight.size > 0 && !n.exposure.some((e) => highlight.has(e)) && n.type !== 'agent';
  return {
    id: n.id,
    type: 'default',
    position: { x: n.x, y: n.y },
    data: {
      label: (
        <div style={{ textAlign: 'center', padding: '4px 6px' }}>
          <div style={{ fontSize: 10, opacity: 0.85, textTransform: 'uppercase', letterSpacing: 0.5 }}>
            {n.type}
          </div>
          <div style={{ fontWeight: 600, fontSize: 12 }}>{n.label}</div>
        </div>
      ),
    },
    style: {
      background: NODE_BG[n.type],
      color: 'white',
      border: ringColor ? `3px solid ${ringColor}` : '1px solid rgba(255,255,255,0.3)',
      borderRadius: 8,
      padding: 0,
      width: n.type === 'agent' ? 200 : 160,
      opacity: dimmed ? 0.25 : 1,
      transition: 'opacity 0.2s',
    },
  };
}

function toFlowEdge(e: SurfaceEdge): Edge {
  return {
    id: `${e.source}->${e.target}`,
    source: e.source,
    target: e.target,
    label: e.label,
    style: { stroke: '#94a3b8', strokeWidth: 1.5 },
    labelStyle: { fontSize: 10, fill: '#64748b' },
    animated: false,
  };
}

function useAgentSurface(agentId: string | undefined) {
  return useQuery<SurfaceResponse>({
    queryKey: ['cyber-risk', 'surface', agentId],
    queryFn: () => api.get(`/api/cyber-risk/surface/${agentId}`).then((r) => r.data),
    enabled: Boolean(agentId),
  });
}

function CanvasInner({ surface, highlight, onNodeClick }: {
  surface: SurfaceResponse;
  highlight: Set<Exposure>;
  onNodeClick: (n: SurfaceNode) => void;
}) {
  const flowNodes = useMemo(() => surface.nodes.map((n) => toFlowNode(n, highlight)), [surface.nodes, highlight]);
  const flowEdges = useMemo(() => surface.edges.map(toFlowEdge), [surface.edges]);
  const idToNode = useMemo(() => Object.fromEntries(surface.nodes.map((n) => [n.id, n])), [surface.nodes]);

  return (
    <ReactFlow
      nodes={flowNodes}
      edges={flowEdges}
      onNodeClick={(_, n) => { const sn = idToNode[n.id]; if (sn) onNodeClick(sn); }}
      fitView
      minZoom={0.3}
      maxZoom={1.5}
      proOptions={{ hideAttribution: true }}
    >
      <Background gap={20} />
      <Controls />
      <MiniMap
        nodeColor={(n) => {
          const sn = idToNode[n.id];
          return sn ? NODE_BG[sn.type] : '#94a3b8';
        }}
      />
    </ReactFlow>
  );
}

export default function AttackSurface() {
  const [sp, setSp] = useSearchParams();
  const agentId = sp.get('agent_id') || '';
  const [highlight, setHighlight] = useState<Set<Exposure>>(new Set());
  const [picked, setPicked] = useState<SurfaceNode | null>(null);

  const { data: agentsData } = useAgents();
  const { data: surface, isLoading, error } = useAgentSurface(agentId || undefined);
  const agents = agentsData?.agents || [];

  const setAgent = (id: string) => {
    const next = new URLSearchParams(sp);
    if (id) next.set('agent_id', id); else next.delete('agent_id');
    setSp(next, { replace: true });
  };

  const toggleExposure = (e: Exposure) => {
    setHighlight((prev) => {
      const next = new Set(prev);
      if (next.has(e)) next.delete(e); else next.add(e);
      return next;
    });
  };

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <NodeIndexOutlined /> AI Attack Surface
          </Title>
          <Text type="secondary">
            Per-agent graph: tools · MCP servers · external endpoints · data sources, ringed by exposure class.
          </Text>
        </div>
        <Space>
          <Select
            placeholder="Pick an agent"
            value={agentId || undefined}
            onChange={setAgent}
            style={{ width: 320 }}
            showSearch
            optionFilterProp="label"
            options={agents.map((a) => ({
              label: a.agent_code ? `${a.name} (${a.agent_code})` : a.name,
              value: a.id,
            }))}
          />
        </Space>
      </Space>

      {!agentId && (
        <Alert
          type="info"
          showIcon
          message="Pick an agent to see its attack surface"
          description="The graph fans out from the agent: tools above, MCP servers below, external endpoints right, data sources left. Coloured rings flag exposure: red = PII, gold = financial, orange = external network, purple = destructive / drifted-MCP."
        />
      )}

      {error && (
        <Alert type="error" showIcon message="Failed to load surface" description={String(error)} />
      )}

      {agentId && surface && (
        <>
          {/* Aggregate chips + exposure filter */}
          <Card style={{ marginBottom: 12 }} size="small">
            <Space size={16} wrap>
              <Text strong>Surface:</Text>
              <Tag color="blue">{surface.aggregate.tools} tools</Tag>
              <Tag color="purple">{surface.aggregate.mcps} MCP</Tag>
              <Tag color="orange">{surface.aggregate.external} external</Tag>
              <Tag color="cyan">{surface.aggregate.datasources} data sources</Tag>
              <Text type="secondary" style={{ marginLeft: 24 }}>Highlight exposure:</Text>
              {(['pii_access', 'financial', 'external_network', 'destructive'] as Exposure[]).map((e) => (
                <Checkbox
                  key={e}
                  checked={highlight.has(e)}
                  onChange={() => toggleExposure(e)}
                >
                  <Tag color={EXPOSURE_COLOR[e]} style={{ marginLeft: 4 }}>
                    {e.replace('_', ' ')}
                  </Tag>
                </Checkbox>
              ))}
            </Space>
          </Card>

          {surface.nodes.length === 0 && (
            <Card>
              <Empty description="No tools or MCP servers attached to this agent yet." />
            </Card>
          )}

          {surface.nodes.length > 0 && (
            <Card bodyStyle={{ padding: 0, height: 640 }} loading={isLoading}>
              <ReactFlowProvider>
                <CanvasInner
                  surface={surface}
                  highlight={highlight}
                  onNodeClick={(n) => setPicked(n)}
                />
              </ReactFlowProvider>
            </Card>
          )}

          <Drawer
            title={picked ? `${picked.type.toUpperCase()} · ${picked.label}` : ''}
            open={!!picked}
            onClose={() => setPicked(null)}
            width={420}
          >
            {picked && (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <div>
                  {picked.exposure.length === 0
                    ? <Tag>no flagged exposure</Tag>
                    : picked.exposure.map((e) => (
                        <Tag key={e} color={EXPOSURE_COLOR[e]}>{e.replace('_', ' ')}</Tag>
                      ))
                  }
                </div>
                {Object.keys(picked.extra).length > 0 && (
                  <Descriptions column={1} bordered size="small">
                    {Object.entries(picked.extra).map(([k, v]) => (
                      <Descriptions.Item key={k} label={k}>
                        {v === null || v === undefined ? '—' : String(v)}
                      </Descriptions.Item>
                    ))}
                  </Descriptions>
                )}
              </Space>
            )}
          </Drawer>
        </>
      )}
    </div>
  );
}
