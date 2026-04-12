import { useState } from 'react';
import { List, Card, Typography, Space, Button, Tag, Popconfirm, Input, message, Segmented, Collapse } from 'antd';
import { CheckOutlined, CloseOutlined } from '@ant-design/icons';
import { useApprovals, useApproveAction, useRejectAction } from '../api/hooks/useApprovals';
import { StatusBadge, TierBadge } from '../components/StatusBadge';
import type { Approval } from '../api/types';
import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';

dayjs.extend(relativeTime);

const { Title, Text } = Typography;

const TIER_BORDER: Record<string, string> = {
  TIER_1: '#16a34a',
  TIER_2: '#ea580c',
  TIER_3: '#dc2626',
};

export default function Approvals() {
  const { data: approvals, isLoading } = useApprovals();
  const approve = useApproveAction();
  const reject = useRejectAction();
  const [rejectReason, setRejectReason] = useState('');
  const [filter, setFilter] = useState('all');

  const handleApprove = (id: string) => {
    approve.mutate(id, { onSuccess: () => message.success('Approval granted') });
  };

  const handleReject = (id: string) => {
    reject.mutate(
      { approvalId: id, reason: rejectReason || 'Rejected by operator' },
      { onSuccess: () => { message.success('Approval rejected'); setRejectReason(''); } },
    );
  };

  const filtered = (approvals || []).filter(a => {
    if (filter === 'all') return true;
    return a.status === filter;
  });

  const pending = filtered.filter(a => a.status === 'pending');
  const resolved = filtered.filter(a => a.status !== 'pending');

  return (
    <>
      <Title level={3}>Approvals</Title>

      <Segmented
        value={filter}
        onChange={v => setFilter(v as string)}
        options={[
          { value: 'all', label: `All (${(approvals || []).length})` },
          { value: 'pending', label: `Pending (${(approvals || []).filter(a => a.status === 'pending').length})` },
          { value: 'approved', label: 'Approved' },
          { value: 'rejected', label: 'Rejected' },
        ]}
        style={{ marginBottom: 16 }}
      />

      <List
        grid={{ gutter: 16, xs: 1, sm: 1, md: 2, lg: 2, xl: 3 }}
        loading={isLoading}
        dataSource={pending}
        locale={{ emptyText: 'No pending approvals' }}
        renderItem={(item: Approval) => (
          <List.Item>
            <Card
              style={{ borderLeft: `4px solid ${TIER_BORDER[item.tier] || '#e2e5ed'}` }}
              title={
                <Space>
                  <Text strong>{item.agent_name}</Text>
                  <TierBadge tier={item.tier} />
                </Space>
              }
              extra={<StatusBadge status={item.status} />}
              size="small"
            >
              <Space direction="vertical" style={{ width: '100%' }} size="small">
                <div>
                  <Text type="secondary" style={{ fontSize: 11, fontFamily: 'monospace' }}>
                    {item.id.slice(0, 12)}
                  </Text>
                  <Text type="secondary" style={{ float: 'right', fontSize: 11 }}>
                    {dayjs(item.created_at).fromNow()}
                  </Text>
                </div>
                <div>
                  <Text type="secondary">Action: </Text>
                  <Tag color="blue" style={{ fontFamily: 'monospace' }}>{item.action}</Tag>
                </div>
                <div>
                  <Text type="secondary">BU: </Text><Text>{item.bu}</Text>
                </div>
                {item.args && Object.keys(item.args).length > 0 && (
                  <div style={{ fontSize: 11, color: '#5f6580' }}>
                    {Object.entries(item.args).slice(0, 3).map(([k, v]) => (
                      <div key={k}>{k}: {String(v)}</div>
                    ))}
                  </div>
                )}
                <Space style={{ marginTop: 8 }}>
                  <Button type="primary" icon={<CheckOutlined />} size="small"
                    loading={approve.isPending} onClick={() => handleApprove(item.id)}>
                    Approve
                  </Button>
                  <Popconfirm title="Reject this approval?"
                    description={<Input placeholder="Reason (optional)" value={rejectReason}
                      onChange={e => setRejectReason(e.target.value)} />}
                    onConfirm={() => handleReject(item.id)}
                    onCancel={() => setRejectReason('')}>
                    <Button danger icon={<CloseOutlined />} size="small" loading={reject.isPending}>
                      Reject
                    </Button>
                  </Popconfirm>
                </Space>
              </Space>
            </Card>
          </List.Item>
        )}
      />

      {resolved.length > 0 && (
        <Collapse style={{ marginTop: 24 }} items={[{
          key: 'history',
          label: `Resolved Approvals (${resolved.length})`,
          children: (
            <List
              grid={{ gutter: 16, xs: 1, sm: 1, md: 2, lg: 3, xl: 4 }}
              dataSource={resolved}
              renderItem={(item: Approval) => (
                <List.Item>
                  <Card size="small"
                    style={{ borderLeft: `4px solid ${TIER_BORDER[item.tier] || '#e2e5ed'}` }}
                    title={item.agent_name}
                    extra={<StatusBadge status={item.status} />}>
                    <Text type="secondary" style={{ fontSize: 11, fontFamily: 'monospace' }}>{item.action}</Text>
                    <br />
                    <Text type="secondary">{item.bu}</Text>
                    {item.decided_by && <><br /><Text type="secondary" style={{ fontSize: 11 }}>By: {item.decided_by}</Text></>}
                    {item.decided_at && <><br /><Text type="secondary" style={{ fontSize: 11 }}>{dayjs(item.decided_at).fromNow()}</Text></>}
                    {item.reject_reason && <><br /><Text type="warning" style={{ fontSize: 11 }}>Reason: {item.reject_reason}</Text></>}
                  </Card>
                </List.Item>
              )}
            />
          ),
        }]} />
      )}
    </>
  );
}
