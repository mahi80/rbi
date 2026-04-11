import { Table, Card, Typography } from 'antd';
import { useSessions } from '../api/hooks/useSessions';
import { StatusBadge } from '../components/StatusBadge';
import type { Session } from '../api/types';
import dayjs from 'dayjs';

const { Title } = Typography;

const columns = [
  {
    title: 'Agent',
    dataIndex: 'agent_name',
    key: 'agent_name',
    render: (v: string) => <strong>{v}</strong>,
  },
  {
    title: 'BU',
    dataIndex: 'bu',
    key: 'bu',
    width: 100,
  },
  {
    title: 'Status',
    dataIndex: 'status',
    key: 'status',
    width: 100,
    render: (v: string) => <StatusBadge status={v} />,
  },
  {
    title: 'Iterations',
    dataIndex: 'iterations',
    key: 'iterations',
    width: 90,
  },
  {
    title: 'Cost',
    dataIndex: 'cost_usd',
    key: 'cost_usd',
    width: 90,
    render: (v: number) => `$${(v || 0).toFixed(4)}`,
  },
  {
    title: 'Tokens',
    dataIndex: 'tokens_used',
    key: 'tokens_used',
    width: 90,
    render: (v: number) => (v || 0).toLocaleString(),
  },
  {
    title: 'Tool Calls',
    dataIndex: 'tool_calls',
    key: 'tool_calls',
    width: 90,
  },
  {
    title: 'Duration',
    dataIndex: 'duration_sec',
    key: 'duration_sec',
    width: 90,
    render: (v: number) => v != null ? `${v}s` : '—',
  },
  {
    title: 'Started',
    dataIndex: 'started_at',
    key: 'started_at',
    width: 160,
    render: (v: string) => v ? dayjs(v).format('YYYY-MM-DD HH:mm:ss') : '—',
  },
];

export default function Sessions() {
  const { data: sessions, isLoading } = useSessions();

  return (
    <>
      <Title level={3}>Sessions</Title>
      <Card>
        <Table<Session>
          columns={columns}
          dataSource={sessions || []}
          rowKey="id"
          loading={isLoading}
          pagination={{ pageSize: 15, showTotal: (t) => `${t} sessions` }}
          size="middle"
          scroll={{ x: 1000 }}
        />
      </Card>
    </>
  );
}
