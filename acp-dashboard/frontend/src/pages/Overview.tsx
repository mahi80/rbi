import { Card, Col, Row, Statistic, Table, Tag, Typography } from 'antd';
import {
  TeamOutlined, DollarOutlined, ThunderboltOutlined,
  CheckCircleOutlined, WarningOutlined,
} from '@ant-design/icons';
import { useAgents } from '../api/hooks/useAgents';
import { StatusBadge, RiskBadge, TierBadge } from '../components/StatusBadge';
import type { Agent } from '../api/types';

const { Title } = Typography;

const agentColumns = [
  { title: 'Agent', dataIndex: 'name', key: 'name', render: (v: string) => <strong>{v}</strong> },
  { title: 'BU', dataIndex: 'bu', key: 'bu', render: (v: string) => <Tag>{v}</Tag> },
  { title: 'Framework', dataIndex: 'framework', key: 'framework' },
  { title: 'Tier', dataIndex: 'autonomy_tier', key: 'tier', render: (v: string) => <TierBadge tier={v} /> },
  { title: 'Risk', dataIndex: 'risk', key: 'risk', render: (v: string) => <RiskBadge risk={v} /> },
  { title: 'Cost', dataIndex: 'cost_usd', key: 'cost', render: (v: number) => `$${v.toFixed(2)}` },
  { title: 'Tool Calls', dataIndex: 'tool_calls', key: 'calls' },
  { title: 'Status', dataIndex: 'status', key: 'status', render: (v: string) => <StatusBadge status={v} /> },
];

export default function Overview() {
  const { data, isLoading } = useAgents();
  const g = data?.global;

  return (
    <>
      <Title level={3}>Dashboard Overview</Title>
      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        <Col xs={12} sm={8} md={4}>
          <Card><Statistic title="Total Agents" value={g?.total_agents || 0} prefix={<TeamOutlined />} /></Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card><Statistic title="Active" value={g?.active || 0} valueStyle={{ color: '#52c41a' }} prefix={<CheckCircleOutlined />} /></Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card><Statistic title="Degraded" value={g?.degraded || 0} valueStyle={{ color: '#faad14' }} prefix={<WarningOutlined />} /></Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card><Statistic title="Global Cost" value={g?.global_cost || 0} precision={2} prefix={<DollarOutlined />} /></Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card><Statistic title="Tool Calls" value={g?.global_tool_calls || 0} prefix={<ThunderboltOutlined />} /></Card>
        </Col>
        <Col xs={12} sm={8} md={4}>
          <Card><Statistic title="Pending Approvals" value={g?.total_pending || 0} valueStyle={{ color: g?.total_pending ? '#ff4d4f' : undefined }} /></Card>
        </Col>
      </Row>
      <Card title="Active Agents" style={{ marginBottom: 16 }}>
        <Table<Agent>
          columns={agentColumns}
          dataSource={data?.agents || []}
          rowKey="id"
          loading={isLoading}
          pagination={{ pageSize: 10 }}
          size="middle"
        />
      </Card>
    </>
  );
}
