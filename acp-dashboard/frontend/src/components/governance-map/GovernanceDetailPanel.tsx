import { Drawer, Descriptions, Tag, Table, Statistic, Row, Col, Button, Empty, Alert, Space, Tooltip, Tabs, Switch } from 'antd';
import {
  MonitorOutlined, CheckCircleOutlined, WarningOutlined, MinusCircleOutlined,
  PlayCircleOutlined, PauseCircleOutlined, StopOutlined, CloseCircleOutlined, SafetyOutlined,
} from '@ant-design/icons';
import { useNavigate, useSearchParams } from 'react-router-dom';
import type { Agent, ControlStatus } from '../../api/types';
import IntegrationTestsPanel from '../IntegrationTestsPanel';
import { useToggleControl } from '../../api/hooks/useToggleControl';
import { useToggleCanary } from '../../api/hooks/useToggleCanary';

const tierColor: Record<string, string> = { TIER_1: 'green', TIER_2: 'blue', TIER_3: 'purple' };
const statusColor: Record<string, string> = { active: 'green', warning: 'orange', inactive: 'default' };
const statusIcon: Record<string, typeof CheckCircleOutlined> = {
  active: CheckCircleOutlined, warning: WarningOutlined, inactive: MinusCircleOutlined,
};

interface GovernanceDetailPanelProps {
  agent: Agent | null;
  controls: ControlStatus[];
  open: boolean;
  onClose: () => void;
}

export default function GovernanceDetailPanel({ agent, controls, open, onClose }: GovernanceDetailPanelProps) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialTab = searchParams.get('tab') === 'integration-tests' ? 'integration-tests' : 'overview';
  const toggleControl = useToggleControl();
  const toggleCanary = useToggleCanary();

  if (!agent) return null;

  const disabledControls: string[] = Array.isArray(
    (agent.governance_config as Record<string, unknown> | undefined)?.disabled_controls,
  )
    ? ((agent.governance_config as Record<string, unknown>).disabled_controls as string[])
    : [];

  const agentControls = controls.filter(c => c.agent_id === agent.id);
  const activeCount = agentControls.filter(c => c.status === 'active').length;
  const warnCount = agentControls.filter(c => c.status === 'warning').length;

  const isActive = agent.status === 'running' || agent.status === 'active' || agent.status === 'escalated' || agent.status === 'degraded';
  const isPaused = agent.status === 'paused';
  const isStopped = agent.status === 'stopped' || agent.status === 'killed';
  const isEscalated = agent.status === 'escalated' || agent.status === 'degraded' || agent.status === 'failed';

  const costPct = agent.cost_budget ? (agent.cost_usd / agent.cost_budget) * 100 : 0;
  const hasCostWarning = costPct > 80;
  const hasPending = (agent.pending_approvals || 0) > 0;

  const dispatchAction = (action: string) => () => {
    window.dispatchEvent(new CustomEvent('agent-action', { detail: { agentId: agent.id, action } }));
  };

  const overviewTab = (
    <>
      {hasCostWarning && (
        <Alert
          type={costPct > 100 ? 'error' : 'warning'}
          message={`Cost ${costPct > 100 ? 'exceeded' : 'warning'}: $${agent.cost_usd.toFixed(2)} / $${agent.cost_budget.toFixed(2)} (${Math.round(costPct)}%)`}
          style={{ marginBottom: 12 }}
          showIcon
        />
      )}
      {hasPending && (
        <Alert
          type="error"
          message={
            <span>
              {agent.pending_approvals} approval(s) pending —{' '}
              <a onClick={() => navigate(`/approvals?agent_id=${encodeURIComponent(agent.id)}`)} style={{ textDecoration: 'underline' }}>Go to Approvals</a>
              {' | '}
              <a onClick={() => navigate(`/review?agent_id=${encodeURIComponent(agent.id)}`)} style={{ textDecoration: 'underline' }}>Review Queue</a>
            </span>
          }
          style={{ marginBottom: 12 }}
          showIcon
        />
      )}
      {warnCount > 0 && (
        <Alert
          type="warning"
          message={
            <span
              style={{ cursor: 'pointer', textDecoration: 'underline' }}
              onClick={() => document.getElementById('controls-table')?.scrollIntoView({ behavior: 'smooth' })}
            >
              {warnCount} governance control(s) in warning state — click to view
            </span>
          }
          style={{ marginBottom: 12 }}
          showIcon
        />
      )}

      <div style={{ display: 'flex', gap: 8, marginBottom: 16, flexWrap: 'wrap' }}>
        {isEscalated && (
          <Tooltip title="CIO reviewed — clear escalation, set back to running">
            <Button type="primary" icon={<SafetyOutlined />} onClick={dispatchAction('deescalate')}>
              De-escalate
            </Button>
          </Tooltip>
        )}
        {isPaused && (
          <Tooltip title="Resume agent">
            <Button icon={<PlayCircleOutlined />} style={{ color: '#16a34a', borderColor: '#16a34a' }} onClick={dispatchAction('resume')}>
              Resume
            </Button>
          </Tooltip>
        )}
        {isActive && (
          <Tooltip title="Pause — governance controls suspended">
            <Button icon={<PauseCircleOutlined />} style={{ color: '#ea580c', borderColor: '#ea580c' }} onClick={dispatchAction('pause')}>
              Pause
            </Button>
          </Tooltip>
        )}
        {!isStopped && (
          <Tooltip title="Stop — agent stops on next heartbeat">
            <Button danger icon={<StopOutlined />} onClick={dispatchAction('stop')}>
              Stop
            </Button>
          </Tooltip>
        )}
        {!isStopped && (
          <Tooltip title="Kill — sends SIGKILL immediately">
            <Button danger type="primary" icon={<CloseCircleOutlined />} style={{ background: '#7f1d1d', borderColor: '#7f1d1d' }} onClick={dispatchAction('kill')}>
              Kill
            </Button>
          </Tooltip>
        )}
        {isStopped && <Tag color="default" style={{ lineHeight: '30px' }}>{agent.status === 'killed' ? 'KILLED' : 'STOPPED'}</Tag>}
      </div>

      <Descriptions column={2} size="small" bordered style={{ marginBottom: 16 }}>
        <Descriptions.Item label="Agent Code">{agent.agent_code || '-'}</Descriptions.Item>
        <Descriptions.Item label="Business Unit">{agent.bu}</Descriptions.Item>
        <Descriptions.Item label="Framework">
          <Tag color="blue">{agent.framework}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Tier">
          <Tag color={tierColor[agent.autonomy_tier]}>{agent.autonomy_tier}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Status">
          <Tag color={agent.status === 'active' || agent.status === 'running' ? 'green' : agent.status === 'failed' ? 'red' : 'default'}>
            {agent.status?.toUpperCase()}
          </Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Risk">{agent.risk || '-'}</Descriptions.Item>
        <Descriptions.Item label="Max Iterations">{agent.max_iterations}</Descriptions.Item>
        <Descriptions.Item label="Approval Required">{agent.require_approval ? 'Yes' : 'No'}</Descriptions.Item>
        <Descriptions.Item label="6h Canary">
          <Tooltip
            title={
              agent.last_canary_at
                ? `Last canary run: ${new Date(agent.last_canary_at).toLocaleString()}`
                : 'Never canaried. Will be picked on the next scheduler tick.'
            }
          >
            <Switch
              size="small"
              checked={agent.canary_enabled !== false}
              loading={toggleCanary.isPending}
              onChange={(checked) =>
                toggleCanary.mutate({ agentId: agent.id, enabled: checked })
              }
            />
          </Tooltip>
        </Descriptions.Item>
        {agent.is_workflow && (
          <Descriptions.Item label="Sub-Agents" span={2}>
            {agent.sub_agents?.map(sa => (
              <Tag key={sa.name} color="purple" style={{ marginBottom: 2 }}>{sa.name}</Tag>
            ))}
          </Descriptions.Item>
        )}
      </Descriptions>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Statistic title="Cost" value={agent.cost_usd || 0} prefix="$" precision={2} styles={{ content: { fontSize: 16 } }} />
        </Col>
        <Col span={6}>
          <Statistic title="Budget" value={agent.cost_budget || 0} prefix="$" precision={2} styles={{ content: { fontSize: 16 } }} />
        </Col>
        <Col span={6}>
          <Statistic title="Iterations" value={agent.iterations || 0} styles={{ content: { fontSize: 16 } }} />
        </Col>
        <Col span={6}>
          <Statistic title="Tool Calls" value={agent.tool_calls || 0} styles={{ content: { fontSize: 16 } }} />
        </Col>
      </Row>

      <h4 id="controls-table" style={{ marginBottom: 8 }}>Governance Controls ({activeCount} active, {warnCount} warning)</h4>
      {agentControls.length === 0 ? (
        <Empty description="No control data reported yet" image={Empty.PRESENTED_IMAGE_SIMPLE} />
      ) : (
        <Table
          dataSource={[...agentControls].sort((a, b) => {
            const order: Record<string, number> = { warning: 0, active: 1, inactive: 2 };
            return (order[a.status] ?? 3) - (order[b.status] ?? 3);
          })}
          rowKey="id"
          size="small"
          pagination={{ pageSize: 10, size: 'small' }}
          columns={[
            {
              title: 'Control',
              dataIndex: 'control_name',
              width: 100,
              render: (v: string) => <span style={{ fontWeight: 500 }}>{v}</span>,
            },
            {
              title: 'Status',
              dataIndex: 'status',
              width: 100,
              render: (s: string) => {
                const Icon = statusIcon[s] || MinusCircleOutlined;
                return <Tag icon={<Icon />} color={statusColor[s] || 'default'}>{s}</Tag>;
              },
            },
            {
              title: 'Updated',
              dataIndex: 'updated_at',
              width: 150,
              render: (v: string) => v ? new Date(v).toLocaleString() : '-',
            },
            {
              title: 'Enabled',
              width: 90,
              render: (_: unknown, row: ControlStatus) => {
                const controlName = row.control_name;
                const isDisabled = disabledControls.includes(controlName);
                return (
                  <Switch
                    size="small"
                    checked={!isDisabled}
                    loading={toggleControl.isPending}
                    onChange={(checked) =>
                      toggleControl.mutate({
                        agentId: agent.id,
                        controlName,
                        enabled: checked,
                      })
                    }
                  />
                );
              },
            },
          ]}
        />
      )}
    </>
  );

  return (
    <Drawer
      title={agent.name}
      open={open}
      onClose={onClose}
      width={560}
      extra={
        <Space>
          <Button
            type="primary"
            icon={<MonitorOutlined />}
            size="small"
            onClick={() => navigate(`/agents/${agent.id}/monitor`)}
          >
            Monitor
          </Button>
        </Space>
      }
    >
      <Tabs
        defaultActiveKey={initialTab}
        destroyOnHidden
        items={[
          { key: 'overview', label: 'Overview', children: overviewTab },
          {
            key: 'integration-tests',
            label: 'Integration Tests',
            children: <IntegrationTestsPanel agentId={agent.id} />,
          },
        ]}
      />
    </Drawer>
  );
}
