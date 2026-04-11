import { Typography, Card, Row, Col, Statistic, Tag, Progress, Alert, Spin, Descriptions } from 'antd';
import {
  SafetyCertificateOutlined,
  RobotOutlined,
  ClockCircleOutlined,
  CheckCircleOutlined,
} from '@ant-design/icons';
import { useLicense } from '../api/hooks/useCost';

const tierColors: Record<string, string> = {
  FREE: 'default',
  PRO: 'blue',
  ENTERPRISE: 'purple',
};

export default function License() {
  const { data: license, isLoading } = useLicense();

  if (isLoading) {
    return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;
  }

  const tier = license?.tier || 'FREE';
  const lastChecked = license?.last_checked
    ? new Date(license.last_checked * 1000).toLocaleString()
    : 'Never';
  const maxAgents = license?.max_agents || 5;
  const agentPct = maxAgents >= 999999 ? 0 : Math.min(((license?.agents_used || 0) / maxAgents) * 100, 100);

  return (
    <>
      <Typography.Title level={3}>License Management</Typography.Title>

      {license?.valid === false && (
        <Alert type="error" message="License Invalid" description="License validation failed. Contact admin@acpgovernance.com." showIcon style={{ marginBottom: 16 }} />
      )}

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card>
            <Statistic title="Tier" value={tier} prefix={<SafetyCertificateOutlined />}
              valueStyle={{ color: tier === 'ENTERPRISE' ? '#722ed1' : tier === 'PRO' ? '#1677ff' : undefined }} />
            <Tag color={tierColors[tier]} style={{ marginTop: 8 }}>{tier}</Tag>
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Agents Used" value={license?.agents_used || 0}
              suffix={`/ ${maxAgents >= 999999 ? '\u221e' : maxAgents}`} prefix={<RobotOutlined />} />
            <Progress percent={Math.round(agentPct)} size="small"
              status={agentPct >= 100 ? 'exception' : agentPct >= 80 ? 'active' : 'normal'} style={{ marginTop: 8 }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Days Remaining" value={license?.days_remaining || 0} prefix={<ClockCircleOutlined />}
              valueStyle={license?.days_remaining != null && license.days_remaining < 30 ? { color: '#cf1322' } : undefined} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Controls Enabled" value={license?.controls_enabled || 0} suffix="/ 24" prefix={<CheckCircleOutlined />} />
          </Card>
        </Col>
      </Row>

      <Card title="License Details" style={{ marginBottom: 16 }}>
        <Descriptions column={2} bordered size="small">
          <Descriptions.Item label="Customer">{license?.customer || 'Dev Mode'}</Descriptions.Item>
          <Descriptions.Item label="License ID">
            <Typography.Text code>{license?.license_id || 'N/A'}</Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Agents Remaining">{license?.agents_remaining || 0}</Descriptions.Item>
          <Descriptions.Item label="Last Checked">{lastChecked}</Descriptions.Item>
          <Descriptions.Item label="Org Fingerprint" span={2}>
            <Typography.Text code style={{ fontSize: 12 }}>{license?.org_fingerprint || 'N/A'}</Typography.Text>
          </Descriptions.Item>
        </Descriptions>
      </Card>

      <Row gutter={16}>
        <Col span={12}>
          <Card title="Features" size="small">
            {(license?.features || []).length > 0
              ? license!.features.map((f) => <Tag key={f} color="blue" style={{ marginBottom: 4 }}>{f}</Tag>)
              : <Typography.Text type="secondary">No features listed</Typography.Text>}
          </Card>
        </Col>
        <Col span={12}>
          <Card title="Allowed Business Units" size="small">
            {(license?.allowed_bus || []).length > 0
              ? license!.allowed_bus.map((b) => <Tag key={b} color="green" style={{ marginBottom: 4 }}>{b}</Tag>)
              : <Tag color="green">All BUs</Tag>}
          </Card>
        </Col>
      </Row>
    </>
  );
}
