import { useState } from 'react';
import {
  Typography, Card, Table, Tag, Button, Modal, Input, Form, Select, Space,
  message, DatePicker, Row, Col, Statistic, Spin,
} from 'antd';
import {
  FileProtectOutlined, CheckCircleOutlined, DownloadOutlined,
  PlusOutlined, EditOutlined,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';
import dayjs from 'dayjs';

interface AIPolicy {
  id: string;
  title: string;
  version: string;
  bu: string;
  status: 'draft' | 'board_approved' | 'superseded';
  body_md: string;
  approved_by: string;
  approved_role: string;
  approved_at: string | null;
  board_minutes_ref: string;
  next_review_at: string | null;
  pdf_sha256: string;
  updated_at: string;
}

function usePolicies() {
  return useQuery<{ policies: AIPolicy[] }>({
    queryKey: ['ai-policy'],
    queryFn: () => api.get('/api/ai-policy').then((r) => r.data),
    refetchInterval: 30000,
    retry: false,
  });
}

const STATUS_COLOR: Record<string, string> = {
  draft: 'default',
  board_approved: 'green',
  superseded: 'orange',
};

export default function AIPolicy() {
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [approveOpen, setApproveOpen] = useState<AIPolicy | null>(null);
  const [createForm] = Form.useForm();
  const [approveForm] = Form.useForm();

  const { data, isLoading } = usePolicies();
  const policies = data?.policies ?? [];

  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.post('/api/ai-policy', body).then((r) => r.data),
    onSuccess: () => {
      message.success('Policy created');
      qc.invalidateQueries({ queryKey: ['ai-policy'] });
      setCreateOpen(false);
      createForm.resetFields();
    },
    onError: (err: Error) => message.error(`Create failed: ${err.message}`),
  });

  const approveMut = useMutation({
    mutationFn: (args: { id: string; body: Record<string, unknown> }) =>
      api.post(`/api/ai-policy/${args.id}/approve`, args.body).then((r) => r.data),
    onSuccess: () => {
      message.success('Policy board-approved');
      qc.invalidateQueries({ queryKey: ['ai-policy'] });
      setApproveOpen(null);
      approveForm.resetFields();
    },
    onError: (err: Error) => message.error(`Approve failed: ${err.message}`),
  });

  const exportPdf = async (id: string) => {
    try {
      const resp = await api.post(`/api/ai-policy/${id}/export`, {}, {
        responseType: 'blob',
      });
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `AIPolicy_${id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      message.success('PDF downloaded');
    } catch (e) {
      message.error('Export failed');
    }
  };

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const counts = {
    total: policies.length,
    approved: policies.filter((p) => p.status === 'board_approved').length,
    draft: policies.filter((p) => p.status === 'draft').length,
    due_review: policies.filter(
      (p) => p.next_review_at && new Date(p.next_review_at) < new Date(),
    ).length,
  };

  const columns = [
    {
      title: 'Title',
      dataIndex: 'title',
      key: 'title',
      render: (v: string, row: AIPolicy) => (
        <span>
          <strong>{v}</strong>
          <br />
          <code style={{ fontSize: 11, color: '#64748b' }}>
            {row.version} · {row.bu || 'All BUs'}
          </code>
        </span>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 150,
      render: (v: string) => <Tag color={STATUS_COLOR[v] || 'default'}>{v.replace('_', ' ').toUpperCase()}</Tag>,
    },
    {
      title: 'Approved By',
      dataIndex: 'approved_by',
      key: 'approved_by',
      render: (v: string, row: AIPolicy) =>
        v ? (
          <span>
            {v}
            <br />
            <code style={{ fontSize: 11 }}>{row.approved_role}</code>
          </span>
        ) : (
          <span style={{ color: '#94a3b8' }}>—</span>
        ),
    },
    {
      title: 'Next Review',
      dataIndex: 'next_review_at',
      key: 'next_review_at',
      render: (t: string | null) => (t ? dayjs(t).format('YYYY-MM-DD') : '—'),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 300,
      render: (_: unknown, row: AIPolicy) => (
        <Space>
          {row.status !== 'board_approved' && (
            <Button
              size="small"
              type="primary"
              icon={<CheckCircleOutlined />}
              onClick={() => setApproveOpen(row)}
            >
              Board Approve
            </Button>
          )}
          <Button size="small" icon={<DownloadOutlined />} onClick={() => exportPdf(row.id)}>
            Export PDF
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <>
      <Typography.Title level={3}>
        <FileProtectOutlined /> Board-Approved AI Policy (RBI FREE-AI Rec 14)
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        RBI FREE-AI Recommendation 14 requires every Regulated Entity to maintain a board-approved
        AI policy covering governance, accountability, risk appetite, operational safeguards,
        auditability, consumer protection, and liability framework. Approval requires an approver
        name, role, and reference to board meeting minutes.
      </Typography.Paragraph>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Policies" value={counts.total} /></Card></Col>
        <Col span={6}>
          <Card>
            <Statistic title="Board-Approved" value={counts.approved} valueStyle={{ color: '#16a34a' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Draft" value={counts.draft} valueStyle={{ color: '#64748b' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic
              title="Due Review"
              value={counts.due_review}
              valueStyle={{ color: counts.due_review > 0 ? '#dc2626' : '#16a34a' }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="AI Policies"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            New Policy
          </Button>
        }
      >
        <Table
          dataSource={policies}
          columns={columns}
          rowKey="id"
          size="small"
          pagination={{ pageSize: 20 }}
          locale={{ emptyText: 'No AI policies yet. Create one to satisfy RBI FREE-AI Rec 14.' }}
        />
      </Card>

      {/* Create modal */}
      <Modal
        title="New AI Policy"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        confirmLoading={createMut.isPending}
        width={720}
      >
        <Form
          form={createForm}
          layout="vertical"
          onFinish={(values) => createMut.mutate(values)}
          initialValues={{ version: 'v1.0.0', status: 'draft' }}
        >
          <Form.Item name="title" label="Title" rules={[{ required: true }]}>
            <Input placeholder="e.g. ACME Bank Board-Approved AI Policy" />
          </Form.Item>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="version" label="Version">
                <Input placeholder="v1.0.0" />
              </Form.Item>
            </Col>
            <Col span={16}>
              <Form.Item name="bu" label="Business Unit">
                <Input placeholder="Leave empty for all BUs" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="body_md" label="Policy Statement (markdown)">
            <Input.TextArea rows={6} placeholder="Policy narrative — covered areas per RBI FREE-AI §4.4.42..." />
          </Form.Item>
        </Form>
      </Modal>

      {/* Approve modal */}
      <Modal
        title="Board Approval"
        open={!!approveOpen}
        onCancel={() => setApproveOpen(null)}
        onOk={() => approveForm.submit()}
        confirmLoading={approveMut.isPending}
      >
        <Typography.Paragraph type="secondary">
          Record the board approval for <strong>{approveOpen?.title}</strong>. All fields are
          required and will be included in the exportable PDF artifact.
        </Typography.Paragraph>
        <Form
          form={approveForm}
          layout="vertical"
          onFinish={(values) => {
            if (!approveOpen) return;
            approveMut.mutate({
              id: approveOpen.id,
              body: {
                ...values,
                next_review_at: values.next_review_at
                  ? dayjs(values.next_review_at).toISOString()
                  : undefined,
              },
            });
          }}
        >
          <Form.Item name="approved_by" label="Approver Name" rules={[{ required: true }]}>
            <Input placeholder="e.g. Shri Example Chairperson" />
          </Form.Item>
          <Form.Item name="approved_role" label="Role" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'board_chair', label: 'Board Chair' },
                { value: 'audit_committee', label: 'Audit Committee' },
                { value: 'ceo_delegated', label: 'CEO (board-delegated)' },
              ]}
            />
          </Form.Item>
          <Form.Item name="board_minutes_ref" label="Board Minutes Reference">
            <Input placeholder="e.g. Board-Mins/2026-04/AGM-42" />
          </Form.Item>
          <Form.Item name="next_review_at" label="Next Review Due">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
