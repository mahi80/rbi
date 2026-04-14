import { memo } from 'react';
import { type NodeProps } from '@xyflow/react';
import { Tag } from 'antd';
import type { ProcessGroupNodeData } from '../../../hooks/useGovernanceGraph';

function ProcessGroupNode({ data }: NodeProps) {
  const d = data as ProcessGroupNodeData;

  return (
    <div className="process-group-node">
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <span style={{ fontWeight: 600, fontSize: 13, color: '#4338ca' }}>{d.label}</span>
        <Tag color="default" style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
          {d.agentCount} agent{d.agentCount !== 1 ? 's' : ''}
        </Tag>
        <span style={{ fontSize: 10, color: '#6b7280' }}>
          ${d.totalCost.toFixed(2)} total
        </span>
      </div>
    </div>
  );
}

export default memo(ProcessGroupNode);
