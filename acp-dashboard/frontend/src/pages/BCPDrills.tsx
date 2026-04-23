import { useState } from 'react';
import {
  Typography, Card, Table, Tag, Button, Modal, Select, Space, message,
  Spin, Row, Col, Statistic, Input, Form, Descriptions,
} from 'antd';
import {
  ThunderboltOutlined, CheckCircleOutlined, CloseCircleOutlined,
  PlayCircleOutlined,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

interface BCPDrill {
  id: string;
  agent_id: string;
  drill_type: string;
  triggered_by: string;
  trigger: string;
  outcome: 'pending' | 'passed' | 'failed';
  fallback_path_verified: boolean;
  duration_ms: number;
  details: { drill_type?: string; checks?: Array<{ name: string; passed: boolean }> };
  started_at: string;
  completed_at: string | null;
}

function useDrills() {
  return useQuery<{ drills: BCPDrill[] }>({
    queryKey: ['bcp-drills'],
    queryFn: () => api.get('/api/bcp/drills').then((r) => r.data),
    refetchInterval: 30000,
    retry: false,
  });
}

const OUTCOME_COLOR: Record<string, string> = {
  passed: 'green',
  failed: 'red',
  pending: 'default',
};

export default function BCPDrills() {
  const qc = useQueryClient();
  const [runOpen, setRunOpen] = useState(false);
  const [detail, setDetail] = useState<BCPDrill | null>(null);
  const [runForm] = Form.useForm();

  const { data, isLoading } = useDrills();
  const rows = data?.drills ?? [];

  const runMut = useMutation({
    mutationFn: (body: { agent_id: string; drill_type: string; triggered_by: string }) =>
      api.post(`/api/bcp/drill/${body.agent_id}`, body).then((r) => r.data),
    onSuccess: () => {
      message.success('Drill completed');
      qc.invalidateQueries({ queryKey: ['bcp-drills'] });
      setRunOpen(false);
      runForm.resetFields();
    },
    onError: (err: Error) => message.error(`Drill failed: ${err.message}`),
  });

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const counts = {
    total: rows.length,
    passed: rows.filter((r) => r.outcome === 'passed').length,
    failed: rows.filter((r) => r.outcome === 'failed').length,
  };
  const passRate = counts.total > 0 ? ((counts.passed / counts.total) * 100).toFixed(0) : '—';

  const columns = [
    {
      title: 'Agent',
      dataIndex: 'agent_id',
      key: 'agent_id',
      render: (v: string) => <code style={{ fontSize: 12 }}>{v}</code>,
    },
    { title: 'Type', dataIndex: 'drill_type', key: 'drill_type', render: (v: string) => <Tag>{v}</Tag> },
    { title: 'Trigger', dataIndex: 'trigger', key: 'trigger' },
    {
      title: 'Outcome',
      dataIndex: 'outcome',
      key: 'outcome',
      render: (v: string) =>
        v === 'passed' ? (
          <Tag color="green" icon={<CheckCircleOutlined />}>PASSED</Tag>
        ) : v === 'failed' ? (
          <Tag color="red" icon={<CloseCircleOutlined />}>FAILED</Tag>
        ) : (
          <Tag color={OUTCOME_COLOR[v]}>{v.toUpperCase()}</Tag>
        ),
    },
    {
      title: 'Fallback Verified',
      dataIndex: 'fallback_path_verified',
      key: 'fv',
      render: (v: boolean) => (v ? '✓' : '—'),
    },
    {
      title: 'Duration',
      dataIndex: 'duration_ms',
      key: 'duration',
      render: (ms: number) => `${ms}ms`,
    },
    {
      title: 'When',
      dataIndex: 'started_at',
      key: 'started_at',
      render: (t: string) => new Date(t).toLocaleString(),
    },
    {
      title: 'Details',
      key: 'details',
      render: (_: unknown, row: BCPDrill) => (
        <Button size="small" onClick={() => setDetail(row)}>Checks</Button>
      ),
    },
  ];

  return (
    <>
      <Typography.Title level={3}>
        <ThunderboltOutlined /> AI BCP Drills (RBI FREE-AI Rec 21)
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        AI-specific Business Continuity Plan drills. Each drill simulates a failure mode
        (model failure, dependency outage, drift) and verifies the agent's fallback
        configuration. Supervisors can see cadence + pass rate per agent.
      </Typography.Paragraph>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Drills" value={counts.total} /></Card></Col>
        <Col span={6}>
          <Card>
            <Statistic title="Passed" value={counts.passed} valueStyle={{ color: '#16a34a' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Failed" value={counts.failed} valueStyle={{ color: '#dc2626' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Pass Rate" value={passRate} suffix="%" />
          </Card>
        </Col>
      </Row>

      <Card
        title="Drill History"
        extra={
          <Button type="primary" icon={<PlayCircleOutlined />} onClick={() => setRunOpen(true)}>
            Run Drill
          </Button>
        }
      >
        <Table
          dataSource={rows}
          columns={columns}
          rowKey="id"
          size="small"
          pagination={{ pageSize: 20 }}
          locale={{ emptyText: 'No drills run yet.' }}
        />
      </Card>

      {/* Run modal */}
      <Modal
        title="Run BCP Drill"
        open={runOpen}
        onCancel={() => setRunOpen(false)}
        onOk={() => runForm.submit()}
        confirmLoading={runMut.isPending}
      >
        <Form
          form={runForm}
          layout="vertical"
          onFinish={(v) => runMut.mutate(v)}
          initialValues={{ drill_type: 'model_failure' }}
        >
          <Form.Item name="agent_id" label="Agent ID" rules={[{ required: true }]}>
            <Input placeholder="e.g. agent_lending_loan_processing_disbursement_3aacaf" />
          </Form.Item>
          <Form.Item name="drill_type" label="Drill Type">
            <Select
              options={[
                { value: 'model_failure', label: 'Model Failure' },
                { value: 'dep_outage', label: 'Dependency Outage' },
                { value: 'drift', label: 'Drift Scenario' },
              ]}
            />
          </Form.Item>
          <Form.Item name="triggered_by" label="Triggered By">
            <Input placeholder="e.g. bcp-ops@acme.example" />
          </Form.Item>
        </Form>
      </Modal>

      {/* Checks modal */}
      <Modal
        title={`Drill ${detail?.id}`}
        open={!!detail}
        onCancel={() => setDetail(null)}
        footer={<Button onClick={() => setDetail(null)}>Close</Button>}
        width={640}
      >
        {detail && (
          <Descriptions column={1} bordered size="small">
            <Descriptions.Item label="Agent">{detail.agent_id}</Descriptions.Item>
            <Descriptions.Item label="Type">{detail.drill_type}</Descriptions.Item>
            <Descriptions.Item label="Outcome">
              <Tag color={OUTCOME_COLOR[detail.outcome]}>{detail.outcome.toUpperCase()}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="Checks">
              {detail.details?.checks?.length ? (
                <ul style={{ margin: 0, paddingLeft: 20 }}>
                  {detail.details.checks.map((c, i) => (
                    <li key={i}>
                      {c.passed ? '✓' : '✗'} <code style={{ fontSize: 12 }}>{c.name}</code>
                    </li>
                  ))}
                </ul>
              ) : (
                '—'
              )}
            </Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </>
  );
}
