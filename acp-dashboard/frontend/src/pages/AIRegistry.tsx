import { useState } from 'react';
import { Typography, Card, Table, Tag, Drawer, Descriptions, Space, Button, Select, Spin, Alert } from 'antd';
import { FileProtectOutlined, SafetyCertificateOutlined, RobotOutlined, RadarChartOutlined } from '@ant-design/icons';
import { useAgents } from '../api/hooks/useAgents';
import { useAiUsage, type AiUsageRow } from '../api/hooks/useAiUsage';
import { StatusBadge, RiskBadge, TierBadge } from '../components/StatusBadge';
import type { Agent } from '../api/types';

const RISK_TIERS = [
  { value: 'UNACCEPTABLE', label: 'Unacceptable (Banned)', color: '#dc2626' },
  { value: 'HIGH', label: 'High Risk (EU AI Act)', color: '#ea580c' },
  { value: 'LIMITED', label: 'Limited Risk', color: '#ca8a04' },
  { value: 'MINIMAL', label: 'Minimal Risk', color: '#16a34a' },
];

const USAGE_STATUS: Record<string, { color: string; label: string; hint: string }> = {
  unregistered: { color: 'red', label: 'Not in register', hint: 'No registered AI system on this host' },
  unapproved: { color: 'orange', label: 'Outside approval', hint: 'A registered system calling an endpoint it is not approved for' },
  registered: { color: 'green', label: 'Registered', hint: 'The host\'s registered AI system, on an approved endpoint' },
  approved: { color: 'blue', label: 'Approved for all', hint: 'An endpoint the bank approved for everyone (enterprise tenant)' },
};

function mb(bytes: number): string {
  return bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.round(bytes / 1e3)} KB`;
}

/** AI services AEGIS's network sensor saw in use — the gaps in the register first. */
function DiscoveredAiUsage() {
  const { data, isLoading, isError } = useAiUsage();
  const rows = data?.rows || [];
  const stats = data?.stats;
  const columns = [
    { title: 'Host', dataIndex: 'host', key: 'host', render: (v: string) => <span style={{ fontFamily: 'monospace' }}>{v}</span> },
    { title: 'AI service', dataIndex: 'service', key: 'service',
      render: (v: string, r: AiUsageRow) => <Space size={4}>{v}<Tag>{r.kind === 'web' ? 'chat' : 'API'}</Tag></Space> },
    { title: 'Endpoint', dataIndex: 'endpoint', key: 'endpoint', render: (v: string) => <span style={{ fontFamily: 'monospace' }}>{v}</span> },
    { title: 'Register', dataIndex: 'status', key: 'status',
      filters: Object.entries(USAGE_STATUS).map(([value, s]) => ({ text: s.label, value })),
      onFilter: (value: boolean | React.Key, r: AiUsageRow) => r.status === value,
      render: (v: string) => {
        const s = USAGE_STATUS[v] || { color: 'default', label: v, hint: '' };
        return <Tag color={s.color} title={s.hint}>{s.label}</Tag>;
      } },
    { title: 'System', dataIndex: 'system', key: 'system', render: (v: string) => v || '—' },
    { title: 'Connections', dataIndex: 'connections', key: 'connections' },
    { title: 'Uploaded', dataIndex: 'bytes_out', key: 'bytes_out', render: (v: number) => mb(v) },
    { title: 'Last seen', dataIndex: 'last_seen', key: 'last_seen',
      render: (t: string | null) => (t ? new Date(t + (t.endsWith('Z') ? '' : 'Z')).toLocaleString() : '—') },
  ];
  return (
    <Card style={{ marginTop: 16 }}
      title={<Space><RadarChartOutlined /> AI services seen in use (network sensor)</Space>}
      extra={stats && stats.total > 0 ? (
        <Space>
          <Tag color="red">{stats.hosts_outside_register} host(s) outside the register</Tag>
          <Tag>{stats.hosts} host(s) using AI</Tag>
        </Space>
      ) : null}>
      <Typography.Paragraph type="secondary" style={{ marginTop: 0 }}>
        RBI FREE-AI Rec 23 — what actually runs, beside what was onboarded. AEGIS reads the TLS server name of every
        outbound connection and checks each AI service against the bank&apos;s register.
      </Typography.Paragraph>
      {isError ? (
        <Alert type="warning" showIcon message="Discovered AI usage could not be loaded" />
      ) : !isLoading && rows.length === 0 ? (
        <Alert type="info" showIcon
          message="No network sensor connected yet"
          description="Connect AEGIS to the egress sensor (Zeek / Suricata or the proxy's logs) and set AEGIS_AI_REGISTER; unregistered AI use will appear here." />
      ) : (
        <Table<AiUsageRow> dataSource={rows} columns={columns} rowKey="id" size="small" loading={isLoading}
          pagination={{ pageSize: 10, showTotal: (t) => `${t} host / service pairs` }} />
      )}
    </Card>
  );
}

export default function AIRegistry() {
  const [selected, setSelected] = useState<Agent | null>(null);
  const { data, isLoading } = useAgents();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const agents = data?.agents || [];

  const columns = [
    { title: 'Code', dataIndex: 'agent_code', key: 'code',
      render: (v: string) => v ? <Tag color="purple" style={{ fontFamily: 'monospace' }}>{v}</Tag> : '—' },
    { title: 'AI System Name', dataIndex: 'name', key: 'name',
      render: (v: string, r: Agent) => <Button type="link" style={{ padding: 0, fontWeight: 600 }} onClick={() => setSelected(r)}>{v}</Button> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (v: string) => <Tag>{v}</Tag> },
    { title: 'Framework', dataIndex: 'framework', key: 'fw' },
    { title: 'EU AI Act Risk', dataIndex: 'risk', key: 'risk',
      render: (v: string) => {
        const tier = RISK_TIERS.find(t => t.value === v) || RISK_TIERS[2];
        return <Tag color={tier.color}>{tier.label.split('(')[0].trim()}</Tag>;
      }},
    { title: 'Autonomy Tier', dataIndex: 'autonomy_tier', key: 'tier', render: (v: string) => <TierBadge tier={v} /> },
    { title: 'Controls', key: 'controls', render: () => <Tag color="green">24 Active</Tag> },
    { title: 'Status', dataIndex: 'status', key: 'status', render: (v: string) => <StatusBadge status={v} /> },
    { title: 'Registered', dataIndex: 'created_at', key: 'time',
      render: (t: string) => t ? new Date(t).toLocaleDateString() : '-' },
  ];

  return (
    <>
      <Typography.Title level={3}>
        <FileProtectOutlined style={{ marginRight: 8 }} />
        AI System Registry
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        EU AI Act Article 13 — Technical documentation of all AI systems. RBI Rec 16 — AI Register.
      </Typography.Paragraph>

      <Card>
        <Table<Agent> dataSource={agents} columns={columns} rowKey="id" size="small"
          pagination={{ pageSize: 20, showTotal: (t) => `${t} registered AI systems` }} />
      </Card>

      <DiscoveredAiUsage />

      <Drawer title={<Space><RobotOutlined /> Model Card: {selected?.name}</Space>}
        open={!!selected} onClose={() => setSelected(null)} width={560}>
        {selected && (
          <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Card title="System Identification" size="small">
              <Descriptions column={1} bordered size="small">
                <Descriptions.Item label="System Name">{selected.name}</Descriptions.Item>
                <Descriptions.Item label="Agent Code"><Tag color="purple">{selected.agent_code || 'N/A'}</Tag></Descriptions.Item>
                <Descriptions.Item label="Business Unit">{selected.bu}</Descriptions.Item>
                <Descriptions.Item label="Framework"><Tag color="blue">{selected.framework}</Tag></Descriptions.Item>
                <Descriptions.Item label="Autonomy Tier"><TierBadge tier={selected.autonomy_tier} /></Descriptions.Item>
                <Descriptions.Item label="EU AI Act Risk"><RiskBadge risk={selected.risk} /></Descriptions.Item>
                <Descriptions.Item label="Status"><StatusBadge status={selected.status} /></Descriptions.Item>
                <Descriptions.Item label="Registered">{new Date(selected.created_at).toLocaleString()}</Descriptions.Item>
              </Descriptions>
            </Card>

            <Card title="Governance Configuration" size="small">
              <Descriptions column={2} bordered size="small">
                <Descriptions.Item label="Max Iterations">{selected.max_iterations}</Descriptions.Item>
                <Descriptions.Item label="Cost Budget">${selected.cost_budget.toFixed(2)}</Descriptions.Item>
                <Descriptions.Item label="Token Budget">{selected.token_budget.toLocaleString()}</Descriptions.Item>
                <Descriptions.Item label="Approval Required">{selected.require_approval ? 'Yes' : 'No'}</Descriptions.Item>
                <Descriptions.Item label="Override Rate">{(selected.override_rate * 100).toFixed(1)}%</Descriptions.Item>
                <Descriptions.Item label="Accuracy">{(selected.accuracy * 100).toFixed(1)}%</Descriptions.Item>
              </Descriptions>
            </Card>

            <Card title="Compliance Mapping" size="small">
              <Space wrap>
                <Tag icon={<SafetyCertificateOutlined />} color="orange">RBI FREE-AI</Tag>
                <Tag icon={<SafetyCertificateOutlined />} color="blue">EU AI Act</Tag>
                <Tag icon={<SafetyCertificateOutlined />} color="green">GDPR</Tag>
                <Tag icon={<SafetyCertificateOutlined />} color="red">OWASP LLM</Tag>
                <Tag icon={<SafetyCertificateOutlined />} color="cyan">NIST AI RMF</Tag>
                <Tag icon={<SafetyCertificateOutlined />} color="purple">UK Framework</Tag>
              </Space>
              <div style={{ marginTop: 12, fontSize: 12, color: '#5f6580' }}>
                All 6 regulatory frameworks mapped to 24 ACP governance controls
              </div>
            </Card>

            <Card title="Intended Use & Limitations" size="small">
              <Typography.Paragraph>
                <strong>Purpose:</strong> {selected.name} is a {selected.framework}-based AI agent operating in the {selected.bu} business unit
                with {selected.autonomy_tier} autonomy level.
              </Typography.Paragraph>
              <Typography.Paragraph>
                <strong>Limitations:</strong> Subject to {selected.max_iterations} iteration limit, ${selected.cost_budget} cost budget,
                and {selected.token_budget.toLocaleString()} token budget per session.
              </Typography.Paragraph>
            </Card>
          </Space>
        )}
      </Drawer>
    </>
  );
}
