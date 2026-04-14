import { useCallback, useEffect, useRef } from 'react';
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useReactFlow,
  ReactFlowProvider,
  type Node,
  type Edge,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';

import AgentNode from './nodes/AgentNode';
import SubAgentNode from './nodes/SubAgentNode';
import ProcessGroupNode from './nodes/ProcessGroupNode';

const nodeTypes = {
  agentNode: AgentNode,
  subAgentNode: SubAgentNode,
  processGroupNode: ProcessGroupNode,
};

const miniMapNodeColor = (node: Node) => {
  if (node.type === 'processGroupNode') return '#c7d2fe';
  if (node.type === 'subAgentNode') return '#a5b4fc';
  return '#6366f1';
};

interface GovernanceCanvasProps {
  nodes: Node[];
  edges: Edge[];
  onNodeClick: (nodeId: string, nodeType: string) => void;
  searchHighlight?: string;
}

function CanvasInner({ nodes, edges, onNodeClick, searchHighlight }: GovernanceCanvasProps) {
  const { fitView, setCenter } = useReactFlow();
  const prevLen = useRef(nodes.length);

  // Fit view when node count changes
  useEffect(() => {
    if (nodes.length !== prevLen.current) {
      prevLen.current = nodes.length;
      setTimeout(() => fitView({ padding: 0.15, duration: 300 }), 50);
    }
  }, [nodes.length, fitView]);

  // Pan to search result
  useEffect(() => {
    if (!searchHighlight) return;
    const target = nodes.find(n =>
      n.type === 'agentNode' &&
      ((n.data as Record<string, unknown>).agent as { name: string })?.name
        ?.toLowerCase().includes(searchHighlight.toLowerCase()),
    );
    if (target) {
      setCenter(target.position.x + 120, target.position.y + 70, { zoom: 1.2, duration: 500 });
    }
  }, [searchHighlight, nodes, setCenter]);

  const handleNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
    onNodeClick(node.id, node.type || '');
  }, [onNodeClick]);

  // Highlighted nodes for search
  const styledNodes = nodes.map(n => {
    if (!searchHighlight) return n;
    const isAgent = n.type === 'agentNode';
    const name = isAgent
      ? ((n.data as Record<string, unknown>).agent as { name: string })?.name || ''
      : '';
    const match = name.toLowerCase().includes(searchHighlight.toLowerCase());
    return {
      ...n,
      style: {
        ...n.style,
        opacity: !isAgent || match ? 1 : 0.3,
        transition: 'opacity 0.2s',
      },
    };
  });

  return (
    <ReactFlow
      nodes={styledNodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodeClick={handleNodeClick}
      nodesDraggable={false}
      nodesConnectable={false}
      elementsSelectable
      fitView
      fitViewOptions={{ padding: 0.15 }}
      minZoom={0.1}
      maxZoom={2}
      proOptions={{ hideAttribution: true }}
    >
      <Background gap={20} size={1} color="#e5e7eb" />
      <Controls showInteractive={false} />
      <MiniMap
        nodeColor={miniMapNodeColor}
        maskColor="rgba(99,102,241,0.08)"
        style={{ border: '1px solid #e5e7eb', borderRadius: 8 }}
      />
    </ReactFlow>
  );
}

export default function GovernanceCanvas(props: GovernanceCanvasProps) {
  return (
    <ReactFlowProvider>
      <CanvasInner {...props} />
    </ReactFlowProvider>
  );
}
