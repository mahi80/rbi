import { useState } from 'react';
import { Typography, Card, Table, Tag, Space, Select, Input, Button, Row, Col, Statistic, Spin } from 'antd';
import { HistoryOutlined, DownloadOutlined, SearchOutlined, WarningOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';
import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';
dayjs.extend(relativeTime);

const { Title, Text } = Typography;

interface ActivityEntry {
  id: number;
  timestamp: string;
  action: string;
  resource_type: string;
  resource_id: string;
  actor_email: string;
  actor_role: string;
  actor_ip: string;
  details: string;
  severity: string;
  bu: string;
}

const SEV_COLOR: Record<string, string> = { INFO: 'blue', WARNING: 'orange', CRITICAL: 'red' };
const ACTION_COLOR: Record<string, string> = {
  CREATE: 'green', UPDATE: 'blue', DELETE: 'red', KILL: 'red', STOP: 'orange',
  PAUSE: 'gold', RESUME: 'green', LOGIN: 'cyan', LOGOUT: 'default',
  APPROVE: 'green', REJECT: 'red', ACTIVATE: 'purple', EXPORT: 'geekblue',
  BULK_DELETE: 'red', GENERATE: 'blue', TOGGLE: 'orange', GDPR_ERASURE: 'red',
  BU_APPROVE: 'green', CIO_APPROVE: 'green', FEEDBACK: 'blue',
};

export default function ActivityLogPage() {
  const [action, setAction] = useState('');
  const [resource, setResource] = useState('');
  const [severity, setSeverity] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  const { data, isLoading } = useQuery<{ entries: ActivityEntry[]; total: number }>({
    queryKey: ['activity-log', action, resource, severity, search, page],
    queryFn: () => {
      const params = new URLSearchParams();
      if (action) params.set('action', action);
      if (resource) params.set('resource_type', resource);
      if (severity) params.set('severity', severity);
      if (search) params.set('actor', search);
      params.set('page', String(page));
      params.set('limit', '30');
      return api.get(`/api/activity-log?${params}`).then(r => r.data).catch(() => ({ entries: [], total: 0 }));
    },
    refetchInterval: 10000,
    retry: false,
  });

  const entries = data?.entries || [];
  const total = data?.total || 0;
  const criticalCount = entries.filter(e => e.severity === 'CRITICAL').length;

  const handleExportCSV = () => {
    window.open('/api/activity-log/export?format=csv', '_blank');
  };

  const columns = [
    { title: 'Time', dataIndex: 'timestamp', key: 'time', width: 140,
      render: (t: string) => t ? <Text style={{ fontSize: 11 }}>{dayjs(t).format('MMM DD HH:mm:ss')}</Text> : '-' },
    { title: 'Severity', dataIndex: 'severity', key: 'sev', width: 90,
      render: (v: string) => <Tag color={SEV_COLOR[v] || 'default'} style={{ fontWeight: 600 }}>{v}</Tag> },
    { title: 'Action', dataIndex: 'action', key: 'action', width: 120,
      render: (v: string) => <Tag color={ACTION_COLOR[v] || 'default'}>{v}</Tag> },
    { title: 'Resource', dataIndex: 'resource_type', key: 'resource', width: 100,
      render: (v: string) => <Tag>{v}</Tag> },
    { title: 'Resource ID', dataIndex: 'resource_id', key: 'rid', width: 160,
      render: (v: string) => v ? <Text code style={{ fontSize: 10 }}>{v.slice(0, 20)}</Text> : '-' },
    { title: 'Actor', dataIndex: 'actor_email', key: 'actor', width: 180,
      render: (v: string) => v || <Text type="secondary">system</Text> },
    { title: 'Role', dataIndex: 'actor_role', key: 'role', width: 80 },
    { title: 'IP', dataIndex: 'actor_ip', key: 'ip', width: 110,
      render: (v: string) => <Text style={{ fontSize: 11 }}>{v || '-'}</Text> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', width: 100 },
  ];

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  return (
    <>
      <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          <HistoryOutlined style={{ marginRight: 8 }} />Activity Log
        </Title>
        <Button icon={<DownloadOutlined />} onClick={handleExportCSV}>Export CSV</Button>
      </Space>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card size="small"><Statistic title="Total Events" value={total} prefix={<HistoryOutlined />} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title="Critical" value={criticalCount} prefix={<WarningOutlined />}
          valueStyle={criticalCount > 0 ? { color: '#dc2626' } : { color: '#16a34a' }} /></Card></Col>
        <Col span={12}>
          <Card size="small">
            <Space wrap>
              <Input placeholder="Search by actor..." prefix={<SearchOutlined />} value={search}
                onChange={e => { setSearch(e.target.value); setPage(1); }} style={{ width: 180 }} allowClear />
              <Select value={action || undefined} placeholder="Action" allowClear onChange={v => { setAction(v || ''); setPage(1); }}
                style={{ width: 130 }}
                options={['CREATE','UPDATE','DELETE','KILL','STOP','PAUSE','RESUME','LOGIN','LOGOUT','APPROVE','REJECT','ACTIVATE','EXPORT'].map(v => ({ value: v, label: v }))} />
              <Select value={resource || undefined} placeholder="Resource" allowClear onChange={v => { setResource(v || ''); setPage(1); }}
                style={{ width: 130 }}
                options={['agent','policy','template','process','approval','license','onboarding','report','session','memory'].map(v => ({ value: v, label: v }))} />
              <Select value={severity || undefined} placeholder="Severity" allowClear onChange={v => { setSeverity(v || ''); setPage(1); }}
                style={{ width: 120 }}
                options={[{ value: 'INFO', label: 'INFO' }, { value: 'WARNING', label: 'WARNING' }, { value: 'CRITICAL', label: 'CRITICAL' }]} />
            </Space>
          </Card>
        </Col>
      </Row>

      <Card>
        <Table<ActivityEntry>
          dataSource={entries}
          columns={columns}
          rowKey="id"
          size="small"
          pagination={{ current: page, pageSize: 30, total, onChange: setPage, showTotal: t => `${t} events` }}
          expandable={{
            expandedRowRender: (r) => (
              <div style={{ padding: 8 }}>
                <Text strong>Details: </Text>
                <pre style={{ fontSize: 11, background: '#f5f5f5', padding: 8, borderRadius: 4, maxHeight: 200, overflow: 'auto' }}>
                  {(() => { try { return JSON.stringify(JSON.parse(r.details), null, 2); } catch { return r.details || '{}'; } })()}
                </pre>
              </div>
            ),
          }}
          locale={{ emptyText: 'No activity logged yet. Actions will appear here as they happen.' }}
        />
      </Card>
    </>
  );
}
