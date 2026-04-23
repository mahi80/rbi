/**
 * AgentActionsDrawer — safer, more contextual action UX for an agent.
 *
 * The governance-map card has 4 tiny action icons (deescalate / pause / stop /
 * kill) that fire instantly with no confirmation context. That's a footgun.
 * This drawer fronts the same 5 backend mutations with:
 *
 *   1. Richer status context (budget, heartbeat freshness, iterations).
 *   2. Confirmation dialog with an optional reason textarea.
 *   3. Typed-confirmation gate for kill (re-uses KillConfirmModal pattern).
 *   4. Recent-actions table so operators see who did what when.
 *
 * Opened via a global 'open-actions-drawer' CustomEvent emitted by the agent
 * card's "Actions" button.
 */
import { useEffect, useMemo, useState } from 'react';
import {
  Drawer, Descriptions, Tag, Button, Space, Input, Modal, Table, Alert, Tooltip,
} from 'antd';
import {
  PlayCircleOutlined, PauseCircleOutlined, StopOutlined,
  CloseCircleOutlined, SafetyOutlined, HistoryOutlined,
} from '@ant-design/icons';
import { useAgentAction, useKillAgent } from '../../api/hooks/useAgents';
import type { Agent } from '../../api/types';

const { TextArea } = Input;

type ActionKind = 'pause' | 'resume' | 'stop' | 'kill' | 'deescalate';

interface AgentActionsDrawerProps {
  agent: Agent | null;
  open: boolean;
  onClose: () => void;
}

interface AuditRow {
  id: string;
  tool_name: string;
  user_role: string;
  reason: string;
  created_at: string;
}

const statusTone: Record<string, 'green' | 'orange' | 'red' | 'gold' | 'default'> = {
  active: 'green', running: 'green', idle: 'green',
  degraded: 'orange', escalated: 'orange', paused: 'gold',
  failed: 'red', killed: 'red', stopped: 'default', pending: 'gold',
};

function actionLabel(k: ActionKind): string {
  return { pause: 'Pause', resume: 'Resume', stop: 'Stop', kill: 'Kill', deescalate: 'Clear Escalation' }[k];
}

function secondsSince(isoOrTs: string | number | undefined): string {
  if (!isoOrTs) return '—';
  const t = typeof isoOrTs === 'number' ? isoOrTs * 1000 : new Date(isoOrTs).getTime();
  const diff = Math.round((Date.now() - t) / 1000);
  if (diff < 60) return `${diff}s ago`;
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  return `${Math.round(diff / 3600)}h ago`;
}

export default function AgentActionsDrawer({ agent, open, onClose }: AgentActionsDrawerProps) {
  const agentAction = useAgentAction();
  const killAgent = useKillAgent();

  const [pending, setPending] = useState<ActionKind | null>(null);
  const [reason, setReason] = useState('');
  const [killConfirm, setKillConfirm] = useState('');
  const [recent, setRecent] = useState<AuditRow[]>([]);
  const [loadingRecent, setLoadingRecent] = useState(false);

  // Pull last 10 agent-action audit rows for this agent whenever the drawer opens.
  useEffect(() => {
    if (!open || !agent) return;
    setLoadingRecent(true);
    fetch(`/api/audit?agent_id=${encodeURIComponent(agent.id)}&tool_name_prefix=agent_action&limit=10`, { credentials: 'include' })
      .then(r => r.ok ? r.json() : { rows: [] })
      .then(d => setRecent(Array.isArray(d) ? d : (d.rows || d.entries || [])))
      .catch(() => setRecent([]))
      .finally(() => setLoadingRecent(false));
  }, [open, agent]);

  // v38: split 'stopped' (soft, recoverable) from 'killed' (terminal) so the
  // Resume button can surface for a stopped agent. Previously both were
  // folded into isStopped which gated every action off — a stopped agent
  // had an empty "Available actions" panel.
  const isActive = agent?.status === 'running' || agent?.status === 'active' || agent?.status === 'escalated' || agent?.status === 'degraded';
  const isPaused = agent?.status === 'paused';
  const isStopped = agent?.status === 'stopped';
  const isKilled = agent?.status === 'killed';
  const isEscalated = agent?.status === 'failed' || agent?.status === 'degraded' || agent?.status === 'escalated';

  const canKillConfirm = useMemo(
    () => agent != null && killConfirm.trim() === `KILL ${agent.agent_code || agent.name}`,
    [killConfirm, agent]
  );

  const openConfirm = (k: ActionKind) => {
    setPending(k);
    setReason('');
    setKillConfirm('');
  };

  const closeConfirm = () => {
    setPending(null);
    setReason('');
    setKillConfirm('');
  };

  const runAction = () => {
    if (!agent || !pending) return;
    const action = pending;
    const body = reason.trim() ? { reason: reason.trim() } : undefined;
    if (action === 'kill') {
      killAgent.mutate({ id: agent.id, body }, {
        onSuccess: () => { closeConfirm(); onClose(); },
      });
    } else {
      agentAction.mutate({ agentId: agent.id, action, body }, {
        onSuccess: () => { closeConfirm(); },
      });
    }
  };

  if (!agent) return null;

  return (
    <>
      <Drawer
        title={<Space><span>Actions — {agent.name}</span><Tag color={statusTone[agent.status] || 'default'}>{agent.status?.toUpperCase()}</Tag></Space>}
        open={open}
        onClose={onClose}
        width={560}
      >
        <Descriptions size="small" column={2} bordered style={{ marginBottom: 16 }}>
          <Descriptions.Item label="Code">{agent.agent_code || '—'}</Descriptions.Item>
          <Descriptions.Item label="BU">{agent.bu}</Descriptions.Item>
          <Descriptions.Item label="Framework">{agent.framework}</Descriptions.Item>
          <Descriptions.Item label="Tier">{agent.autonomy_tier}</Descriptions.Item>
          <Descriptions.Item label="Budget">${(agent.cost_usd || 0).toFixed(2)} / ${(agent.cost_budget || 0).toFixed(2)}</Descriptions.Item>
          <Descriptions.Item label="Iterations">{agent.iterations || 0}</Descriptions.Item>
          <Descriptions.Item label="Last heartbeat" span={2}>{secondsSince(agent.last_heartbeat)}</Descriptions.Item>
        </Descriptions>

        <div style={{ marginBottom: 8, fontWeight: 600, fontSize: 13 }}>Available actions</div>
        <Space wrap size={[8, 8]} style={{ marginBottom: 24 }}>
          {isEscalated && (
            <Tooltip title="Clear the failed / degraded state and return to active. Use after investigating the cause.">
              <Button icon={<SafetyOutlined />} onClick={() => openConfirm('deescalate')}>
                Clear Escalation
              </Button>
            </Tooltip>
          )}
          {(isPaused || isStopped) && !isKilled && (
            <Tooltip title={isStopped
              ? 'Resume from stopped state — status flips to running on the next heartbeat.'
              : 'Resume normal operation — next heartbeat will unblock tool calls.'}>
              <Button type="primary" icon={<PlayCircleOutlined />} onClick={() => openConfirm('resume')}>
                Resume
              </Button>
            </Tooltip>
          )}
          {isActive && (
            <Tooltip title="Soft pause — SDK halts tool calls on next heartbeat but state is preserved.">
              <Button icon={<PauseCircleOutlined />} onClick={() => openConfirm('pause')}>
                Pause
              </Button>
            </Tooltip>
          )}
          {!isStopped && !isKilled && (
            <Tooltip title="Stop the agent cleanly. Can be resumed later.">
              <Button danger icon={<StopOutlined />} onClick={() => openConfirm('stop')}>
                Stop
              </Button>
            </Tooltip>
          )}
          {!isKilled && (
            <Tooltip title="Hard kill — terminates the agent and is not recoverable.">
              <Button danger type="primary" icon={<CloseCircleOutlined />} onClick={() => openConfirm('kill')}>
                Kill
              </Button>
            </Tooltip>
          )}
        </Space>

        <div style={{ marginTop: 8, fontWeight: 600, fontSize: 13 }}>
          <HistoryOutlined /> Recent actions
        </div>
        <Table
          size="small"
          rowKey="id"
          dataSource={recent}
          loading={loadingRecent}
          pagination={false}
          locale={{ emptyText: 'No recent agent-level actions recorded' }}
          columns={[
            { title: 'When', dataIndex: 'created_at', render: (v: string) => secondsSince(v), width: 90 },
            { title: 'Who', dataIndex: 'user_role', width: 110 },
            {
              title: 'Action',
              dataIndex: 'tool_name',
              render: (t: string) => <Tag>{(t || '').replace('agent_action.', '')}</Tag>,
              width: 120,
            },
            { title: 'Reason', dataIndex: 'reason', ellipsis: true },
          ]}
          style={{ marginTop: 8 }}
        />
      </Drawer>

      {/* Confirmation modal — same shape for all actions, with Kill getting the
          typed-confirmation gate. */}
      <Modal
        open={pending != null}
        title={pending ? `Confirm: ${actionLabel(pending)} ${agent.name}` : ''}
        onCancel={closeConfirm}
        onOk={runAction}
        okText={pending === 'kill' ? 'Kill agent' : actionLabel(pending || 'pause')}
        okButtonProps={{
          danger: pending === 'stop' || pending === 'kill',
          disabled: pending === 'kill' && !canKillConfirm,
          loading: pending === 'kill' ? killAgent.isPending : agentAction.isPending,
        }}
        width={480}
      >
        {pending === 'kill' && (
          <Alert
            type="error"
            message="This action is irreversible"
            description={`Kill terminates the agent process and marks it as killed in the registry. Type "KILL ${agent.agent_code || agent.name}" below to confirm.`}
            style={{ marginBottom: 12 }}
            showIcon
          />
        )}
        {pending === 'kill' && (
          <Input
            placeholder={`Type KILL ${agent.agent_code || agent.name} to confirm`}
            value={killConfirm}
            onChange={e => setKillConfirm(e.target.value)}
            style={{ marginBottom: 12 }}
            autoFocus
          />
        )}
        <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 6 }}>
          Reason {pending === 'stop' || pending === 'kill' ? '(required)' : '(optional)'} — goes to the audit log.
        </div>
        <TextArea
          placeholder="e.g. investigating unexpected spend spike at 02:14 UTC"
          rows={3}
          value={reason}
          onChange={e => setReason(e.target.value)}
        />
      </Modal>
    </>
  );
}
