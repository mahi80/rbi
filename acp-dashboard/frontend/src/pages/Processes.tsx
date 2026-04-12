import { useState } from 'react';
import {
  Typography, Card, Row, Col, Statistic, Button, Modal, Form, Input, Select,
  Popconfirm, message, Spin, Tag, Space,
} from 'antd';
import {
  PartitionOutlined, PlusOutlined, DeleteOutlined,
} from '@ant-design/icons';
import { useProcesses, useCreateProcess, useDeleteProcess } from '../api/hooks/useProcesses';
import { useAgents } from '../api/hooks/useAgents';
import { StatusBadge, TierBadge } from '../components/StatusBadge';
import BUFilter from '../components/BUFilter';
import type { Process } from '../api/types';

export default function Processes() {
  const [addOpen, setAddOpen] = useState(false);
  const [buFilter, setBuFilter] = useState('all');
  const [form] = Form.useForm();
  const { data, isLoading } = useProcesses();
  const { data: agentData } = useAgents();
  const createProcess = useCreateProcess();
  const deleteProcess = useDeleteProcess();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const allProcesses = data?.processes || [];
  const processes = buFilter === 'all' ? allProcesses : allProcesses.filter(p => p.bu === buFilter);
  const active = processes.filter(p => p.status === 'active').length;
  const totalPending = processes.reduce((sum, p) => sum + (p.pending_approvals || 0), 0);
  const totalCost = processes.reduce((sum, p) => sum + (p.cost_today || 0), 0);

  const handleAdd = async () => {
    const values = await form.validateFields();
    createProcess.mutate(values, {
      onSuccess: () => { message.success('Process created'); setAddOpen(false); form.resetFields(); },
    });
  };

  const statusDotColor = (s: string) => {
    if (s === 'active') return 'green';
    if (s === 'warning' || s === 'degraded') return 'orange';
    if (s === 'failed' || s === 'stopped') return 'red';
    return 'gray';
  };

  return (
    <>
      <Typography.Title level={3}>
        Processes
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddOpen(true)} style={{ float: 'right' }}>
          Add Process
        </Button>
      </Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Processes" value={processes.length} prefix={<PartitionOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Active" value={active} valueStyle={{ color: '#3f8600' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Pending Approvals" value={totalPending}
          valueStyle={totalPending > 0 ? { color: '#cf1322' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="Cost Today" value={totalCost} precision={4} prefix="$" /></Card></Col>
      </Row>

      <BUFilter bus={agentData?.global.bus || []} value={buFilter} onChange={setBuFilter} />

      {/* Process Card Grid */}
      <Row gutter={16} className="process-grid" style={{ marginTop: 16 }}>
        {processes.map((p: Process) => (
          <Col key={p.id} xs={24} sm={12} lg={8}>
            <Card size="small" style={{ marginBottom: 16 }}
              title={
                <Space>
                  <span className={`status-dot ${statusDotColor(p.status)}`} />
                  <strong>{p.name}</strong>
                </Space>
              }
              extra={
                <Popconfirm title="Delete this process?" onConfirm={() =>
                  deleteProcess.mutate(p.id, { onSuccess: () => message.success('Deleted') })}>
                  <Button type="text" danger icon={<DeleteOutlined />} size="small" />
                </Popconfirm>
              }
            >
              <Space style={{ marginBottom: 8 }}>
                <Tag>{p.bu}</Tag>
                <TierBadge tier={p.tier} />
                <StatusBadge status={p.status} />
              </Space>
              <Row gutter={8}>
                <Col span={12}>
                  <div style={{ fontSize: 11, color: '#5f6580' }}>Decisions</div>
                  <div style={{ fontWeight: 600 }}>{p.decisions_today}</div>
                </Col>
                <Col span={12}>
                  <div style={{ fontSize: 11, color: '#5f6580' }}>Pending</div>
                  <div style={{ fontWeight: 600, color: p.pending_approvals > 0 ? '#dc2626' : undefined }}>
                    {p.pending_approvals}
                  </div>
                </Col>
                <Col span={12}>
                  <div style={{ fontSize: 11, color: '#5f6580' }}>Override %</div>
                  <div style={{ fontWeight: 600 }}>{((p.override_rate || 0) * 100).toFixed(1)}%</div>
                </Col>
                <Col span={12}>
                  <div style={{ fontSize: 11, color: '#5f6580' }}>Cost Today</div>
                  <div style={{ fontWeight: 600 }}>${(p.cost_today || 0).toFixed(4)}</div>
                </Col>
              </Row>
            </Card>
          </Col>
        ))}
        {processes.length === 0 && (
          <Col span={24}>
            <Card style={{ textAlign: 'center', color: '#9096ab' }}>No processes found</Card>
          </Col>
        )}
      </Row>

      <Modal title="Add Process" open={addOpen} onOk={handleAdd} onCancel={() => setAddOpen(false)}
        confirmLoading={createProcess.isPending}>
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="Process Name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="agent_name" label="Agent Name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="bu" label="Business Unit" initialValue="default"><Input /></Form.Item>
          <Form.Item name="tier" label="Tier" initialValue="TIER_2">
            <Select options={[{ value: 'TIER_1' }, { value: 'TIER_2' }, { value: 'TIER_3' }]} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
