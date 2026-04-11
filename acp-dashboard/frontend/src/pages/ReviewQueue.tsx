import { useState } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Progress, Spin } from 'antd';
import {
  EyeOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
} from '@ant-design/icons';
import { useReviews } from '../api/hooks/useReviews';
import { useAgents } from '../api/hooks/useAgents';
import BUFilter from '../components/BUFilter';
import type { Review } from '../types';

export default function ReviewQueue() {
  const [bu, setBu] = useState('all');
  const [page, setPage] = useState(1);
  const { data: agentData } = useAgents();
  const { data, isLoading } = useReviews(bu, page);

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const reviews = data?.reviews || [];
  const total = data?.total || 0;
  const pending = reviews.filter(r => !r.feedback).length;
  const reviewed = reviews.filter(r => r.feedback).length;

  const columns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', render: (n: string) => <strong>{n}</strong> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (b: string) => <Tag>{b}</Tag> },
    { title: 'Confidence', dataIndex: 'confidence', key: 'confidence', width: 120,
      render: (v: number) => <Progress percent={Math.round((v || 0) * 100)} size="small" /> },
    { title: 'Feedback', dataIndex: 'feedback', key: 'feedback',
      render: (f: string | null) => f ? <Tag color={f === 'approved' ? 'green' : 'orange'}>{f}</Tag> : <Tag>pending</Tag> },
    { title: 'Rating', dataIndex: 'rating', key: 'rating', render: (r: number | null) => r != null ? `${r}/5` : '-' },
    { title: 'Reviewer', dataIndex: 'reviewer', key: 'reviewer', render: (r: string) => r || '-' },
    { title: 'Time', dataIndex: 'created_at', key: 'time', render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  const expandedRowRender = (record: Review) => (
    <div style={{ padding: '8px 0' }}>
      <Typography.Text strong>Input:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, marginTop: 4 }}>{record.input_text || 'N/A'}</Typography.Paragraph>
      <Typography.Text strong>Output:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, marginTop: 4 }}>{record.output_text || 'N/A'}</Typography.Paragraph>
      {record.reasoning && (<>
        <Typography.Text strong>Reasoning:</Typography.Text>
        <Typography.Paragraph style={{ background: '#f0f5ff', padding: 8, borderRadius: 4, marginTop: 4 }}>{record.reasoning}</Typography.Paragraph>
      </>)}
      {record.override_reason && (<>
        <Typography.Text strong>Override Reason:</Typography.Text>
        <Typography.Paragraph type="warning" style={{ marginTop: 4 }}>{record.override_reason}</Typography.Paragraph>
      </>)}
    </div>
  );

  return (
    <>
      <Typography.Title level={3}>Review Queue</Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}><Card><Statistic title="Total Reviews" value={total} prefix={<EyeOutlined />} /></Card></Col>
        <Col span={8}><Card><Statistic title="Pending" value={pending} prefix={<ClockCircleOutlined />} valueStyle={pending > 0 ? { color: '#cf1322' } : undefined} /></Card></Col>
        <Col span={8}><Card><Statistic title="Reviewed" value={reviewed} prefix={<CheckCircleOutlined />} valueStyle={{ color: '#3f8600' }} /></Card></Col>
      </Row>

      <Card>
        <BUFilter bus={agentData?.global.bus || []} value={bu} onChange={(v) => { setBu(v); setPage(1); }} />
        <Table<Review> dataSource={reviews} columns={columns} rowKey="id" size="small"
          expandable={{ expandedRowRender }}
          pagination={{ current: page, pageSize: 20, total, onChange: setPage }}
          style={{ marginTop: 12 }} />
      </Card>
    </>
  );
}
