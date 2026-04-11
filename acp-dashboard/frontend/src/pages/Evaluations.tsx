import { useState } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Button, Modal, Form, Input, Select, Progress, message, Spin } from 'antd';
import {
  ExperimentOutlined,
  CheckCircleOutlined,
  BarChartOutlined,
  PlusOutlined,
} from '@ant-design/icons';
import { useEvaluations, useRunEvaluation } from '../api/hooks/useEvaluations';
import type { Evaluation } from '../types';

export default function Evaluations() {
  const [runOpen, setRunOpen] = useState(false);
  const [form] = Form.useForm();
  const { data, isLoading } = useEvaluations();
  const runEval = useRunEvaluation();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const evals = data?.evaluations || [];
  const total = evals.length;
  const avgScore = total > 0 ? evals.reduce((s, e) => s + (e.score || 0), 0) / total : 0;
  const passRate = total > 0 ? (evals.filter(e => e.passed).length / total * 100) : 0;

  const columns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', render: (n: string) => <strong>{n}</strong> },
    { title: 'Evaluator', dataIndex: 'evaluator_name', key: 'evaluator', render: (n: string) => <Tag color="blue">{n || 'default'}</Tag> },
    { title: 'Type', dataIndex: 'evaluator_type', key: 'type', render: (t: string) => <Tag>{t}</Tag> },
    { title: 'Score', dataIndex: 'score', key: 'score', width: 120,
      render: (v: number) => <Progress percent={Math.round((v || 0) * 100)} size="small" status={(v || 0) >= 0.7 ? 'success' : 'exception'} /> },
    { title: 'Passed', dataIndex: 'passed', key: 'passed',
      render: (p: boolean) => p ? <Tag color="green">PASS</Tag> : <Tag color="red">FAIL</Tag> },
    { title: 'Rationale', dataIndex: 'rationale', key: 'rationale', ellipsis: true, width: 250 },
    { title: 'Time', dataIndex: 'created_at', key: 'time', render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  const expandedRowRender = (record: Evaluation) => (
    <div style={{ padding: '8px 0' }}>
      <Typography.Text strong>Input:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, marginTop: 4 }}>{record.input_text || 'N/A'}</Typography.Paragraph>
      <Typography.Text strong>Output:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, marginTop: 4 }}>{record.output_text || 'N/A'}</Typography.Paragraph>
      <Typography.Text strong>Full Rationale:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f0f5ff', padding: 8, borderRadius: 4, marginTop: 4 }}>{record.rationale || 'N/A'}</Typography.Paragraph>
    </div>
  );

  const handleRun = async () => {
    const values = await form.validateFields();
    runEval.mutate(values, {
      onSuccess: () => { message.success('Evaluation started'); setRunOpen(false); form.resetFields(); },
    });
  };

  return (
    <>
      <Typography.Title level={3}>
        Evaluations
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setRunOpen(true)} style={{ float: 'right' }}>Run Evaluation</Button>
      </Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}><Card><Statistic title="Total Evaluations" value={total} prefix={<ExperimentOutlined />} /></Card></Col>
        <Col span={8}><Card><Statistic title="Avg Score" value={avgScore * 100} suffix="%" precision={1} prefix={<BarChartOutlined />} /></Card></Col>
        <Col span={8}><Card><Statistic title="Pass Rate" value={passRate} suffix="%" precision={1} prefix={<CheckCircleOutlined />} valueStyle={{ color: passRate >= 70 ? '#3f8600' : '#cf1322' }} /></Card></Col>
      </Row>

      <Card>
        <Table<Evaluation> dataSource={evals} columns={columns} rowKey="id" size="small" expandable={{ expandedRowRender }} pagination={{ pageSize: 20 }} />
      </Card>

      <Modal title="Run Evaluation" open={runOpen} onOk={handleRun} onCancel={() => setRunOpen(false)} confirmLoading={runEval.isPending} width={600}>
        <Form form={form} layout="vertical">
          <Form.Item name="agent_name" label="Agent Name" rules={[{ required: true }]}><Input placeholder="e.g. jindal-nl2sparql" /></Form.Item>
          <Form.Item name="evaluator_type" label="Evaluator Type" initialValue="groundedness">
            <Select options={[
              { value: 'groundedness', label: 'Groundedness' },
              { value: 'relevance', label: 'Relevance' },
              { value: 'safety', label: 'Safety' },
              { value: 'policy_compliance', label: 'Policy Compliance' },
              { value: 'completeness', label: 'Completeness' },
            ]} />
          </Form.Item>
          <Form.Item name="input_text" label="Input Text" rules={[{ required: true }]}><Input.TextArea rows={3} placeholder="The question or prompt..." /></Form.Item>
          <Form.Item name="output_text" label="Output Text" rules={[{ required: true }]}><Input.TextArea rows={3} placeholder="The agent's response..." /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}
