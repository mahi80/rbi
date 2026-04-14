import { Drawer, Descriptions, Tag, Table, Statistic, Row, Col, Button, Empty } from 'antd';
import {
  MonitorOutlined, CheckCircleOutlined, WarningOutlined, MinusCircleOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import type { Agent, ControlStatus } from '../../api/types';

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

  if (!agent) return null;

  const agentControls = controls.filter(c => c.agent_id === agent.id);
  const activeCount = agentControls.filter(c => c.status === 'active').length;
  const warnCount = agentControls.filter(c => c.status === 'warning').length;

  return (
    <Drawer
      title={agent.name}
      open={open}
      onClose={onClose}
      width={520}
      extra={
        <Button
          type="primary"
          icon={<MonitorOutlined />}
          size="small"
          onClick={() => navigate(`/agents/${agent.id}/monitor`)}
        >
          Runtime Monitor
        </Button>
      }
    >
      {/* Identity */}
      <Descriptions column={2} size="small" bordered style={{ marginBottom: 20 }}>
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
        {agent.is_workflow && (
          <Descriptions.Item label="Sub-Agents" span={2}>
            {agent.sub_agents?.map(sa => (
              <Tag key={sa.name} color="purple" style={{ marginBottom: 2 }}>{sa.name}</Tag>
            ))}
          </Descriptions.Item>
        )}
      </Descriptions>

      {/* Metrics */}
      <Row gutter={16} style={{ marginBottom: 20 }}>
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

      {/* Controls Table */}
      <h4 style={{ marginBottom: 8 }}>Governance Controls ({activeCount} active, {warnCount} warning)</h4>
      {agentControls.length === 0 ? (
        <Empty description="No control data reported yet" image={Empty.PRESENTED_IMAGE_SIMPLE} />
      ) : (
        <Table
          dataSource={agentControls}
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
          ]}
        />
      )}
    </Drawer>
  );
}
