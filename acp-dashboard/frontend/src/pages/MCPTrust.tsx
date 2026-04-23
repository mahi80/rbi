import { useState } from 'react';
import {
  Typography, Card, Row, Col, Statistic, Table, Tag, Spin, Button,
  Space, Modal, Input, message, Tooltip, Select, Descriptions,
} from 'antd';
import {
  SafetyOutlined, CheckCircleOutlined, WarningOutlined, StopOutlined,
  LockOutlined, InfoCircleOutlined,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

interface MCPTrustRecord {
  id: string;
  agent_id: string;
  bu: string;
  mcp_url: string;
  tls_fingerprint: string;
  tool_manifest: string;
  status: 'trusted' | 'pending' | 'drifted' | 'blocked';
  mode: 'strict' | 'tofu' | 'observe';
  first_seen_at: string | null;
  last_seen_at: string | null;
  approved_by: string;
  approved_at: string | null;
  notes: string;
}

interface MCPTrustListResponse {
  records: MCPTrustRecord[];
  counts: { trusted: number; pending: number; drifted: number; blocked: number; total: number };
}

function useMCPTrust(statusFilter: string) {
  return useQuery<MCPTrustListResponse>({
    queryKey: ['mcp-trust', statusFilter],
    queryFn: () =>
      api
        .get(`/api/mcp-trust${statusFilter ? `?status=${statusFilter}` : ''}`)
        .then((r) => r.data)
        .catch(() => ({ records: [], counts: { trusted: 0, pending: 0, drifted: 0, blocked: 0, total: 0 } })),
    refetchInterval: 30000,
    retry: false,
  });
}

const STATUS_COLOR: Record<string, string> = {
  trusted: 'green',
  pending: 'blue',
  drifted: 'orange',
  blocked: 'red',
};

const MODE_COLOR: Record<string, string> = {
  strict: 'red',
  tofu: 'blue',
  observe: 'default',
};

export default function MCPTrust() {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [detailRecord, setDetailRecord] = useState<MCPTrustRecord | null>(null);
  const [approveModal, setApproveModal] = useState<MCPTrustRecord | null>(null);
  const [rePinModal, setRePinModal] = useState<MCPTrustRecord | null>(null);
  const [operatorEmail, setOperatorEmail] = useState('');
  const [notes, setNotes] = useState('');
  const [newManifest, setNewManifest] = useState('');
  const [newFingerprint, setNewFingerprint] = useState('');

  const { data, isLoading } = useMCPTrust(statusFilter);
  const records = data?.records || [];
  const counts = data?.counts || { trusted: 0, pending: 0, drifted: 0, blocked: 0, total: 0 };

  const approve = useMutation({
    mutationFn: (args: { id: string; operator_email: string; notes: string }) =>
      api.post(`/api/mcp-trust/${args.id}/approve`, args).then((r) => r.data),
    onSuccess: () => {
      message.success('MCP server approved');
      queryClient.invalidateQueries({ queryKey: ['mcp-trust'] });
      setApproveModal(null);
      setNotes('');
    },
    onError: (err: Error) => message.error(`Approve failed: ${err.message}`),
  });

  const rePin = useMutation({
    mutationFn: (args: { id: string; operator_email: string; tool_manifest: string; tls_fingerprint: string }) =>
      api.post(`/api/mcp-trust/${args.id}/re-pin`, args).then((r) => r.data),
    onSuccess: () => {
      message.success('Baseline re-pinned');
      queryClient.invalidateQueries({ queryKey: ['mcp-trust'] });
      setRePinModal(null);
      setNewManifest('');
      setNewFingerprint('');
    },
    onError: (err: Error) => message.error(`Re-pin failed: ${err.message}`),
  });

  const dropRecord = useMutation({
    mutationFn: (id: string) => api.delete(`/api/mcp-trust/${id}`).then((r) => r.data),
    onSuccess: () => {
      message.success('Record deleted — next connection will re-TOFU');
      queryClient.invalidateQueries({ queryKey: ['mcp-trust'] });
    },
    onError: (err: Error) => message.error(`Delete failed: ${err.message}`),
  });

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const columns = [
    {
      title: 'Agent',
      dataIndex: 'agent_id',
      key: 'agent_id',
      render: (v: string) => <code style={{ fontSize: 12 }}>{v}</code>,
    },
    {
      title: 'BU',
      dataIndex: 'bu',
      key: 'bu',
      render: (v: string) => (v ? <Tag>{v}</Tag> : <span style={{ color: '#94a3b8' }}>—</span>),
    },
    {
      title: 'MCP Server URL',
      dataIndex: 'mcp_url',
      key: 'mcp_url',
      ellipsis: true,
      render: (v: string) => (
        <Tooltip title={v}>
          <code style={{ fontSize: 12 }}>{v}</code>
        </Tooltip>
      ),
    },
    {
      title: 'Mode',
      dataIndex: 'mode',
      key: 'mode',
      width: 100,
      render: (v: string) => <Tag color={MODE_COLOR[v] || 'default'}>{v.toUpperCase()}</Tag>,
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (v: string) => <Tag color={STATUS_COLOR[v] || 'default'}>{v.toUpperCase()}</Tag>,
    },
    {
      title: 'Manifest SHA',
      dataIndex: 'tool_manifest',
      key: 'tool_manifest',
      width: 140,
      render: (v: string) =>
        v ? <code style={{ fontSize: 11 }}>{v.slice(0, 12)}…</code> : <span style={{ color: '#94a3b8' }}>—</span>,
    },
    {
      title: 'Last Seen',
      dataIndex: 'last_seen_at',
      key: 'last_seen_at',
      width: 170,
      render: (t: string) => (t ? new Date(t).toLocaleString() : '—'),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 300,
      render: (_: unknown, row: MCPTrustRecord) => (
        <Space>
          <Button size="small" onClick={() => setDetailRecord(row)}>Details</Button>
          {(row.status === 'pending' || row.status === 'drifted' || row.status === 'blocked') && (
            <Button
              size="small"
              type="primary"
              icon={<CheckCircleOutlined />}
              onClick={() => setApproveModal(row)}
            >
              Approve
            </Button>
          )}
          {row.status === 'drifted' && (
            <Button size="small" onClick={() => setRePinModal(row)}>Re-pin</Button>
          )}
          <Button
            size="small"
            danger
            onClick={() => {
              Modal.confirm({
                title: 'Delete trust record?',
                content: 'Next time this agent connects to this MCP server, the fingerprint + manifest will be re-pinned from scratch.',
                onOk: () => dropRecord.mutate(row.id),
              });
            }}
          >
            Delete
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <>
      <Typography.Title level={3}>
        <LockOutlined /> MCP Server Trust (Q36)
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Every MCP server an agent talks to carries a supply-chain risk. Q36 pins each server's TLS
        fingerprint + tool-manifest hash on first connection (TOFU), and blocks any subsequent drift
        until an operator has reviewed the change. Strict mode enforces an explicit per-BU allowlist.
      </Typography.Paragraph>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card>
            <Statistic
              title="Trusted"
              value={counts.trusted}
              prefix={<SafetyOutlined />}
              valueStyle={{ color: '#16a34a' }}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic
              title="Pending Review"
              value={counts.pending}
              prefix={<InfoCircleOutlined />}
              valueStyle={{ color: '#2563eb' }}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic
              title="Drifted"
              value={counts.drifted}
              prefix={<WarningOutlined />}
              valueStyle={{ color: '#ea580c' }}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic
              title="Blocked"
              value={counts.blocked}
              prefix={<StopOutlined />}
              valueStyle={{ color: '#dc2626' }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="MCP Server Records"
        extra={
          <Space>
            <span style={{ color: '#64748b', fontSize: 13 }}>Filter by status:</span>
            <Select
              allowClear
              value={statusFilter || undefined}
              placeholder="All"
              style={{ width: 160 }}
              onChange={(v) => setStatusFilter(v || '')}
              options={[
                { value: 'trusted', label: 'Trusted' },
                { value: 'pending', label: 'Pending' },
                { value: 'drifted', label: 'Drifted' },
                { value: 'blocked', label: 'Blocked' },
              ]}
            />
          </Space>
        }
      >
        <Table
          dataSource={records}
          columns={columns}
          rowKey="id"
          size="small"
          pagination={{ pageSize: 20 }}
          locale={{
            emptyText:
              'No MCP server trust records yet. Records appear as soon as an agent connects to an MCP server with Q36 wired.',
          }}
        />
      </Card>

      {/* Detail drawer */}
      <Modal
        open={!!detailRecord}
        onCancel={() => setDetailRecord(null)}
        footer={<Button onClick={() => setDetailRecord(null)}>Close</Button>}
        title="MCP Server Trust Record"
        width={720}
      >
        {detailRecord && (
          <Descriptions column={1} bordered size="small">
            <Descriptions.Item label="Agent ID">{detailRecord.agent_id}</Descriptions.Item>
            <Descriptions.Item label="BU">{detailRecord.bu || '—'}</Descriptions.Item>
            <Descriptions.Item label="MCP URL"><code>{detailRecord.mcp_url}</code></Descriptions.Item>
            <Descriptions.Item label="Status">
              <Tag color={STATUS_COLOR[detailRecord.status]}>{detailRecord.status.toUpperCase()}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="Mode">
              <Tag color={MODE_COLOR[detailRecord.mode]}>{detailRecord.mode.toUpperCase()}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="TLS Fingerprint">
              <code style={{ fontSize: 11, wordBreak: 'break-all' }}>
                {detailRecord.tls_fingerprint || '—'}
              </code>
            </Descriptions.Item>
            <Descriptions.Item label="Tool Manifest SHA-256">
              <code style={{ fontSize: 11, wordBreak: 'break-all' }}>
                {detailRecord.tool_manifest || '—'}
              </code>
            </Descriptions.Item>
            <Descriptions.Item label="First Seen">
              {detailRecord.first_seen_at ? new Date(detailRecord.first_seen_at).toLocaleString() : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="Last Seen">
              {detailRecord.last_seen_at ? new Date(detailRecord.last_seen_at).toLocaleString() : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="Approved By">{detailRecord.approved_by || '—'}</Descriptions.Item>
            <Descriptions.Item label="Approved At">
              {detailRecord.approved_at ? new Date(detailRecord.approved_at).toLocaleString() : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="Notes">
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detailRecord.notes || '—'}</pre>
            </Descriptions.Item>
          </Descriptions>
        )}
      </Modal>

      {/* Approve modal */}
      <Modal
        open={!!approveModal}
        onCancel={() => setApproveModal(null)}
        onOk={() => {
          if (!approveModal) return;
          if (!operatorEmail) {
            message.error('Operator email is required');
            return;
          }
          approve.mutate({ id: approveModal.id, operator_email: operatorEmail, notes });
        }}
        confirmLoading={approve.isPending}
        title="Approve MCP Server"
        okText="Approve"
      >
        <p>
          Mark <code>{approveModal?.mcp_url}</code> as trusted for agent{' '}
          <code>{approveModal?.agent_id}</code>?
        </p>
        <Input
          placeholder="Operator email"
          value={operatorEmail}
          onChange={(e) => setOperatorEmail(e.target.value)}
          style={{ marginBottom: 8 }}
        />
        <Input.TextArea
          placeholder="Notes (optional — reason for approval)"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          rows={3}
        />
      </Modal>

      {/* Re-pin modal */}
      <Modal
        open={!!rePinModal}
        onCancel={() => setRePinModal(null)}
        onOk={() => {
          if (!rePinModal) return;
          if (!operatorEmail) {
            message.error('Operator email is required');
            return;
          }
          rePin.mutate({
            id: rePinModal.id,
            operator_email: operatorEmail,
            tool_manifest: newManifest,
            tls_fingerprint: newFingerprint,
          });
        }}
        confirmLoading={rePin.isPending}
        title="Re-pin MCP Server Baseline"
        okText="Re-pin"
      >
        <p>
          Update the trusted baseline for <code>{rePinModal?.mcp_url}</code>. Leave a field blank to
          keep the existing value.
        </p>
        <Input
          placeholder="Operator email"
          value={operatorEmail}
          onChange={(e) => setOperatorEmail(e.target.value)}
          style={{ marginBottom: 8 }}
        />
        <Input
          placeholder="New tool manifest SHA-256 (optional)"
          value={newManifest}
          onChange={(e) => setNewManifest(e.target.value)}
          style={{ marginBottom: 8 }}
        />
        <Input
          placeholder="New TLS fingerprint SHA-256 (optional)"
          value={newFingerprint}
          onChange={(e) => setNewFingerprint(e.target.value)}
        />
      </Modal>
    </>
  );
}
