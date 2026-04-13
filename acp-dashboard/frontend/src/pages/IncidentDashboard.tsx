import { Typography, Card, Row, Col, Statistic, Table, Tag, Space, Spin, Alert } from 'antd';
import { WarningOutlined, ClockCircleOutlined, CheckCircleOutlined, FireOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';
import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';
dayjs.extend(relativeTime);

interface Incident {
  id: string;
  incident_type: string;
  severity: string;
  agent_name: string;
  bu: string;
  title: string;
  details: string;
  status: string;
  assigned_to: string;
  sla_target_minutes: number;
  created_at: number;
  resolved_at: number;
}

function useIncidents() {
  return useQuery<{ incidents: Incident[]; stats: Record<string, number> }>({
    queryKey: ['incidents'],
    queryFn: () => api.get('/api/incidents').then(r => r.data).catch(() => ({ incidents: [], stats: {} })),
    refetchInterval: 15000,
    retry: false,
  });
}

const SEV_COLOR: Record<string, string> = { P1: '#dc2626', P2: '#ea580c', P3: '#ca8a04', P4: '#6366f1' };
const STATUS_COLOR: Record<string, string> = { OPEN: 'red', ACKNOWLEDGED: 'orange', INVESTIGATING: 'blue', RESOLVED: 'green', CLOSED: 'default' };

export default function IncidentDashboard() {
  const { data, isLoading } = useIncidents();
  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const incidents = data?.incidents || [];
  const open = incidents.filter(i => !['RESOLVED', 'CLOSED'].includes(i.status));
  const p1Open = open.filter(i => i.severity === 'P1');
  const mttr = data?.stats?.avg_mttr_hours || 0;

  const columns = [
    { title: 'Severity', dataIndex: 'severity', key: 'sev', width: 80,
      render: (v: string) => <Tag color={SEV_COLOR[v]} style={{ fontWeight: 700 }}>{v}</Tag> },
    { title: 'Title', dataIndex: 'title', key: 'title', render: (v: string) => <strong>{v}</strong> },
    { title: 'Type', dataIndex: 'incident_type', key: 'type', render: (v: string) => <Tag>{v}</Tag> },
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent' },
    { title: 'BU', dataIndex: 'bu', key: 'bu' },
    { title: 'Status', dataIndex: 'status', key: 'status',
      render: (v: string) => <Tag color={STATUS_COLOR[v]}>{v}</Tag> },
    { title: 'SLA', dataIndex: 'sla_target_minutes', key: 'sla',
      render: (v: number, r: Incident) => {
        if (['RESOLVED', 'CLOSED'].includes(r.status)) return <Tag color="green">Met</Tag>;
        const elapsed = (Date.now() / 1000 - r.created_at) / 60;
        const remaining = v - elapsed;
        if (remaining <= 0) return <Tag color="red">BREACHED</Tag>;
        return <span style={{ color: remaining < v * 0.25 ? '#dc2626' : '#16a34a' }}>{Math.round(remaining)}m left</span>;
      }},
    { title: 'Assigned', dataIndex: 'assigned_to', key: 'assigned', render: (v: string) => v || '—' },
    { title: 'Created', dataIndex: 'created_at', key: 'time',
      render: (v: number) => v ? dayjs.unix(v).fromNow() : '-' },
  ];

  return (
    <>
      <Typography.Title level={3}>Incident Management</Typography.Title>

      {p1Open.length > 0 && (
        <Alert type="error" icon={<FireOutlined />}
          message={`${p1Open.length} P1 CRITICAL incident(s) — immediate attention required`}
          showIcon style={{ marginBottom: 16 }} />
      )}

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Open Incidents" value={open.length} prefix={<WarningOutlined />}
          valueStyle={open.length > 0 ? { color: '#dc2626' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="P1 Critical" value={p1Open.length} prefix={<FireOutlined />}
          valueStyle={p1Open.length > 0 ? { color: '#dc2626' } : { color: '#16a34a' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Total Incidents" value={incidents.length} prefix={<ClockCircleOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Avg MTTR" value={mttr} suffix="hrs" precision={1} prefix={<CheckCircleOutlined />} /></Card></Col>
      </Row>

      <Card title={<Space>Incidents <Tag color={open.length > 0 ? 'red' : 'green'}>{open.length} open</Tag></Space>}>
        <Table dataSource={incidents} columns={columns} rowKey="id" size="small"
          pagination={{ pageSize: 20 }} locale={{ emptyText: 'No incidents — all systems healthy' }} />
      </Card>
    </>
  );
}
