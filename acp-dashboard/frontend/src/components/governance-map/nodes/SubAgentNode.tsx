import { memo } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag, Tooltip } from 'antd';
import type { SubAgentNodeData } from '../../../hooks/useGovernanceGraph';

const tierColor: Record<string, string> = { TIER_1: 'green', TIER_2: 'blue', TIER_3: 'purple' };
const statusDot: Record<string, string> = {
  active: '#16a34a', pending: '#eab308', failed: '#dc2626',
};

function SubAgentNode({ data }: NodeProps) {
  const d = data as SubAgentNodeData;
  const { subAgent: sa } = d;
  const spent = sa.cost || 0;
  const budget = sa.budget || 0;

  return (
    <div className="sub-agent-node">
      <Handle type="target" position={Position.Left} style={{ background: '#6366f1', width: 6, height: 6 }} />
      <Handle type="source" position={Position.Right} style={{ background: '#6366f1', width: 6, height: 6 }} />

      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
        <Tooltip title={`Status: ${sa.status || 'pending'}`}>
          <span style={{
            width: 7, height: 7, borderRadius: '50%',
            background: statusDot[sa.status] || '#9ca3af',
            display: 'inline-block', flexShrink: 0,
          }} />
        </Tooltip>
        <span style={{ fontWeight: 600, fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {sa.name}
        </span>
      </div>

      {/* Role */}
      {sa.role && (
        <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 4, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {sa.role}
        </div>
      )}

      {/* Bottom row */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4 }}>
        <Tag color={tierColor[sa.tier] || 'default'} style={{ fontSize: 9, lineHeight: '14px', padding: '0 3px', margin: 0 }}>
          {sa.tier}
        </Tag>
        <span style={{ fontSize: 10, color: '#6b7280' }}>
          ${spent.toFixed(2)}{budget > 0 ? ` / $${budget.toFixed(2)}` : ''}
        </span>
      </div>
    </div>
  );
}

export default memo(SubAgentNode);
