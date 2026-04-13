import { Typography, Card, Row, Col, Statistic, Table, Tag, Spin } from 'antd';
import { SafetyOutlined, StopOutlined, WarningOutlined, EyeOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';

interface DLPStats {
  total_scanned: number;
  total_blocked: number;
  total_redacted: number;
  by_type: Record<string, number>;
  recent_violations: Array<{
    id: string;
    agent_name: string;
    bu: string;
    pii_type: string;
    action: string;
    redacted_preview: string;
    created_at: string;
  }>;
}

function useDLPStats() {
  return useQuery<DLPStats>({
    queryKey: ['dlp-stats'],
    queryFn: () => api.get('/api/dlp/stats').then(r => r.data).catch(() => null),
    refetchInterval: 30000,
    retry: false,
  });
}

const PII_COLORS: Record<string, string> = {
  AADHAAR: '#f97316', PAN: '#ea580c', CREDIT_CARD: '#dc2626', SSN: '#7c3aed',
  UK_NI: '#2563eb', IBAN: '#0891b2', EMAIL: '#6366f1', PHONE: '#16a34a',
  API_KEY: '#dc2626', JWT: '#dc2626', PASSPORT: '#d97706',
};

export default function DLPDashboard() {
  const { data, isLoading } = useDLPStats();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const stats = {
    total_scanned: data?.total_scanned || 0,
    total_blocked: data?.total_blocked || 0,
    total_redacted: data?.total_redacted || 0,
    by_type: data?.by_type || {},
    recent_violations: data?.recent_violations || [],
  };
  const blockRate = stats.total_scanned > 0 ? ((stats.total_blocked / stats.total_scanned) * 100).toFixed(1) : '0';

  const columns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', render: (v: string) => <strong>{v}</strong> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (v: string) => <Tag>{v}</Tag> },
    { title: 'PII Type', dataIndex: 'pii_type', key: 'type',
      render: (v: string) => <Tag color={PII_COLORS[v] || 'default'}>{v}</Tag> },
    { title: 'Action', dataIndex: 'action', key: 'action',
      render: (v: string) => <Tag color={v === 'blocked' ? 'red' : v === 'redacted' ? 'orange' : 'blue'}>{v.toUpperCase()}</Tag> },
    { title: 'Preview', dataIndex: 'redacted_preview', key: 'preview', ellipsis: true,
      render: (v: string) => <code style={{ fontSize: 11 }}>{v}</code> },
    { title: 'Time', dataIndex: 'created_at', key: 'time',
      render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  return (
    <>
      <Typography.Title level={3}>Data Loss Prevention (DLP)</Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Scanned" value={stats.total_scanned} prefix={<EyeOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="PII Blocked" value={stats.total_blocked} prefix={<StopOutlined />} valueStyle={{ color: '#dc2626' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="PII Redacted" value={stats.total_redacted} prefix={<WarningOutlined />} valueStyle={{ color: '#ea580c' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Block Rate" value={blockRate} suffix="%" prefix={<SafetyOutlined />}
          valueStyle={{ color: Number(blockRate) > 0 ? '#dc2626' : '#16a34a' }} /></Card></Col>
      </Row>

      {Object.keys(stats.by_type).length > 0 && (
        <Card title="Detections by PII Type" size="small" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            {Object.entries(stats.by_type).sort(([,a], [,b]) => b - a).map(([type, count]) => (
              <Tag key={type} color={PII_COLORS[type] || 'default'} style={{ fontSize: 13, padding: '4px 12px' }}>
                {type}: {count}
              </Tag>
            ))}
          </div>
        </Card>
      )}

      <Card title="Recent Violations">
        <Table dataSource={stats.recent_violations} columns={columns} rowKey="id" size="small"
          pagination={{ pageSize: 20 }} locale={{ emptyText: 'No PII violations detected — all clear' }} />
      </Card>
    </>
  );
}
