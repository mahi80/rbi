import { Modal, Table, Tag, Statistic, Row, Col, Tabs, Empty, Spin } from 'antd';
import {
  CheckCircleOutlined, CloseCircleOutlined, WarningOutlined, MinusCircleOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../../api/client';

interface RuntimeData {
  agent: Record<string, unknown>;
  controls: { control_name: string; status: string; details: Record<string, unknown>; updated_at: string | null }[];
  recent_audit: {
    id: string; tool_name: string; allowed: boolean; reason: string;
    cost_usd: number; tokens: number; created_at: string | null;
  }[];
  recent_traces: {
    id: string; name: string; duration_ms: number; total_tokens: number;
    cost_usd: number; started_at: string | null; status: string;
  }[];
  metrics: {
    total_tool_calls: number; blocked_calls: number; block_rate: number;
    total_cost: number; total_tokens: number; avg_duration_ms: number;
  };
}

interface SubAgentPopupProps {
  open: boolean;
  onClose: () => void;
  parentAgentId: string;
  subAgentName: string;
  parentAgentName: string;
}

export default function SubAgentPopup({ open, onClose, parentAgentId, subAgentName, parentAgentName }: SubAgentPopupProps) {
  const { data, isLoading } = useQuery<RuntimeData>({
    queryKey: ['runtime-monitor', parentAgentId, subAgentName],
    queryFn: () =>
      api.get(`/api/agents/${parentAgentId}/runtime-monitor`, {
        params: { sub_agent_name: subAgentName },
      }).then(r => r.data),
    enabled: open && !!parentAgentId && !!subAgentName,
    refetchInterval: open ? 15000 : false,
  });

  const m = data?.metrics;
  const statusIcon: Record<string, typeof CheckCircleOutlined> = {
    active: CheckCircleOutlined, warning: WarningOutlined, inactive: MinusCircleOutlined,
  };
  const statusColor: Record<string, string> = { active: 'green', warning: 'orange', inactive: 'default' };

  return (
    <Modal
      title={<><span style={{ fontWeight: 600 }}>{subAgentName}</span> <span style={{ color: '#9096ab', fontWeight: 400, fontSize: 13 }}>in {parentAgentName}</span></>}
      open={open}
      onCancel={onClose}
      footer={null}
      width={700}
      destroyOnHidden
    >
      {isLoading ? (
        <div style={{ textAlign: 'center', padding: 40 }}><Spin size="large" /></div>
      ) : !data ? (
        <Empty description="No runtime data available" />
      ) : (
        <>
          {/* Summary metrics */}
          <Row gutter={16} style={{ marginBottom: 20 }}>
            <Col span={6}>
              <Statistic title="Tool Calls" value={m?.total_tool_calls || 0} styles={{ content: { fontSize: 18 } }} />
            </Col>
            <Col span={6}>
              <Statistic
                title="Block Rate"
                value={m?.block_rate || 0}
                suffix="%"
                styles={{ content: { fontSize: 18, color: (m?.block_rate || 0) > 20 ? '#dc2626' : '#16a34a' } }}
              />
            </Col>
            <Col span={6}>
              <Statistic title="Cost" value={m?.total_cost || 0} prefix="$" precision={3} styles={{ content: { fontSize: 18 } }} />
            </Col>
            <Col span={6}>
              <Statistic title="Avg Duration" value={Math.round(m?.avg_duration_ms || 0)} suffix="ms" styles={{ content: { fontSize: 18 } }} />
            </Col>
          </Row>

          <Tabs
            items={[
              {
                key: 'audit',
                label: `Audit Log (${data.recent_audit.length})`,
                children: data.recent_audit.length === 0 ? (
                  <Empty description="No audit entries" image={Empty.PRESENTED_IMAGE_SIMPLE} />
                ) : (
                  <Table
                    dataSource={data.recent_audit}
                    rowKey="id"
                    size="small"
                    pagination={{ pageSize: 8, size: 'small' }}
                    columns={[
                      {
                        title: 'Tool', dataIndex: 'tool_name', width: 140, ellipsis: true,
                      },
                      {
                        title: 'Result', dataIndex: 'allowed', width: 90,
                        render: (v: boolean) => (
                          <Tag
                            icon={v ? <CheckCircleOutlined /> : <CloseCircleOutlined />}
                            color={v ? 'green' : 'red'}
                          >
                            {v ? 'OK' : 'BLOCKED'}
                          </Tag>
                        ),
                      },
                      {
                        title: 'Reason', dataIndex: 'reason', ellipsis: true,
                      },
                      {
                        title: 'Cost', dataIndex: 'cost_usd', width: 70,
                        render: (v: number) => `$${(v || 0).toFixed(3)}`,
                      },
                      {
                        title: 'Time', dataIndex: 'created_at', width: 140,
                        render: (v: string) => v ? new Date(v).toLocaleString() : '-',
                      },
                    ]}
                  />
                ),
              },
              {
                key: 'controls',
                label: `Controls (${data.controls.length})`,
                children: data.controls.length === 0 ? (
                  <Empty description="No controls triggered" image={Empty.PRESENTED_IMAGE_SIMPLE} />
                ) : (
                  <Table
                    dataSource={data.controls}
                    rowKey="control_name"
                    size="small"
                    pagination={false}
                    columns={[
                      {
                        title: 'Control', dataIndex: 'control_name', width: 100,
                        render: (v: string) => <span style={{ fontWeight: 500 }}>{v}</span>,
                      },
                      {
                        title: 'Status', dataIndex: 'status', width: 110,
                        render: (s: string) => {
                          const Icon = statusIcon[s] || MinusCircleOutlined;
                          return <Tag icon={<Icon />} color={statusColor[s] || 'default'}>{s}</Tag>;
                        },
                      },
                      {
                        title: 'Updated', dataIndex: 'updated_at', width: 160,
                        render: (v: string) => v ? new Date(v).toLocaleString() : '-',
                      },
                    ]}
                  />
                ),
              },
              {
                key: 'traces',
                label: `Traces (${data.recent_traces.length})`,
                children: data.recent_traces.length === 0 ? (
                  <Empty description="No trace spans" image={Empty.PRESENTED_IMAGE_SIMPLE} />
                ) : (
                  <Table
                    dataSource={data.recent_traces}
                    rowKey="id"
                    size="small"
                    pagination={{ pageSize: 8, size: 'small' }}
                    columns={[
                      {
                        title: 'Span', dataIndex: 'name', ellipsis: true,
                      },
                      {
                        title: 'Duration', dataIndex: 'duration_ms', width: 90,
                        render: (v: number) => `${(v || 0).toFixed(0)}ms`,
                      },
                      {
                        title: 'Tokens', dataIndex: 'total_tokens', width: 80,
                        render: (v: number) => (v || 0).toLocaleString(),
                      },
                      {
                        title: 'Cost', dataIndex: 'cost_usd', width: 70,
                        render: (v: number) => `$${(v || 0).toFixed(3)}`,
                      },
                      {
                        title: 'Time', dataIndex: 'started_at', width: 140,
                        render: (v: string) => v ? new Date(v).toLocaleString() : '-',
                      },
                    ]}
                  />
                ),
              },
            ]}
          />
        </>
      )}
    </Modal>
  );
}
