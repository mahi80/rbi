import { useState } from 'react';
import { Table, Card, Typography, Space } from 'antd';
import { useAgents } from '../api/hooks/useAgents';
import { useAuditJSON } from '../api/hooks/useAudit';
import { AllowedBadge } from '../components/StatusBadge';
import BUFilter from '../components/BUFilter';
import type { AuditEntry } from '../api/types';
import dayjs from 'dayjs';

const { Title } = Typography;

const columns = [
  { title: 'Time', dataIndex: 'time', key: 'time',
    render: (v: string) => v ? dayjs(v).format('YYYY-MM-DD HH:mm:ss') : '—', width: 170 },
  { title: 'Tool / Node', dataIndex: 'tool', key: 'tool', render: (v: string) => <code>{v}</code> },
  { title: 'Agent', dataIndex: 'agent', key: 'agent', ellipsis: true, width: 200 },
  { title: 'BU', dataIndex: 'bu', key: 'bu', width: 120 },
  { title: 'Role', dataIndex: 'role', key: 'role', width: 80 },
  { title: 'Status', dataIndex: 'allowed', key: 'status',
    render: (v: boolean) => <AllowedBadge allowed={v} />, width: 100 },
  { title: 'Reason', dataIndex: 'reason', key: 'reason', ellipsis: true },
  { title: 'Cost', dataIndex: 'cost', key: 'cost',
    render: (v: number) => `$${(v || 0).toFixed(4)}`, width: 80 },
  { title: 'Tokens', dataIndex: 'tokens', key: 'tokens', width: 70 },
];

export default function AuditLog() {
  const [bu, setBu] = useState('all');
  const [page, setPage] = useState(1);
  const { data: agentData } = useAgents();
  const { data, isLoading } = useAuditJSON(bu, page);

  return (
    <>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Title level={3} style={{ margin: 0 }}>Audit Log</Title>
        <BUFilter bus={agentData?.global.bus || []} value={bu} onChange={(v) => { setBu(v); setPage(1); }} />
      </Space>
      <Card>
        <Table<AuditEntry>
          columns={columns}
          dataSource={data?.logs || []}
          rowKey="id"
          loading={isLoading}
          pagination={{
            current: page,
            total: data?.total || 0,
            pageSize: 15,
            onChange: setPage,
            showTotal: (t) => `${t} entries`,
          }}
          size="middle"
          scroll={{ x: 1100 }}
        />
      </Card>
    </>
  );
}
