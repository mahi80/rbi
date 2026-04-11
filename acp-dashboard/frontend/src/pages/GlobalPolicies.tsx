import { Table, Card, Typography, Space, Button, Switch, Tag, Popconfirm, message } from 'antd';
import { PlusOutlined, DeleteOutlined } from '@ant-design/icons';
import { usePolicies, useTogglePolicy, useDeletePolicy } from '../api/hooks/usePolicies';
import { SeverityBadge } from '../components/StatusBadge';
import type { GlobalPolicy } from '../api/types';

const { Title } = Typography;

export default function GlobalPolicies() {
  const { data: policies, isLoading } = usePolicies();
  const togglePolicy = useTogglePolicy();
  const deletePolicy = useDeletePolicy();

  const handleToggle = (id: string) => {
    togglePolicy.mutate(id, {
      onSuccess: () => message.success('Policy toggled'),
    });
  };

  const handleDelete = (id: string) => {
    deletePolicy.mutate(id, {
      onSuccess: () => message.success('Policy deleted'),
    });
  };

  const columns = [
    {
      title: 'Name',
      dataIndex: 'name',
      key: 'name',
      render: (v: string) => <strong>{v}</strong>,
    },
    {
      title: 'Category',
      dataIndex: 'category',
      key: 'category',
      width: 120,
    },
    {
      title: 'Pattern',
      dataIndex: 'pattern',
      key: 'pattern',
      ellipsis: true,
      render: (v: string) => <code>{v}</code>,
    },
    {
      title: 'Severity',
      dataIndex: 'severity',
      key: 'severity',
      width: 100,
      render: (v: string) => <SeverityBadge severity={v} />,
    },
    {
      title: 'Status',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 90,
      render: (v: boolean, record: GlobalPolicy) => (
        <Switch
          checked={v}
          size="small"
          onChange={() => handleToggle(record.id)}
          loading={togglePolicy.isPending}
        />
      ),
    },
    {
      title: 'Default',
      dataIndex: 'is_default',
      key: 'is_default',
      width: 80,
      render: (v: boolean) => v ? <Tag color="blue">DEFAULT</Tag> : null,
    },
    {
      title: 'Action',
      key: 'action',
      width: 80,
      render: (_: unknown, record: GlobalPolicy) => (
        <Popconfirm
          title="Delete this policy?"
          onConfirm={() => handleDelete(record.id)}
        >
          <Button
            danger
            size="small"
            icon={<DeleteOutlined />}
            loading={deletePolicy.isPending}
          />
        </Popconfirm>
      ),
    },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Title level={3} style={{ margin: 0 }}>Global Policies</Title>
        <Button type="primary" icon={<PlusOutlined />} disabled>
          Generate Policy
        </Button>
      </Space>
      <Card>
        <Table<GlobalPolicy>
          columns={columns}
          dataSource={policies || []}
          rowKey="id"
          loading={isLoading}
          pagination={{ pageSize: 15, showTotal: (t) => `${t} policies` }}
          size="middle"
          scroll={{ x: 900 }}
        />
      </Card>
    </>
  );
}
