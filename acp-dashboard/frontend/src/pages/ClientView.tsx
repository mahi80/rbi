import { Typography, Card, Table, Tag, Row, Col, Statistic, Spin, Alert } from 'antd';
import {
  RobotOutlined,
  DollarOutlined,
  AuditOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import { useAgents } from '../api/hooks/useAgents';
import { useAuditJSON } from '../api/hooks/useAudit';
import type { Agent, AuditEntry } from '../types';

export default function ClientView() {
  const { data: agentData, isLoading: agentsLoading } = useAgents();
  const { data: auditData, isLoading: auditLoading } = useAuditJSON('all', 1, 10);

  if (agentsLoading || auditLoading) {
    return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;
  }

  const agents = agentData?.agents || [];
  const global = agentData?.global;

  const agentColumns = [
    { title: 'Agent', dataIndex: 'name', key: 'name', render: (n: string) => <strong>{n}</strong> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (bu: string) => <Tag>{bu}</Tag> },
    { title: 'Tier', dataIndex: 'autonomy_tier', key: 'tier', render: (t: string) => <Tag color={t === 'TIER_1' ? 'green' : t === 'TIER_2' ? 'blue' : 'purple'}>{t}</Tag> },
    { title: 'Status', dataIndex: 'status', key: 'status', render: (s: string) => <Tag color={s === 'active' ? 'green' : s === 'idle' ? 'default' : 'orange'}>{s}</Tag> },
    { title: 'Cost', dataIndex: 'cost_usd', key: 'cost', render: (v: number) => `$${(v || 0).toFixed(4)}` },
  ];

  const auditColumns = [
    { title: 'Agent', dataIndex: 'agent', key: 'agent' },
    { title: 'Tool', dataIndex: 'tool', key: 'tool' },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (bu: string) => <Tag>{bu}</Tag> },
    { title: 'Decision', dataIndex: 'allowed', key: 'allowed', render: (a: boolean) => <Tag color={a ? 'green' : 'red'}>{a ? 'ALLOWED' : 'BLOCKED'}</Tag> },
    { title: 'Time', dataIndex: 'time', key: 'time', render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  return (
    <>
      <Typography.Title level={3}>
        Client View
        <Tag color="geekblue" style={{ marginLeft: 12, verticalAlign: 'middle' }}>Read-Only</Tag>
      </Typography.Title>

      <Alert message="This is a read-only view of your ACP governance dashboard." type="info" showIcon style={{ marginBottom: 16 }} />

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Agents" value={global?.total_agents || 0} prefix={<RobotOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Active Agents" value={global?.active || 0} prefix={<ThunderboltOutlined />} valueStyle={{ color: '#3f8600' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Total Cost" value={global?.global_cost || 0} prefix={<DollarOutlined />} precision={4} /></Card></Col>
        <Col span={6}><Card><Statistic title="Pending Approvals" value={global?.total_pending || 0} prefix={<AuditOutlined />} valueStyle={global?.total_pending ? { color: '#cf1322' } : undefined} /></Card></Col>
      </Row>

      <Card title="Active Agents" style={{ marginBottom: 16 }}>
        <Table<Agent> dataSource={agents} columns={agentColumns} rowKey="id" size="small" pagination={{ pageSize: 10 }} />
      </Card>

      <Card title="Recent Audit Log">
        <Table<AuditEntry> dataSource={auditData?.logs || []} columns={auditColumns} rowKey="id" size="small" pagination={false} />
      </Card>
    </>
  );
}
