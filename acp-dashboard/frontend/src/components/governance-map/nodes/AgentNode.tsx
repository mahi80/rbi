import { memo, type MouseEvent } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag, Progress, Tooltip } from 'antd';
import {
  CheckCircleOutlined, LockOutlined, LinkOutlined, DollarOutlined,
  ClusterOutlined, ExpandOutlined, CompressOutlined,
  WarningOutlined, PauseCircleOutlined, StopOutlined,
  ExclamationCircleOutlined, CloseCircleOutlined,
  PlayCircleOutlined, SafetyOutlined, ThunderboltOutlined,
} from '@ant-design/icons';
import type { AgentNodeData } from '../../../hooks/useGovernanceGraph';

const tierColor: Record<string, string> = { TIER_1: 'green', TIER_2: 'blue', TIER_3: 'purple' };
const statusBorder: Record<string, string> = {
  running: '#16a34a', active: '#16a34a', idle: '#3b82f6',
  stopped: '#9ca3af', paused: '#ca8a04', degraded: '#ea580c',
  failed: '#dc2626', pending: '#eab308', killed: '#7f1d1d',
};
const statusTagColor: Record<string, string> = {
  running: 'green', active: 'green', idle: 'blue',
  stopped: 'default', paused: 'gold', degraded: 'orange',
  failed: 'red', pending: 'gold', killed: 'red', escalated: 'orange',
};
const fwColor: Record<string, string> = {
  LangGraph: '#2563eb', CrewAI: '#7c3aed', MCP: '#059669', A2A: '#d97706',
  Azure: '#0078d4', Bedrock: '#ff9900', Databricks: '#ff3621', Copilot: '#6366f1', OpenAI: '#10a37f',
  langgraph: '#2563eb', crewai: '#7c3aed', databricks: '#ff3621', bedrock: '#ff9900', azure: '#0078d4',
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

  const needsApproval = a.require_approval;
  const hasPending = (a.pending_approvals || 0) > 0;
  const isStopped = a.status === 'stopped' || a.status === 'killed';
  const isPaused = a.status === 'paused';
  const isFailed = a.status === 'failed' || a.status === 'degraded' || a.status === 'escalated';

  const handleExpandClick = (e: MouseEvent) => {
    e.stopPropagation();
    window.dispatchEvent(new CustomEvent('toggle-workflow', { detail: { agentId: a.id } }));
  };

  const handleAction = (action: string) => (e: MouseEvent) => {
    e.stopPropagation();
    window.dispatchEvent(new CustomEvent('agent-action', { detail: { agentId: a.id, action } }));
  };

  // Opens the dedicated Agent Actions drawer with reason field + recent-action
  // history. Tiny icon shortcuts still work for power users.
  const handleOpenActionsDrawer = (e: MouseEvent) => {
    e.stopPropagation();
    window.dispatchEvent(new CustomEvent('open-actions-drawer', { detail: { agentId: a.id } }));
  };

  const isActive = a.status === 'running' || a.status === 'active' || a.status === 'escalated' || a.status === 'degraded';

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
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 4 }}>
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

      {/* Status & warning badges */}
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 4 }}>
        <Tag
          color={statusTagColor[a.status] || 'default'}
          style={{ fontSize: 9, lineHeight: '14px', padding: '0 4px', margin: 0 }}
        >
          {a.status?.toUpperCase()}
        </Tag>
        {needsApproval && (
          <Tooltip title={hasPending ? `${a.pending_approvals} pending — click to go to Approvals` : 'Human approval required'}>
            <Tag
              icon={<ExclamationCircleOutlined />}
              color={hasPending ? 'red' : 'orange'}
              style={{ fontSize: 9, lineHeight: '14px', padding: '0 4px', margin: 0, cursor: hasPending ? 'pointer' : 'default' }}
              onClick={hasPending ? (e: React.MouseEvent) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent('navigate-to', { detail: { path: '/approvals' } })); } : undefined}
            >
              {hasPending ? `${a.pending_approvals} PENDING` : 'APPROVAL'}
            </Tag>
          </Tooltip>
        )}
        {isPaused && (
          <Tag icon={<PauseCircleOutlined />} color="gold" style={{ fontSize: 9, lineHeight: '14px', padding: '0 4px', margin: 0 }}>
            PAUSED
          </Tag>
        )}
        {isStopped && (
          <Tag icon={<StopOutlined />} color="default" style={{ fontSize: 9, lineHeight: '14px', padding: '0 4px', margin: 0 }}>
            {a.status === 'killed' ? 'KILLED' : 'STOPPED'}
          </Tag>
        )}
        {isFailed && (
          <Tag icon={a.status === 'failed' ? <CloseCircleOutlined /> : <WarningOutlined />} color="red" style={{ fontSize: 9, lineHeight: '14px', padding: '0 4px', margin: 0 }}>
            {a.status?.toUpperCase()}
          </Tag>
        )}
      </div>

      {/* Budget bar */}
      <div style={{ marginBottom: 4 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: '#6b7280', marginBottom: 2 }}>
          <span>Budget</span>
          <span>${spent.toFixed(2)} / ${budget.toFixed(2)}</span>
        </div>
        <Progress percent={pct} size="small" strokeColor={barColor} showInfo={false} />
      </div>

      {/* Control indicators + action buttons row */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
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
        <div className="agent-actions" style={{ display: 'flex', gap: 3 }}>
          <Tooltip title="Open actions drawer (with confirmations + reason + history)">
            <span onClick={handleOpenActionsDrawer} className="action-btn action-open-drawer">
              <ThunderboltOutlined />
            </span>
          </Tooltip>
          {isFailed && (
            <Tooltip title="Clear escalation">
              <span onClick={handleAction('deescalate')} className="action-btn action-deescalate">
                <SafetyOutlined />
              </span>
            </Tooltip>
          )}
          {isPaused && (
            <Tooltip title="Resume">
              <span onClick={handleAction('resume')} className="action-btn action-resume">
                <PlayCircleOutlined />
              </span>
            </Tooltip>
          )}
          {isActive && (
            <Tooltip title="Pause">
              <span onClick={handleAction('pause')} className="action-btn action-pause">
                <PauseCircleOutlined />
              </span>
            </Tooltip>
          )}
          {!isStopped && (
            <Tooltip title="Stop">
              <span onClick={handleAction('stop')} className="action-btn action-stop">
                <StopOutlined />
              </span>
            </Tooltip>
          )}
          {!isStopped && (
            <Tooltip title="Kill">
              <span onClick={handleAction('kill')} className="action-btn action-kill">
                <CloseCircleOutlined />
              </span>
            </Tooltip>
          )}
        </div>
      </div>
    </div>
  );
}

export default memo(AgentNode);
