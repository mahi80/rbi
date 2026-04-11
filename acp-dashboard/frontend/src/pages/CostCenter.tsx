import { Typography, Card, Table, Tag, Progress, Row, Col, Statistic, Spin, Alert } from 'antd';
import {
  DollarOutlined,
  SafetyCertificateOutlined,
  RobotOutlined,
  ClockCircleOutlined,
} from '@ant-design/icons';
import { useCostSummary, useLicense } from '../api/hooks/useCost';
import type { CostByAgent, CostByBU } from '../api/hooks/useCost';

const tierColors: Record<string, string> = {
  FREE: 'default',
  PRO: 'blue',
  ENTERPRISE: 'purple',
};

export default function CostCenter() {
  const { data: cost, isLoading: costLoading } = useCostSummary();
  const { data: license, isLoading: licLoading } = useLicense();

  if (costLoading || licLoading) {
    return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;
  }

  const agentColumns = [
    { title: 'Agent', dataIndex: 'name', key: 'name', sorter: (a: CostByAgent, b: CostByAgent) => a.name.localeCompare(b.name) },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (bu: string) => <Tag>{bu || 'default'}</Tag> },
    { title: 'Cost (USD)', dataIndex: 'cost_usd', key: 'cost', sorter: (a: CostByAgent, b: CostByAgent) => a.cost_usd - b.cost_usd, render: (v: number) => `$${v.toFixed(4)}` },
    { title: 'Budget', dataIndex: 'cost_budget', key: 'budget', render: (v: number) => `$${v.toFixed(2)}` },
    {
      title: 'Usage',
      key: 'usage',
      render: (_: unknown, r: CostByAgent) => {
        const pct = r.cost_budget > 0 ? Math.min((r.cost_usd / r.cost_budget) * 100, 100) : 0;
        return <Progress percent={Math.round(pct)} size="small" status={pct >= 100 ? 'exception' : pct >= 80 ? 'active' : 'normal'} />;
      },
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      render: (s: string) => <Tag color={s === 'active' ? 'green' : s === 'discovered' ? 'blue' : 'default'}>{s}</Tag>,
    },
  ];

  const buColumns = [
    { title: 'Business Unit', dataIndex: 'bu', key: 'bu' },
    { title: 'Cost (USD)', dataIndex: 'cost_usd', key: 'cost', render: (v: number) => `$${v.toFixed(4)}` },
    { title: 'Agents', dataIndex: 'agent_count', key: 'agents' },
  ];

  const lastChecked = license?.last_checked
    ? new Date(license.last_checked * 1000).toLocaleString()
    : 'Never';

  return (
    <>
      <Typography.Title level={3}>Cost Center</Typography.Title>

      {/* License Status */}
      <Card title="License Status" style={{ marginBottom: 16 }}>
        <Row gutter={16}>
          <Col span={4}>
            <Statistic
              title="Tier"
              value={license?.tier || 'FREE'}
              prefix={<SafetyCertificateOutlined />}
              valueStyle={{ color: license?.tier === 'ENTERPRISE' ? '#722ed1' : license?.tier === 'PRO' ? '#1677ff' : undefined }}
            />
            <Tag color={tierColors[license?.tier || 'FREE']} style={{ marginTop: 4 }}>{license?.tier || 'FREE'}</Tag>
          </Col>
          <Col span={4}>
            <Statistic title="Customer" value={license?.customer || 'Dev Mode'} />
          </Col>
          <Col span={4}>
            <Statistic
              title="Agents"
              value={license?.agents_used || 0}
              suffix={`/ ${(license?.max_agents || 5) >= 999999 ? '\u221e' : license?.max_agents || 5}`}
              prefix={<RobotOutlined />}
            />
          </Col>
          <Col span={4}>
            <Statistic title="Remaining" value={license?.agents_remaining || 0} />
          </Col>
          <Col span={4}>
            <Statistic
              title="Days Left"
              value={license?.days_remaining || 0}
              prefix={<ClockCircleOutlined />}
              valueStyle={license?.days_remaining && license.days_remaining < 30 ? { color: '#cf1322' } : undefined}
            />
          </Col>
          <Col span={4}>
            <Statistic title="Last Checked" value={lastChecked} valueStyle={{ fontSize: 14 }} />
          </Col>
        </Row>
        {license?.valid === false && (
          <Alert type="error" message="License validation failed" description={`Contact admin@acpgovernance.com`} style={{ marginTop: 12 }} showIcon />
        )}
      </Card>

      {/* Cost Summary */}
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}>
          <Card>
            <Statistic title="Total Spend" value={cost?.total_cost_usd || 0} prefix={<DollarOutlined />} precision={4} />
          </Card>
        </Col>
        <Col span={8}>
          <Card>
            <Statistic title="Active Agents" value={cost?.agent_count || 0} prefix={<RobotOutlined />} />
          </Card>
        </Col>
        <Col span={8}>
          <Card>
            <Statistic title="Business Units" value={cost?.cost_by_bu?.length || 0} />
          </Card>
        </Col>
      </Row>

      {/* Cost by Agent */}
      <Card title="Cost by Agent" style={{ marginBottom: 16 }}>
        <Table
          dataSource={cost?.cost_by_agent || []}
          columns={agentColumns}
          rowKey="name"
          size="small"
          pagination={{ pageSize: 20 }}
        />
      </Card>

      {/* Cost by BU */}
      <Card title="Cost by Business Unit">
        <Table
          dataSource={cost?.cost_by_bu || []}
          columns={buColumns}
          rowKey="bu"
          size="small"
          pagination={false}
        />
      </Card>
    </>
  );
}
