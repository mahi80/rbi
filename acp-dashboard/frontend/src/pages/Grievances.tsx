import { useState } from 'react';
import {
  Typography, Card, Table, Tag, Button, Modal, Input, Form, Select, Space,
  message, Spin, Row, Col, Statistic, Descriptions,
} from 'antd';
import {
  MessageOutlined, CheckCircleOutlined, DownloadOutlined, EyeOutlined,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

interface Grievance {
  id: string;
  complainant_name: string;
  complainant_email: string;
  agent_id: string | null;
  decision_id: string | null;
  category: string;
  body: string;
  status: 'open' | 'under_review' | 'resolved' | 'closed';
  resolution_notes: string;
  explanation_pdf_sha256: string;
  assigned_to: string;
  created_at: string;
  resolved_at: string | null;
}

function useGrievances() {
  return useQuery<{ grievances: Grievance[] }>({
    queryKey: ['grievances'],
    queryFn: () => api.get('/api/grievances').then((r) => r.data),
    refetchInterval: 30000,
    retry: false,
  });
}

const STATUS_COLOR: Record<string, string> = {
  open: 'red',
  under_review: 'orange',
  resolved: 'green',
  closed: 'default',
};

const CATEGORY_LABEL: Record<string, string> = {
  explanation: 'Right to Explanation',
  unfair_decision: 'Unfair Decision',
  data_correction: 'Data Correction',
  opt_out: 'Opt-Out',
  other: 'Other',
};

export default function Grievances() {
  const qc = useQueryClient();
  const [detail, setDetail] = useState<Grievance | null>(null);
  const [resolve, setResolve] = useState<Grievance | null>(null);
  const [resolveForm] = Form.useForm();

  const { data, isLoading } = useGrievances();
  const rows = data?.grievances ?? [];

  const resolveMut = useMutation({
    mutationFn: (args: { id: string; body: Record<string, unknown> }) =>
      api.post(`/api/grievances/${args.id}/resolve`, args.body).then((r) => r.data),
    onSuccess: () => {
      message.success('Grievance resolved');
      qc.invalidateQueries({ queryKey: ['grievances'] });
      setResolve(null);
      resolveForm.resetFields();
    },
    onError: (err: Error) => message.error(`Resolve failed: ${err.message}`),
  });

  const downloadExplanation = async (id: string) => {
    try {
      const resp = await api.get(`/api/grievances/${id}/explanation`, {
        responseType: 'blob',
      });
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `Explanation_${id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      message.success('Explanation PDF downloaded');
    } catch {
      message.error('Download failed');
    }
  };

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const counts = {
    total: rows.length,
    open: rows.filter((r) => r.status === 'open').length,
    under_review: rows.filter((r) => r.status === 'under_review').length,
    resolved: rows.filter((r) => r.status === 'resolved').length,
  };

  const columns = [
    {
      title: 'Complainant',
      key: 'complainant',
      render: (_: unknown, r: Grievance) => (
        <span>
          {r.complainant_name || <em>Anonymous</em>}
          <br />
          <code style={{ fontSize: 11, color: '#64748b' }}>{r.complainant_email || '—'}</code>
        </span>
      ),
    },
    {
      title: 'Category',
      dataIndex: 'category',
      key: 'category',
      width: 160,
      render: (v: string) => <Tag>{CATEGORY_LABEL[v] || v}</Tag>,
    },
    {
      title: 'Agent / Decision',
      key: 'ref',
      render: (_: unknown, r: Grievance) => (
        <span>
          <code style={{ fontSize: 11 }}>{r.agent_id || '—'}</code>
          <br />
          <code style={{ fontSize: 11, color: '#64748b' }}>{r.decision_id || '—'}</code>
        </span>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 140,
      render: (v: string) => <Tag color={STATUS_COLOR[v] || 'default'}>{v.replace('_', ' ').toUpperCase()}</Tag>,
    },
    {
      title: 'Lodged',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 170,
      render: (t: string) => new Date(t).toLocaleString(),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 320,
      render: (_: unknown, r: Grievance) => (
        <Space>
          <Button size="small" icon={<EyeOutlined />} onClick={() => setDetail(r)}>
            View
          </Button>
          <Button
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => downloadExplanation(r.id)}
          >
            Explanation PDF
          </Button>
          {r.status !== 'resolved' && r.status !== 'closed' && (
            <Button
              size="small"
              type="primary"
              icon={<CheckCircleOutlined />}
              onClick={() => setResolve(r)}
            >
              Resolve
            </Button>
          )}
        </Space>
      ),
    },
  ];

  return (
    <>
      <Typography.Title level={3}>
        <MessageOutlined /> Grievances & Right-to-Explanation (RBI FREE-AI Rec 18)
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Consumer-facing grievance intake with right-to-explanation PDF. Public endpoint at{' '}
        <code>POST /api/grievances</code> accepts lodged complaints from any affected individual
        without authentication — operators triage and resolve on this page. Every grievance can be
        answered with a signed Explanation PDF (right-to-explanation per FREE-AI §4.4.55).
      </Typography.Paragraph>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total" value={counts.total} /></Card></Col>
        <Col span={6}>
          <Card><Statistic title="Open" value={counts.open} valueStyle={{ color: '#dc2626' }} /></Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Under Review" value={counts.under_review} valueStyle={{ color: '#ea580c' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Resolved" value={counts.resolved} valueStyle={{ color: '#16a34a' }} />
          </Card>
        </Col>
      </Row>

      <Card title="Grievances">
        <Table
          dataSource={rows}
          columns={columns}
          rowKey="id"
          size="small"
          pagination={{ pageSize: 20 }}
          locale={{ emptyText: 'No grievances lodged.' }}
        />
      </Card>

      {/* Detail modal */}
      <Modal
        title={`Grievance ${detail?.id}`}
        open={!!detail}
        onCancel={() => setDetail(null)}
        footer={<Button onClick={() => setDetail(null)}>Close</Button>}
        width={720}
      >
        {detail && (
          <Descriptions column={1} bordered size="small">
            <Descriptions.Item label="Complainant">
              {detail.complainant_name} · {detail.complainant_email || '—'}
            </Descriptions.Item>
            <Descriptions.Item label="Category">{CATEGORY_LABEL[detail.category]}</Descriptions.Item>
            <Descriptions.Item label="Agent">{detail.agent_id || '—'}</Descriptions.Item>
            <Descriptions.Item label="Decision">{detail.decision_id || '—'}</Descriptions.Item>
            <Descriptions.Item label="Body">
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detail.body || '—'}</pre>
            </Descriptions.Item>
            <Descriptions.Item label="Status">
              <Tag color={STATUS_COLOR[detail.status]}>{detail.status.replace('_', ' ').toUpperCase()}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="Resolution">
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detail.resolution_notes || '—'}</pre>
            </Descriptions.Item>
            <Descriptions.Item label="Explanation PDF SHA-256">
              <code style={{ fontSize: 11, wordBreak: 'break-all' }}>
                {detail.explanation_pdf_sha256 || '—'}
              </code>
            </Descriptions.Item>
          </Descriptions>
        )}
      </Modal>

      {/* Resolve modal */}
      <Modal
        title="Resolve Grievance"
        open={!!resolve}
        onCancel={() => setResolve(null)}
        onOk={() => resolveForm.submit()}
        confirmLoading={resolveMut.isPending}
      >
        <Form
          form={resolveForm}
          layout="vertical"
          onFinish={(values) => {
            if (!resolve) return;
            resolveMut.mutate({ id: resolve.id, body: values });
          }}
          initialValues={{ status: 'resolved' }}
        >
          <Form.Item name="status" label="Status">
            <Select
              options={[
                { value: 'under_review', label: 'Under Review' },
                { value: 'resolved', label: 'Resolved' },
                { value: 'closed', label: 'Closed' },
              ]}
            />
          </Form.Item>
          <Form.Item name="assigned_to" label="Assigned To">
            <Input placeholder="e.g. grievance@acme.example" />
          </Form.Item>
          <Form.Item name="resolution_notes" label="Resolution Notes">
            <Input.TextArea rows={4} placeholder="What was the outcome? What was communicated to the complainant?" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
