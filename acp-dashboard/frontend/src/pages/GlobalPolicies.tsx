import { useState } from 'react';
import { Table, Card, Typography, Space, Button, Switch, Tag, Popconfirm, message, Modal, Input, Select, Alert } from 'antd';
import { PlusOutlined, DeleteOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { usePolicies, useTogglePolicy, useDeletePolicy, useGeneratePolicy } from '../api/hooks/usePolicies';
import { SeverityBadge } from '../components/StatusBadge';
import type { GlobalPolicy } from '../api/types';

const { Title, Text, Paragraph } = Typography;

export default function GlobalPolicies() {
  const { data: policies, isLoading } = usePolicies();
  const togglePolicy = useTogglePolicy();
  const deletePolicy = useDeletePolicy();
  const generatePolicy = useGeneratePolicy();

  const [genOpen, setGenOpen] = useState(false);
  const [description, setDescription] = useState('');
  const [severity, setSeverity] = useState('block');
  const [genResult, setGenResult] = useState<any>(null);

  const handleToggle = (id: string) => {
    togglePolicy.mutate(id, { onSuccess: () => message.success('Policy toggled') });
  };

  const handleDelete = (id: string) => {
    deletePolicy.mutate(id, { onSuccess: () => message.success('Policy deleted') });
  };

  const handleGenerate = () => {
    if (!description.trim()) { message.warning('Describe the policy you want to create'); return; }
    setGenResult(null);
    generatePolicy.mutate({ description: description.trim(), severity }, {
      onSuccess: (data: any) => {
        if (data.error) {
          setGenResult({ error: data.error });
        } else {
          setGenResult(data);
          message.success(`Policy "${data.policy_name || 'generated'}" created with ${data.patterns_count || '?'} patterns`);
          setDescription('');
          setGenOpen(false);
          setGenResult(null);
        }
      },
      onError: (err: any) => {
        setGenResult({ error: err?.response?.data?.error || 'Generation failed' });
      },
    });
  };

  const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name', render: (v: string) => <strong>{v}</strong> },
    { title: 'Category', dataIndex: 'category', key: 'category', width: 120 },
    { title: 'Pattern', dataIndex: 'pattern', key: 'pattern', ellipsis: true, render: (v: string) => <code>{v}</code> },
    { title: 'Severity', dataIndex: 'severity', key: 'severity', width: 100, render: (v: string) => <SeverityBadge severity={v} /> },
    { title: 'Status', dataIndex: 'enabled', key: 'enabled', width: 90,
      render: (v: boolean, record: GlobalPolicy) => (
        <Switch checked={v} size="small" onChange={() => handleToggle(record.id)} loading={togglePolicy.isPending} />
      ),
    },
    { title: 'Default', dataIndex: 'is_default', key: 'is_default', width: 80,
      render: (v: boolean) => v ? <Tag color="blue">DEFAULT</Tag> : null },
    { title: 'Action', key: 'action', width: 80,
      render: (_: unknown, record: GlobalPolicy) => (
        <Popconfirm title="Delete this policy?" onConfirm={() => handleDelete(record.id)}>
          <Button danger size="small" icon={<DeleteOutlined />} loading={deletePolicy.isPending} />
        </Popconfirm>
      ),
    },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Title level={3} style={{ margin: 0 }}>Global Policies</Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setGenOpen(true)}>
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

      {/* Generate Policy Modal */}
      <Modal
        title={<Space><ThunderboltOutlined /> Generate Policy from Natural Language</Space>}
        open={genOpen}
        onCancel={() => { setGenOpen(false); setGenResult(null); setDescription(''); }}
        footer={[
          <Button key="cancel" onClick={() => setGenOpen(false)}>Cancel</Button>,
          <Button key="generate" type="primary" icon={<ThunderboltOutlined />}
            loading={generatePolicy.isPending}
            disabled={!description.trim()}
            onClick={handleGenerate}>
            Generate & Apply
          </Button>,
        ]}
        width={640}
      >
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <div>
            <Text strong>Describe your policy in plain English:</Text>
            <Input.TextArea
              rows={4}
              value={description}
              onChange={e => setDescription(e.target.value)}
              placeholder="e.g. Never use abusive, offensive, or profane language. Block any content that could damage the company's reputation, including discriminatory remarks, threats, or inappropriate humor."
              style={{ marginTop: 8 }}
            />
          </div>

          <div>
            <Text strong>Severity: </Text>
            <Select value={severity} onChange={setSeverity} style={{ width: 160 }}
              options={[
                { value: 'block', label: 'Block (hard stop)' },
                { value: 'critical', label: 'Critical (alert + log)' },
                { value: 'warning', label: 'Warning (log only)' },
              ]} />
          </div>

          <Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 0 }}>
            The system will parse your description and generate regex patterns that are applied to all agent inputs and outputs in real-time.
            Patterns are enforced by the ACP content scanner (Q8 control) across all registered agents.
          </Paragraph>

          {genResult?.error && (
            <Alert type="error" message={genResult.error} showIcon />
          )}
        </Space>
      </Modal>
    </>
  );
}
