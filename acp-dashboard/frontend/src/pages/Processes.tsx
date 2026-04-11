import { useState } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Button, Modal, Form, Input, Select, Popconfirm, message, Spin } from 'antd';
import {
  PartitionOutlined,
  PlusOutlined,
  DeleteOutlined,
} from '@ant-design/icons';
import { useProcesses, useCreateProcess, useDeleteProcess } from '../api/hooks/useProcesses';
import { StatusBadge, TierBadge } from '../components/StatusBadge';
import type { Process } from '../types';

export default function Processes() {
  const [addOpen, setAddOpen] = useState(false);
  const [form] = Form.useForm();
  const { data, isLoading } = useProcesses();
  const createProcess = useCreateProcess();
  const deleteProcess = useDeleteProcess();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const processes = data?.processes || [];
  const active = processes.filter(p => p.status === 'active').length;
  const totalPending = processes.reduce((sum, p) => sum + (p.pending_approvals || 0), 0);
  const totalCost = processes.reduce((sum, p) => sum + (p.cost_today || 0), 0);

  const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name', render: (n: string) => <strong>{n}</strong> },
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent' },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (bu: string) => <Tag>{bu}</Tag> },
    { title: 'Status', dataIndex: 'status', key: 'status', render: (s: string) => <StatusBadge status={s} /> },
    { title: 'Tier', dataIndex: 'tier', key: 'tier', render: (t: string) => <TierBadge tier={t} /> },
    { title: 'Decisions', dataIndex: 'decisions_today', key: 'decisions' },
    { title: 'Pending', dataIndex: 'pending_approvals', key: 'pending', render: (v: number) => v > 0 ? <Tag color="orange">{v}</Tag> : 0 },
    { title: 'Override %', dataIndex: 'override_rate', key: 'override', render: (v: number) => `${((v || 0) * 100).toFixed(1)}%` },
    { title: 'Cost Today', dataIndex: 'cost_today', key: 'cost', render: (v: number) => `$${(v || 0).toFixed(4)}` },
    {
      title: 'Action', key: 'action', width: 80,
      render: (_: unknown, r: Process) => (
        <Popconfirm title="Delete this process?" onConfirm={() => deleteProcess.mutate(r.id, { onSuccess: () => message.success('Deleted') })}>
          <Button type="text" danger icon={<DeleteOutlined />} size="small" />
        </Popconfirm>
      ),
    },
  ];

  const handleAdd = async () => {
    const values = await form.validateFields();
    createProcess.mutate(values, {
      onSuccess: () => { message.success('Process created'); setAddOpen(false); form.resetFields(); },
    });
  };

  return (
    <>
      <Typography.Title level={3}>
        Processes
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddOpen(true)} style={{ float: 'right' }}>Add Process</Button>
      </Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Processes" value={processes.length} prefix={<PartitionOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Active" value={active} valueStyle={{ color: '#3f8600' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Pending Approvals" value={totalPending} valueStyle={totalPending > 0 ? { color: '#cf1322' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="Cost Today" value={totalCost} precision={4} prefix="$" /></Card></Col>
      </Row>

      <Card>
        <Table<Process> dataSource={processes} columns={columns} rowKey="id" size="small" pagination={{ pageSize: 20 }} />
      </Card>

      <Modal title="Add Process" open={addOpen} onOk={handleAdd} onCancel={() => setAddOpen(false)} confirmLoading={createProcess.isPending}>
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="Process Name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="agent_name" label="Agent Name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="bu" label="Business Unit" initialValue="default"><Input /></Form.Item>
          <Form.Item name="tier" label="Tier" initialValue="TIER_2">
            <Select options={[{ value: 'TIER_1', label: 'TIER_1' }, { value: 'TIER_2', label: 'TIER_2' }, { value: 'TIER_3', label: 'TIER_3' }]} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
