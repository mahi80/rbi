import { useState } from 'react';
import { Typography, Card, Row, Col, Statistic, Tag, Progress, Alert, Spin, Descriptions, Input, Button, Space, message } from 'antd';
import {
  SafetyCertificateOutlined,
  RobotOutlined,
  ClockCircleOutlined,
  CheckCircleOutlined,
  LockOutlined,
  KeyOutlined,
} from '@ant-design/icons';
import { useLicense, useActivateLicense } from '../api/hooks/useCost';

const tierColors: Record<string, string> = {
  FREE: 'default',
  PRO: 'blue',
  ENTERPRISE: 'purple',
};

function daysColor(days: number): string {
  if (days > 90) return '#16a34a';
  if (days > 30) return '#ea580c';
  return '#dc2626';
}

function usageStatus(pct: number): 'normal' | 'active' | 'exception' {
  if (pct >= 90) return 'exception';
  if (pct >= 70) return 'active';
  return 'normal';
}

export default function License() {
  const { data: license, isLoading } = useLicense();
  const activateLicense = useActivateLicense();
  const [licenseKey, setLicenseKey] = useState('');

  if (isLoading) {
    return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;
  }

  const tier = license?.tier || 'FREE';
  const valid = license?.valid !== false;
  const lastChecked = license?.last_checked
    ? new Date(license.last_checked * 1000).toLocaleString()
    : 'Never';
  const maxAgents = license?.max_agents || 5;
  const agentPct = maxAgents >= 999999 ? 0 : Math.min(((license?.agents_used || 0) / maxAgents) * 100, 100);
  const daysRemaining = license?.days_remaining || 0;

  const handleActivate = () => {
    if (!licenseKey.trim()) return;
    activateLicense.mutate(licenseKey.trim(), {
      onSuccess: () => {
        message.success('License activated successfully');
        setLicenseKey('');
      },
      onError: (err: any) => {
        message.error(err?.response?.data?.error || 'License activation failed');
      },
    });
  };

  return (
    <>
      <Typography.Title level={3}>License Management</Typography.Title>

      {!valid && (
        <Alert type="error" message="License Invalid"
          description="License validation failed. Contact admin@acpgovernance.com."
          showIcon style={{ marginBottom: 16 }} />
      )}

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card style={{ borderLeft: `4px solid ${valid ? '#16a34a' : '#dc2626'}` }}>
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
              status={usageStatus(agentPct)} style={{ marginTop: 8 }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Days Remaining" value={daysRemaining} prefix={<ClockCircleOutlined />}
              valueStyle={{ color: daysColor(daysRemaining) }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Controls Enabled" value={license?.controls_enabled || 0}
              suffix="/ 24" prefix={<CheckCircleOutlined />} />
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

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}>
          <Card title="Features" size="small">
            {(license?.features || []).length > 0
              ? license!.features.map((f) => <Tag key={f} color="blue" style={{ marginBottom: 4 }}>{f}</Tag>)
              : <Typography.Text type="secondary">No features listed</Typography.Text>}
          </Card>
        </Col>
        <Col span={8}>
          <Card title="Allowed Business Units" size="small">
            {(license?.allowed_bus || []).length > 0
              ? license!.allowed_bus.map((b) => <Tag key={b} color="green" style={{ marginBottom: 4 }}>{b}</Tag>)
              : <Tag color="green">All BUs</Tag>}
          </Card>
        </Col>
        <Col span={8}>
          <Card title="License Security" size="small">
            <Space direction="vertical" size={4}>
              <Tag color="purple" icon={<LockOutlined />}>RSA-4096 Signing</Tag>
              <Tag color="blue" icon={<LockOutlined />}>AES-256-GCM Encryption</Tag>
              <Tag color="cyan" icon={<LockOutlined />}>HMAC-SHA512 Integrity</Tag>
            </Space>
          </Card>
        </Col>
      </Row>

      {/* License Activation */}
      <Card title={<Space><KeyOutlined /> Activate License</Space>}>
        <Space.Compact style={{ width: '100%' }}>
          <Input
            placeholder="Paste your license key here..."
            value={licenseKey}
            onChange={e => setLicenseKey(e.target.value)}
            onPressEnter={handleActivate}
            style={{ fontFamily: 'monospace' }}
          />
          <Button type="primary" onClick={handleActivate}
            loading={activateLicense.isPending}
            disabled={!licenseKey.trim()}>
            Activate
          </Button>
        </Space.Compact>
        <Typography.Text type="secondary" style={{ display: 'block', marginTop: 8, fontSize: 12 }}>
          Contact admin@acpgovernance.com for enterprise license keys.
        </Typography.Text>
      </Card>
    </>
  );
}
