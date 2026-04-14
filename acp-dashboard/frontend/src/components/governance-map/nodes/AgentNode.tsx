import { memo, type MouseEvent } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag, Progress, Tooltip } from 'antd';
import {
  CheckCircleOutlined, LockOutlined, LinkOutlined, DollarOutlined,
  ClusterOutlined, ExpandOutlined, CompressOutlined,
} from '@ant-design/icons';
import type { AgentNodeData } from '../../../hooks/useGovernanceGraph';

const tierColor: Record<string, string> = { TIER_1: 'green', TIER_2: 'blue', TIER_3: 'purple' };
const statusBorder: Record<string, string> = {
  running: '#16a34a', active: '#16a34a', idle: '#3b82f6',
  stopped: '#9ca3af', degraded: '#ea580c', failed: '#dc2626', pending: '#eab308',
};
const fwColor: Record<string, string> = {
  LangGraph: '#2563eb', CrewAI: '#7c3aed', MCP: '#059669', A2A: '#d97706',
  Azure: '#0078d4', Bedrock: '#ff9900', Databricks: '#ff3621', Copilot: '#6366f1', OpenAI: '#10a37f',
};
const ctrlIcon: Record<string, typeof CheckCircleOutlined> = {
  q6: CheckCircleOutlined, q11: DollarOutlined, q18: LockOutlined, q24: LinkOutlined,
};
const ctrlLabel: Record<string, string> = {
  q6: 'Q6 Human Approval', q11: 'Q11 Cost Control', q18: 'Q18 Data Isolation', q24: 'Q24 Orchestration',
};
const stateColor: Record<string, string> = { active: '#dcfce7', warning: '#fef3c7', inactive: '#f3f4f6' };
const stateText: Record<string, string> = { active: '#166534', warning: '#92400e', inactive: '#9ca3af' };

function AgentNode({ data }: NodeProps) {
  const d = data as AgentNodeData;
  const { agent: a, controlStates, isWorkflowParent, expanded } = d;
  const spent = a.cost_usd || 0;
  const budget = a.cost_budget || 1;
  const pct = Math.min(Math.round((spent / budget) * 100), 100);
  const barColor = pct > 80 ? '#dc2626' : pct > 50 ? '#ea580c' : '#16a34a';

  const handleExpandClick = (e: MouseEvent) => {
    e.stopPropagation();
    // Dispatch custom event for the canvas to handle
    window.dispatchEvent(new CustomEvent('toggle-workflow', { detail: { agentId: a.id } }));
  };

  return (
    <div
      className="agent-node"
      style={{ borderLeft: `3px solid ${statusBorder[a.status] || '#9ca3af'}` }}
    >
      <Handle type="target" position={Position.Left} style={{ background: '#6366f1' }} />
      <Handle type="source" position={Position.Right} style={{ background: '#6366f1' }} />

      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4, marginBottom: 4 }}>
        <span style={{ fontWeight: 600, fontSize: 13, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>
          {a.name}
        </span>
        {isWorkflowParent && (
          <Tooltip title={expanded ? 'Collapse sub-agents' : 'Expand sub-agents'}>
            <span onClick={handleExpandClick} style={{ cursor: 'pointer', fontSize: 12, color: '#6366f1' }}>
              {expanded ? <CompressOutlined /> : <ExpandOutlined />}
              <ClusterOutlined style={{ marginLeft: 2 }} />
              <span style={{ fontSize: 10, marginLeft: 2 }}>{a.sub_agents?.length || 0}</span>
            </span>
          </Tooltip>
        )}
      </div>

      {/* Tags row */}
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 6 }}>
        {a.framework && (
          <Tag color={fwColor[a.framework] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
            {a.framework}
          </Tag>
        )}
        <Tag color={tierColor[a.autonomy_tier] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
          {a.autonomy_tier}
        </Tag>
        {a.agent_code && (
          <span style={{ fontSize: 10, color: '#9096ab' }}>{a.agent_code}</span>
        )}
      </div>

      {/* Budget bar */}
      <div style={{ marginBottom: 6 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: '#6b7280', marginBottom: 2 }}>
          <span>Budget</span>
          <span>${spent.toFixed(2)} / ${budget.toFixed(2)}</span>
        </div>
        <Progress percent={pct} size="small" strokeColor={barColor} showInfo={false} />
      </div>

      {/* Control indicators */}
      <div className="control-indicators">
        {(['q6', 'q11', 'q18', 'q24'] as const).map(q => {
          const state = controlStates[q];
          const Icon = ctrlIcon[q];
          return (
            <Tooltip key={q} title={`${ctrlLabel[q]}: ${state}`}>
              <div className="control-indicator" style={{ background: stateColor[state], color: stateText[state] }}>
                <Icon style={{ fontSize: 11 }} />
              </div>
            </Tooltip>
          );
        })}
      </div>
    </div>
  );
}

export default memo(AgentNode);
