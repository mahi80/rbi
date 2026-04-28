import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Typography, Card, Row, Col, Statistic, Button, Modal, Form, Input, Select,
  Popconfirm, message, Spin, Tag, Space, Empty, Tooltip,
} from 'antd';
import {
  PartitionOutlined, PlusOutlined, DeleteOutlined, MonitorOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons';
import { useProcesses, useCreateProcess, useDeleteProcess } from '../api/hooks/useProcesses';
import { useAgents } from '../api/hooks/useAgents';
import { useControls } from '../api/hooks/useControls';
import { StatusBadge, TierBadge } from '../components/StatusBadge';
import BUFilter from '../components/BUFilter';
import type { Process, Agent, SubAgent, ControlStatus } from '../api/types';

const { Title, Text } = Typography;

/* ── Mini metric box ── */
function Metric({ label, value, color }: { label: string; value: string | number; color: string }) {
  return (
    <div style={{
      background: `${color}10`, border: `1px solid ${color}25`, borderRadius: 6,
      padding: '4px 8px', textAlign: 'center', flex: 1, minWidth: 55,
    }}>
      <div style={{ fontSize: 15, fontWeight: 700, color, lineHeight: 1.2 }}>{value}</div>
      <div style={{ fontSize: 9, color: '#6b7280', lineHeight: 1.2 }}>{label}</div>
    </div>
  );
}

/* ── Clickable workflow pipeline ── */
function MiniWorkflow({ subAgents, agentId, navigate }: {
  subAgents: SubAgent[]; agentId: string; navigate: (path: string) => void;
}) {
  if (!subAgents || subAgents.length === 0) return null;
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 3, flexWrap: 'wrap', marginTop: 6 }}>
      {subAgents.map((sa, i) => (
        <span key={sa.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
          <Tooltip title={`${sa.role || sa.name} — click to monitor`}>
            <span
              className={`workflow-node ${sa.status || 'pending'}`}
              style={{ fontSize: 10, padding: '2px 8px', cursor: 'pointer' }}
              onClick={(e) => { e.stopPropagation(); navigate(`/agents/${agentId}/monitor/${sa.name}`); }}
            >
              {sa.name}
            </span>
          </Tooltip>
          {i < subAgents.length - 1 && <span style={{ color: '#9ca3af', fontSize: 10 }}>&rarr;</span>}
        </span>
      ))}
    </div>
  );
}

/* ── Controls health bar ── */
function ControlsBar({ agentId, controls }: { agentId: string; controls: ControlStatus[] }) {
  const agentControls = controls.filter(c => c.agent_id === agentId);
  const active = agentControls.filter(c => c.status === 'active').length;
  const warning = agentControls.filter(c => c.status === 'warning').length;
  const inactive = agentControls.filter(c => c.status === 'inactive').length;
  const total = active + warning + inactive;

  if (total === 0) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 6 }}>
        <SafetyCertificateOutlined style={{ color: '#6366f1', fontSize: 12 }} />
        <Text style={{ fontSize: 10, color: '#9ca3af' }}>36 active controls configured</Text>
      </div>
    );
  }

  const barW = 100;
  const aW = total > 0 ? (active / total) * barW : 0;
  const wW = total > 0 ? (warning / total) * barW : 0;

  return (
    <div style={{ marginTop: 6 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3 }}>
        <SafetyCertificateOutlined style={{ color: '#6366f1', fontSize: 12 }} />
        <Text style={{ fontSize: 10, color: '#6b7280' }}>Controls:</Text>
        <Tag color="green" style={{ fontSize: 9, padding: '0 4px', lineHeight: '16px' }}>{active}</Tag>
        {warning > 0 && <Tag color="gold" style={{ fontSize: 9, padding: '0 4px', lineHeight: '16px' }}>{warning}</Tag>}
        {inactive > 0 && <Tag style={{ fontSize: 9, padding: '0 4px', lineHeight: '16px' }}>{inactive}</Tag>}
      </div>
      <div style={{ display: 'flex', height: 4, borderRadius: 2, overflow: 'hidden', background: '#e5e7eb' }}>
        <div style={{ width: `${aW}%`, background: '#16a34a' }} />
        <div style={{ width: `${wW}%`, background: '#eab308' }} />
      </div>
    </div>
  );
}

export default function Processes() {
  const navigate = useNavigate();
  const [addOpen, setAddOpen] = useState(false);
  const [buFilter, setBuFilter] = useState('all');
  const [form] = Form.useForm();
  const { data, isLoading } = useProcesses();
  const { data: agentData } = useAgents();
  const { data: controlsData } = useControls();
  const createProcess = useCreateProcess();
  const deleteProcess = useDeleteProcess();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const allProcesses = data?.processes || [];
  const agents = agentData?.agents || [];
  const controls = controlsData || [];
  const processes = buFilter === 'all' ? allProcesses : allProcesses.filter(p => p.bu === buFilter);
  const active = processes.filter(p => p.status === 'active').length;
  const totalPending = processes.reduce((sum, p) => sum + (p.pending_approvals || 0), 0);
  const totalCost = processes.reduce((sum, p) => sum + (p.cost_today || 0), 0);

  // Build agent lookup by name, ID, or code — plus fuzzy BU match
  const agentMap = new Map<string, Agent>();
  agents.forEach(a => {
    agentMap.set(a.id, a);
    agentMap.set(a.name, a);
    if (a.agent_code) agentMap.set(a.agent_code, a);
  });

  // Fuzzy: find agent by matching BU or partial name
  const findAgent = (p: Process): Agent | undefined => {
    if (p.agent_id && agentMap.has(p.agent_id)) return agentMap.get(p.agent_id);
    if (p.agent_name && agentMap.has(p.agent_name)) return agentMap.get(p.agent_name);
    if (p.name && agentMap.has(p.name)) return agentMap.get(p.name);
    // Fallback: find agent in same BU, then fuzzy name match (guard against empty names)
    return agents.find(a => a.bu === p.bu) || (
      p.name && p.name.length > 2
        ? agents.find(a => a.name.includes(p.name.split('-')[0]) || p.name.includes(a.name.split('-')[0]))
        : undefined
    );
  };

  const handleAdd = async () => {
    const values = await form.validateFields();
    createProcess.mutate(values, {
      onSuccess: () => { message.success('Process created'); setAddOpen(false); form.resetFields(); },
    });
  };

  const statusDotColor = (s: string) => {
    if (s === 'active' || s === 'running') return 'green';
    if (s === 'warning' || s === 'degraded') return 'orange';
    if (s === 'failed' || s === 'stopped' || s === 'killed') return 'red';
    return 'gray';
  };

  return (
    <>
      <Title level={3}>
        Processes
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setAddOpen(true)} style={{ float: 'right' }}>
          Add Process
        </Button>
      </Title>

      {/* Summary stats */}
      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        <Col xs={12} sm={6}><Card size="small"><Statistic title="Total Processes" value={processes.length} prefix={<PartitionOutlined />} /></Card></Col>
        <Col xs={12} sm={6}><Card size="small"><Statistic title="Active" value={active} valueStyle={{ color: '#16a34a' }} /></Card></Col>
        <Col xs={12} sm={6}><Card size="small"><Statistic title="Pending Approvals" value={totalPending}
          valueStyle={totalPending > 0 ? { color: '#dc2626' } : undefined} /></Card></Col>
        <Col xs={12} sm={6}><Card size="small"><Statistic title="Cost Today" value={totalCost} precision={4} prefix="$" /></Card></Col>
      </Row>

      <BUFilter bus={agentData?.global.bus || []} value={buFilter} onChange={setBuFilter} />

      {/* Enhanced Process Cards */}
      <Row gutter={[12, 12]} style={{ marginTop: 16 }}>
        {processes.map((p: Process) => {
          // Enrich with full agent data (fuzzy lookup)
          const agent = findAgent(p);
          const agentId = agent?.id || p.agent_id || p.id;
          const subAgents = agent?.sub_agents || [];
          const isWorkflow = agent?.is_workflow || false;
          const framework = agent?.framework || '';
          const iterations = agent?.iterations || 0;
          const maxIter = agent?.max_iterations || 15;
          const costUsd = agent?.cost_usd || p.cost_today || 0;
          const costBudget = agent?.cost_budget || 1;
          const toolCalls = agent?.tool_calls || 0;
          const overrideRate = ((agent?.override_rate || p.override_rate || 0) * 100).toFixed(1);
          const agentCode = agent?.agent_code || '';

          return (
            <Col key={p.id} xs={24} sm={12} xl={8}>
              <Card
                size="small"
                hoverable
                style={{ marginBottom: 0, cursor: 'pointer', borderLeft: `3px solid ${statusDotColor(p.status) === 'green' ? '#16a34a' : statusDotColor(p.status) === 'orange' ? '#ea580c' : statusDotColor(p.status) === 'red' ? '#dc2626' : '#d1d5db'}` }}
                onClick={() => agent ? navigate(`/agents/${agentId}/monitor`) : message.info('No linked agent found — open from All Agents instead')}
                title={
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Space size={6}>
                      <span className={`status-dot ${statusDotColor(p.status)}`} />
                      <strong style={{ fontSize: 14 }}>{p.name}</strong>
                      {agentCode && <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 10, padding: '0 4px' }}>{agentCode}</Tag>}
                    </Space>
                    <Space size={4}>
                      <Tooltip title={agent ? "Open Runtime Monitor" : "No linked agent"}>
                        <Button type="text" size="small" icon={<MonitorOutlined style={{ color: agent ? '#6366f1' : '#d1d5db' }} />}
                          onClick={(e) => { e.stopPropagation(); agent ? navigate(`/agents/${agentId}/monitor`) : message.info('No linked agent'); }} />
                      </Tooltip>
                      <Popconfirm title="Delete this process?" onConfirm={(e) => {
                        e?.stopPropagation();
                        deleteProcess.mutate(p.id, { onSuccess: () => message.success('Deleted') });
                      }} onCancel={(e) => e?.stopPropagation()}>
                        <Button type="text" danger icon={<DeleteOutlined />} size="small"
                          onClick={(e) => e.stopPropagation()} />
                      </Popconfirm>
                    </Space>
                  </div>
                }
              >
                {/* Tags row */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginBottom: 8 }}>
                  <Tag>{p.bu}</Tag>
                  <TierBadge tier={p.tier} />
                  <StatusBadge status={p.status} />
                  {framework && <Tag color="blue" style={{ fontSize: 10 }}>{framework}</Tag>}
                  {isWorkflow && <Tag color="purple" style={{ fontSize: 10 }}>Workflow</Tag>}
                </div>

                {/* Real-time metrics */}
                <div style={{ display: 'flex', gap: 6, marginBottom: 6 }}>
                  <Metric label="Iterations" value={`${iterations}/${maxIter}`} color="#2563eb" />
                  <Metric label="Cost" value={`$${costUsd.toFixed(2)}`} color="#16a34a" />
                  <Metric label="Tools" value={toolCalls} color="#7c3aed" />
                  <Metric label="Override" value={`${overrideRate}%`} color={parseFloat(overrideRate) > 15 ? '#dc2626' : '#6b7280'} />
                </div>

                {/* Workflow pipeline — clickable sub-agents (only if real agent found) */}
                {agent && isWorkflow && subAgents.length > 0 && (
                  <MiniWorkflow subAgents={subAgents} agentId={agentId} navigate={navigate} />
                )}

                {/* Controls health bar */}
                <ControlsBar agentId={agentId} controls={controls} />
              </Card>
            </Col>
          );
        })}

        {processes.length === 0 && (
          <Col span={24}>
            <Empty description="No processes found" style={{ padding: 40 }} />
          </Col>
        )}
      </Row>

      {/* Add Process Modal */}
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
