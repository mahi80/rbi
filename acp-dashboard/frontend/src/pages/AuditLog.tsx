import { useState, useEffect } from 'react';
import { Table, Card, Typography, Space } from 'antd';
import { useAuditJSON } from '../api/hooks/useAudit';
import { AllowedBadge } from '../components/StatusBadge';
import HierarchyFilterBar, { useHierarchyFilter } from '../components/HierarchyFilterBar';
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
  const { value: filter, setValue: setFilter } = useHierarchyFilter();
  const [page, setPage] = useState(1);
  // Narrowing the filter (more specific scope) should reset pagination
  // to page 1 — otherwise an operator who's on page 7 of "all" and then
  // picks a specific agent sees an empty page 7 of 10 rows.
  useEffect(() => { setPage(1); }, [filter.bu, filter.process, filter.agent_id]);

  const { data, isLoading } = useAuditJSON(
    filter.bu || 'all',
    page,
    15,
    { process_name: filter.process, agent_id: filter.agent_id },
  );

  return (
    <>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <Title level={3} style={{ margin: 0 }}>Audit Log</Title>
        <HierarchyFilterBar value={filter} onChange={setFilter} />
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
