import { useState } from 'react';
import {
  Typography, Card, Table, Tag, Row, Col, Statistic, Spin, Rate, Button,
  Input, Space, message,
} from 'antd';
import {
  EyeOutlined, CheckCircleOutlined, ClockCircleOutlined, FlagOutlined,
} from '@ant-design/icons';
import { useReviews } from '../api/hooks/useReviews';
import { useSubmitFeedback } from '../api/hooks/useFeedback';
import { useAgents } from '../api/hooks/useAgents';
import BUFilter from '../components/BUFilter';
import type { Review } from '../api/types';

export default function ReviewQueue() {
  const [bu, setBu] = useState('all');
  const [page, setPage] = useState(1);
  const { data: agentData } = useAgents();
  const { data, isLoading } = useReviews(bu, page);
  const submitFeedback = useSubmitFeedback();

  // Per-row state for rating, override, comments
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [comments, setComments] = useState<Record<string, string>>({});
  const [overrideVisible, setOverrideVisible] = useState<Record<string, boolean>>({});
  const [overrideReasons, setOverrideReasons] = useState<Record<string, string>>({});

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const reviews = data?.reviews || [];
  const total = data?.total || 0;
  const pending = reviews.filter(r => !r.feedback).length;
  const reviewed = reviews.filter(r => r.feedback).length;

  const handleApprove = (id: string) => {
    submitFeedback.mutate({
      reviewId: id,
      rating: ratings[id] || 5,
      comment: comments[id],
    }, {
      onSuccess: () => message.success('Feedback submitted'),
    });
  };

  const handleOverride = (id: string) => {
    submitFeedback.mutate({
      reviewId: id,
      rating: ratings[id] || 1,
      override: overrideReasons[id] || 'Flagged for override',
      comment: comments[id],
    }, {
      onSuccess: () => { message.success('Override submitted'); setOverrideVisible(v => ({ ...v, [id]: false })); },
    });
  };

  const columns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', render: (n: string) => <strong>{n}</strong> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (b: string) => <Tag>{b}</Tag> },
    { title: 'Confidence', dataIndex: 'confidence', key: 'confidence', width: 100,
      render: (v: number) => {
        const pct = Math.round((v || 0) * 100);
        return <Tag color={pct >= 80 ? 'green' : pct >= 50 ? 'orange' : 'red'}>{pct}%</Tag>;
      },
    },
    { title: 'Feedback', dataIndex: 'feedback', key: 'feedback',
      render: (f: string | null) => f
        ? <Tag color={f === 'approved' ? 'green' : 'orange'}>{f}</Tag>
        : <Tag>pending</Tag> },
    { title: 'Rating', dataIndex: 'rating', key: 'rating',
      render: (r: number | null) => r != null ? <Rate disabled defaultValue={r} style={{ fontSize: 12 }} /> : '—' },
    { title: 'Time', dataIndex: 'created_at', key: 'time',
      render: (t: string) => t ? new Date(t).toLocaleString() : '—' },
  ];

  const expandedRowRender = (record: Review) => (
    <div style={{ padding: '8px 0' }}>
      <Typography.Text strong>Input:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, marginTop: 4 }}>
        {record.input_text || 'N/A'}
      </Typography.Paragraph>
      <Typography.Text strong>Output:</Typography.Text>
      <Typography.Paragraph style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, marginTop: 4 }}>
        {record.output_text || 'N/A'}
      </Typography.Paragraph>
      {record.reasoning && (
        <>
          <Typography.Text strong>Reasoning:</Typography.Text>
          <Typography.Paragraph style={{ background: '#f0f5ff', padding: 8, borderRadius: 4, marginTop: 4 }}>
            {record.reasoning}
          </Typography.Paragraph>
        </>
      )}
      {record.override_reason && (
        <>
          <Typography.Text strong>Override Reason:</Typography.Text>
          <Typography.Paragraph type="warning" style={{ marginTop: 4 }}>{record.override_reason}</Typography.Paragraph>
        </>
      )}

      {/* Feedback Controls */}
      {!record.feedback && (
        <Card size="small" style={{ marginTop: 12, background: '#fafafa' }}>
          <Space direction="vertical" style={{ width: '100%' }}>
            <div>
              <Typography.Text strong>Rating: </Typography.Text>
              <Rate value={ratings[record.id] || 0}
                onChange={v => setRatings(r => ({ ...r, [record.id]: v }))} />
            </div>
            <Input.TextArea rows={2} placeholder="Optional comment..."
              value={comments[record.id] || ''}
              onChange={e => setComments(c => ({ ...c, [record.id]: e.target.value }))} />
            <Space>
              <Button type="primary" icon={<CheckCircleOutlined />} size="small"
                loading={submitFeedback.isPending}
                onClick={() => handleApprove(record.id)}>
                Approve
              </Button>
              <Button icon={<FlagOutlined />} size="small" danger
                onClick={() => setOverrideVisible(v => ({ ...v, [record.id]: !v[record.id] }))}>
                Flag for Override
              </Button>
            </Space>
            {overrideVisible[record.id] && (
              <div style={{ marginTop: 8 }}>
                <Input placeholder="What should the agent have done instead?"
                  value={overrideReasons[record.id] || ''}
                  onChange={e => setOverrideReasons(r => ({ ...r, [record.id]: e.target.value }))} />
                <Button type="primary" danger size="small" style={{ marginTop: 8 }}
                  loading={submitFeedback.isPending}
                  onClick={() => handleOverride(record.id)}>
                  Submit Override
                </Button>
              </div>
            )}
          </Space>
        </Card>
      )}
    </div>
  );

  return (
    <>
      <Typography.Title level={3}>Review Queue</Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}><Card><Statistic title="Total Reviews" value={total} prefix={<EyeOutlined />} /></Card></Col>
        <Col span={8}><Card><Statistic title="Pending" value={pending} prefix={<ClockCircleOutlined />}
          valueStyle={pending > 0 ? { color: '#cf1322' } : undefined} /></Card></Col>
        <Col span={8}><Card><Statistic title="Reviewed" value={reviewed} prefix={<CheckCircleOutlined />}
          valueStyle={{ color: '#3f8600' }} /></Card></Col>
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
