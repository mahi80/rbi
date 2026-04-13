import type { SubAgent } from '../api/types';

interface WorkflowFlowProps {
  subAgents: SubAgent[];
  onNodeClick?: (subAgent: SubAgent) => void;
}

export default function WorkflowFlow({ subAgents, onNodeClick }: WorkflowFlowProps) {
  if (!subAgents || subAgents.length === 0) {
    return <div style={{ color: '#9096ab', fontSize: 13 }}>No sub-agents configured</div>;
  }

  return (
    <div className="workflow-flow">
      {subAgents.map((sa, i) => (
        <span key={sa.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <span
            className={`workflow-node ${sa.status || 'pending'}`}
            onClick={(e) => { e.stopPropagation(); onNodeClick?.(sa); }}
            style={{ cursor: onNodeClick ? 'pointer' : 'default' }}
            title={`Click to monitor ${sa.name}`}
          >
            {sa.name}
          </span>
          {i < subAgents.length - 1 && <span className="workflow-arrow">&rarr;</span>}
        </span>
      ))}
    </div>
  );
}
