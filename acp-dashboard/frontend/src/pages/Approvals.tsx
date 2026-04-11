import { useState } from 'react';
import { List, Card, Typography, Space, Button, Tag, Popconfirm, Input, message } from 'antd';
import { CheckOutlined, CloseOutlined } from '@ant-design/icons';
import { useApprovals, useApproveAction, useRejectAction } from '../api/hooks/useApprovals';
import { StatusBadge, TierBadge } from '../components/StatusBadge';
import type { Approval } from '../api/types';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

export default function Approvals() {
  const { data: approvals, isLoading } = useApprovals();
  const approve = useApproveAction();
  const reject = useRejectAction();
  const [rejectReason, setRejectReason] = useState('');

  const handleApprove = (id: string) => {
    approve.mutate(id, {
      onSuccess: () => message.success('Approval granted'),
    });
  };

  const handleReject = (id: string) => {
    reject.mutate(
      { approvalId: id, reason: rejectReason || 'Rejected by operator' },
      {
        onSuccess: () => {
          message.success('Approval rejected');
          setRejectReason('');
        },
      },
    );
  };

  const pending = approvals?.filter((a) => a.status === 'pending') || [];
  const resolved = approvals?.filter((a) => a.status !== 'pending') || [];

  return (
    <>
      <Title level={3}>Pending Approvals</Title>

      <List
        grid={{ gutter: 16, xs: 1, sm: 1, md: 2, lg: 2, xl: 3 }}
        loading={isLoading}
        dataSource={pending}
        locale={{ emptyText: 'No pending approvals' }}
        renderItem={(item: Approval) => (
          <List.Item>
            <Card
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
                  <Text type="secondary">Action: </Text>
                  <Tag color="blue">{item.action}</Tag>
                </div>
                <div>
                  <Text type="secondary">BU: </Text>
                  <Text>{item.bu}</Text>
                </div>
                <div>
                  <Text type="secondary">Created: </Text>
                  <Text>{dayjs(item.created_at).format('YYYY-MM-DD HH:mm')}</Text>
                </div>
                <Space style={{ marginTop: 8 }}>
                  <Button
                    type="primary"
                    icon={<CheckOutlined />}
                    size="small"
                    loading={approve.isPending}
                    onClick={() => handleApprove(item.id)}
                  >
                    Approve
                  </Button>
                  <Popconfirm
                    title="Reject this approval?"
                    description={
                      <Input
                        placeholder="Reason (optional)"
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                      />
                    }
                    onConfirm={() => handleReject(item.id)}
                    onCancel={() => setRejectReason('')}
                  >
                    <Button
                      danger
                      icon={<CloseOutlined />}
                      size="small"
                      loading={reject.isPending}
                    >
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
        <>
          <Title level={4} style={{ marginTop: 32 }}>Resolved</Title>
          <List
            grid={{ gutter: 16, xs: 1, sm: 1, md: 2, lg: 3, xl: 4 }}
            dataSource={resolved}
            renderItem={(item: Approval) => (
              <List.Item>
                <Card size="small" title={item.agent_name} extra={<StatusBadge status={item.status} />}>
                  <Text type="secondary">{item.action}</Text>
                  <br />
                  <Text type="secondary">{item.bu}</Text>
                  {item.decided_by && (
                    <>
                      <br />
                      <Text type="secondary">By: {item.decided_by}</Text>
                    </>
                  )}
                </Card>
              </List.Item>
            )}
          />
        </>
      )}
    </>
  );
}
