import { useState } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Button, Modal, Form, Input, message, Spin } from 'antd';
import {
  DatabaseOutlined,
  SearchOutlined,
  PlusOutlined,
} from '@ant-design/icons';
import { useMemorySearch, useMemoryStats, useAddMemory } from '../api/hooks/useMemory';
import { useAgents } from '../api/hooks/useAgents';
import BUFilter from '../components/BUFilter';
import type { MemoryEntry } from '../types';

export default function Memory() {
  const [bu, setBu] = useState('all');
  const [query, setQuery] = useState('');
  const [addOpen, setAddOpen] = useState(false);
  const [form] = Form.useForm();
  const { data: agentData } = useAgents();
  const { data, isLoading } = useMemorySearch(bu !== 'all' ? bu : undefined, query || undefined);
  const { data: stats } = useMemoryStats();
  const addMemory = useAddMemory();

  const memories = data?.results || [];
  const totalMemories = data?.total || 0;

  const columns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', render: (n: string) => <strong>{n || '-'}</strong> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (b: string) => <Tag>{b}</Tag> },
    { title: 'User', dataIndex: 'user_id', key: 'user' },
    { title: 'Content', dataIndex: 'content', key: 'content', ellipsis: true, width: 400 },
    { title: 'Time', dataIndex: 'created_at', key: 'time',
      render: (t: number) => t ? new Date(t * 1000).toLocaleString() : '-' },
  ];

  const handleAdd = async () => {
    const values = await form.validateFields();
    addMemory.mutate(values, {
      onSuccess: () => { message.success('Memory added'); setAddOpen(false); form.resetFields(); },
    });
  };

  return (
    <>
      <Typography.Title level={3}>
        Agent Memory
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddOpen(true)} style={{ float: 'right' }}>Add Memory</Button>
      </Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}><Card><Statistic title="Total Memories" value={totalMemories} prefix={<DatabaseOutlined />} /></Card></Col>
        <Col span={8}><Card><Statistic title="BUs with Memories" value={stats && typeof stats === 'object' ? Object.keys(stats).filter(k => k !== 'total').length : 0} /></Card></Col>
        <Col span={8}><Card><Statistic title="Search Results" value={memories.length} prefix={<SearchOutlined />} /></Card></Col>
      </Row>

      <Card>
        <div style={{ display: 'flex', gap: 12, marginBottom: 12, alignItems: 'center' }}>
          <BUFilter bus={agentData?.global.bus || []} value={bu} onChange={setBu} />
          <Input.Search placeholder="Search memories..." onSearch={setQuery} allowClear style={{ maxWidth: 300 }} />
        </div>
        {isLoading ? <Spin /> : (
          <Table<MemoryEntry> dataSource={memories} columns={columns} rowKey="id" size="small" pagination={{ pageSize: 20 }} />
        )}
      </Card>

      <Modal title="Add Memory" open={addOpen} onOk={handleAdd} onCancel={() => setAddOpen(false)} confirmLoading={addMemory.isPending}>
        <Form form={form} layout="vertical">
          <Form.Item name="bu" label="Business Unit" initialValue="default" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="agent_name" label="Agent Name"><Input placeholder="Optional" /></Form.Item>
          <Form.Item name="user_id" label="User ID" initialValue="system"><Input /></Form.Item>
          <Form.Item name="content" label="Content" rules={[{ required: true }]}><Input.TextArea rows={4} placeholder="Memory content..." /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}
