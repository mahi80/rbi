import { useState } from 'react';
import { Table, Card, Drawer, Descriptions, Typography, Space, Button, Popconfirm, message, InputNumber } from 'antd';
import { ClearOutlined } from '@ant-design/icons';
import { useAgents, useDeleteAgent, useCleanupAgents } from '../api/hooks/useAgents';
import { StatusBadge, RiskBadge, TierBadge } from '../components/StatusBadge';
import BUFilter from '../components/BUFilter';
import type { Agent } from '../api/types';
import dayjs from 'dayjs';

const { Title } = Typography;

export default function AgentManagement() {
  const [bu, setBu] = useState('all');
  const [selected, setSelected] = useState<Agent | null>(null);
  const [cleanupHours, setCleanupHours] = useState(24);
  const { data, isLoading } = useAgents(bu);
  const deleteAgent = useDeleteAgent();
  const cleanupAgents = useCleanupAgents();

  const columns = [
    { title: 'Agent', dataIndex: 'name', key: 'name', render: (v: string) => <strong>{v}</strong> },
    { title: 'BU', dataIndex: 'bu', key: 'bu' },
    { title: 'Framework', dataIndex: 'framework', key: 'framework', width: 100 },
    { title: 'Tier', dataIndex: 'autonomy_tier', key: 'tier', render: (v: string) => <TierBadge tier={v} />, width: 90 },
    { title: 'Risk', dataIndex: 'risk', key: 'risk', render: (v: string) => <RiskBadge risk={v} />, width: 80 },
    { title: 'Cost / Budget', key: 'cost', render: (_: unknown, r: Agent) => `$${r.cost_usd.toFixed(2)} / $${r.cost_budget.toFixed(2)}`, width: 130 },
    { title: 'Tool Calls', dataIndex: 'tool_calls', key: 'calls', width: 90 },
    { title: 'Iterations', dataIndex: 'iterations', key: 'iter', width: 90 },
    { title: 'Status', dataIndex: 'status', key: 'status', render: (v: string) => <StatusBadge status={v} />, width: 90 },
    { title: 'Last Heartbeat', dataIndex: 'last_heartbeat', key: 'hb',
      render: (v: number) => v ? dayjs.unix(v).format('HH:mm:ss') : '—', width: 110 },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Title level={3} style={{ margin: 0 }}>Agent Management</Title>
        <Space>
          <Popconfirm
            title={<>Clean up agents with no heartbeat in the last <InputNumber min={1} max={720} value={cleanupHours} onChange={(v) => setCleanupHours(v || 24)} size="small" style={{ width: 60 }} /> hours?</>}
            onConfirm={() => cleanupAgents.mutate(cleanupHours, { onSuccess: (r: any) => message.success(`Removed ${r?.data?.deleted ?? r?.deleted ?? 0} stale agents`) })}
          >
            <Button icon={<ClearOutlined />} loading={cleanupAgents.isPending}>Cleanup Stale</Button>
          </Popconfirm>
          <BUFilter bus={data?.global.bus || []} value={bu} onChange={setBu} />
        </Space>
      </Space>
      <Card>
        <Table<Agent>
          columns={columns}
          dataSource={data?.agents || []}
          rowKey="id"
          loading={isLoading}
          onRow={(record) => ({ onClick: () => setSelected(record), style: { cursor: 'pointer' } })}
          pagination={{ pageSize: 15, showTotal: (t) => `${t} agents` }}
          size="middle"
          scroll={{ x: 1000 }}
        />
      </Card>

      <Drawer
        title={selected?.name || 'Agent Detail'}
        open={!!selected}
        onClose={() => setSelected(null)}
        width={480}
      >
        {selected && (
          <>
            <Descriptions column={1} bordered size="small">
              <Descriptions.Item label="ID">{selected.id}</Descriptions.Item>
              <Descriptions.Item label="BU">{selected.bu}</Descriptions.Item>
              <Descriptions.Item label="Framework">{selected.framework}</Descriptions.Item>
              <Descriptions.Item label="Tier"><TierBadge tier={selected.autonomy_tier} /></Descriptions.Item>
              <Descriptions.Item label="Risk"><RiskBadge risk={selected.risk} /></Descriptions.Item>
              <Descriptions.Item label="Status"><StatusBadge status={selected.status} /></Descriptions.Item>
              <Descriptions.Item label="Cost">${selected.cost_usd.toFixed(4)} / ${selected.cost_budget.toFixed(2)}</Descriptions.Item>
              <Descriptions.Item label="Tool Calls">{selected.tool_calls}</Descriptions.Item>
              <Descriptions.Item label="Iterations">{selected.iterations} / {selected.max_iterations}</Descriptions.Item>
              <Descriptions.Item label="Token Budget">{selected.token_budget.toLocaleString()}</Descriptions.Item>
              <Descriptions.Item label="Override Rate">{(selected.override_rate * 100).toFixed(1)}%</Descriptions.Item>
              <Descriptions.Item label="Approval Required">{selected.require_approval ? 'Yes' : 'No'}</Descriptions.Item>
              <Descriptions.Item label="Created">{dayjs(selected.created_at).format('YYYY-MM-DD HH:mm')}</Descriptions.Item>
            </Descriptions>
            <div style={{ marginTop: 16 }}>
              <Popconfirm
                title="Delete this agent?"
                onConfirm={() => {
                  deleteAgent.mutate(selected.id, {
                    onSuccess: () => { message.success('Agent deleted'); setSelected(null); },
                  });
                }}
              >
                <Button danger>Delete Agent</Button>
              </Popconfirm>
            </div>
          </>
        )}
      </Drawer>
    </>
  );
}
