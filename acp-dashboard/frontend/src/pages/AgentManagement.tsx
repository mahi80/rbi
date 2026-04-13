import { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Table, Card, Drawer, Descriptions, Typography, Space, Button, Popconfirm,
  message, InputNumber, Input, Select, Tag, Collapse, Tooltip, Divider,
} from 'antd';
import {
  ClearOutlined, SearchOutlined, PlayCircleOutlined, PauseCircleOutlined,
  StopOutlined, CloseCircleOutlined, ThunderboltOutlined, MonitorOutlined,
} from '@ant-design/icons';
import { useAgents, useDeleteAgent, useCleanupAgents, useAgentAction, useKillAgent } from '../api/hooks/useAgents';
import { useTemplates, useApplyTemplate, useUnlinkTemplate } from '../api/hooks/useTemplates';
import { StatusBadge, RiskBadge, TierBadge } from '../components/StatusBadge';
import BUFilter from '../components/BUFilter';
import WorkflowFlow from '../components/WorkflowFlow';
import KillConfirmModal from '../components/KillConfirmModal';
import type { Agent, SubAgent } from '../api/types';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

export default function AgentManagement() {
  const navigate = useNavigate();
  const [bu, setBu] = useState('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [cleanupHours, setCleanupHours] = useState(24);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkTemplateId, setBulkTemplateId] = useState<string | null>(null);
  const [killTarget, setKillTarget] = useState<Agent | null>(null);

  const { data, isLoading } = useAgents(bu);
  const selected = selectedId ? (data?.agents || []).find(a => a.id === selectedId) || null : null;
  const deleteAgent = useDeleteAgent();
  const cleanupAgents = useCleanupAgents();
  const agentAction = useAgentAction();
  const killAgent = useKillAgent();
  const { data: templates } = useTemplates();
  const applyTemplate = useApplyTemplate();
  const unlinkTemplate = useUnlinkTemplate();

  // Client-side filtering
  const filteredAgents = useMemo(() => {
    let agents = data?.agents || [];
    if (search) {
      const q = search.toLowerCase();
      agents = agents.filter(a =>
        a.name.toLowerCase().includes(q) ||
        (a.agent_code || '').toLowerCase().includes(q) ||
        a.bu.toLowerCase().includes(q)
      );
    }
    if (statusFilter !== 'all') {
      agents = agents.filter(a => a.status === statusFilter);
    }
    return agents;
  }, [data?.agents, search, statusFilter]);

  const handleAction = (agentId: string, action: 'pause' | 'stop' | 'resume') => {
    agentAction.mutate({ agentId, action }, {
      onSuccess: () => message.success(`Agent ${action}d`),
      onError: () => message.error(`Failed to ${action} agent`),
    });
  };

  const handleKill = () => {
    if (!killTarget) return;
    killAgent.mutate(killTarget.id, {
      onSuccess: () => { message.success(`Agent ${killTarget.name} killed`); setKillTarget(null); },
      onError: () => message.error('Failed to kill agent'),
    });
  };

  const handleBulkApply = () => {
    if (!bulkTemplateId || selectedIds.length === 0) return;
    applyTemplate.mutate({ templateId: bulkTemplateId, agentIds: selectedIds }, {
      onSuccess: () => { message.success(`Template applied to ${selectedIds.length} agents`); setSelectedIds([]); },
    });
  };

  const handleBulkDetach = () => {
    Promise.all(selectedIds.map(id => unlinkTemplate.mutateAsync(id)))
      .then(() => { message.success('Templates detached'); setSelectedIds([]); });
  };

  const actionButtons = (agent: Agent) => {
    const s = agent.status;
    const isStopped = s === 'stopped' || s === 'killed';
    const isPaused = s === 'paused';
    const isActive = s === 'running' || s === 'active' || s === 'escalated' || s === 'degraded';

    return (
      <Space size={6}>
        {/* Resume — only when paused */}
        {isPaused && (
          <Tooltip title="Resume">
            <Button size="small" icon={<PlayCircleOutlined />}
              style={{ color: '#16a34a', borderColor: '#16a34a' }}
              onClick={(e) => { e.stopPropagation(); handleAction(agent.id, 'resume'); }} />
          </Tooltip>
        )}
        {/* Pause — when active/running */}
        {isActive && (
          <Tooltip title="Pause">
            <Button size="small" icon={<PauseCircleOutlined />}
              style={{ color: '#ea580c', borderColor: '#ea580c' }}
              onClick={(e) => { e.stopPropagation(); handleAction(agent.id, 'pause'); }} />
          </Tooltip>
        )}
        {/* Stop — always visible unless already stopped */}
        {!isStopped && (
          <Tooltip title="Stop">
            <Button size="small" danger icon={<StopOutlined />}
              onClick={(e) => { e.stopPropagation(); handleAction(agent.id, 'stop'); }} />
          </Tooltip>
        )}
        {/* Kill — always visible unless already stopped */}
        {!isStopped && (
          <Tooltip title="Kill">
            <Button size="small" danger type="primary" icon={<CloseCircleOutlined />}
              style={{ background: '#7f1d1d', borderColor: '#7f1d1d' }}
              onClick={(e) => { e.stopPropagation(); setKillTarget(agent); }} />
          </Tooltip>
        )}
        {/* Restart indicator for stopped */}
        {isStopped && <Tag color="default" style={{ fontSize: 10 }}>Stopped</Tag>}
      </Space>
    );
  };

  const columns = [
    { title: 'Code', dataIndex: 'agent_code', key: 'code', width: 90, fixed: 'left' as const,
      render: (v: string) => v ? <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 12 }}>{v}</Tag> : '—' },
    { title: 'Agent', dataIndex: 'name', key: 'name', width: 180, ellipsis: true, render: (v: string, r: Agent) =>
      <Button type="link" style={{ padding: 0, fontWeight: 600, fontSize: 13 }} onClick={(e) => { e.stopPropagation(); setSelectedId(r.id); }}>{v}</Button> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', width: 140, ellipsis: true },
    { title: 'Framework', dataIndex: 'framework', key: 'framework', width: 100 },
    { title: 'Tier', dataIndex: 'autonomy_tier', key: 'tier', render: (v: string) => <TierBadge tier={v} />, width: 85 },
    { title: 'Risk', dataIndex: 'risk', key: 'risk', render: (v: string) => <RiskBadge risk={v} />, width: 75 },
    { title: 'Cost / Budget', key: 'cost', width: 130, render: (_: unknown, r: Agent) =>
      <Text style={{ fontSize: 12 }}>${r.cost_usd.toFixed(2)} / ${r.cost_budget.toFixed(2)}</Text> },
    { title: 'Status', dataIndex: 'status', key: 'status', render: (v: string) => <StatusBadge status={v} />, width: 100 },
    { title: 'Heartbeat', dataIndex: 'last_heartbeat', key: 'hb', width: 85,
      render: (v: number) => v ? <Text type="secondary" style={{ fontSize: 11 }}>{dayjs.unix(v).format('HH:mm:ss')}</Text> : '—' },
    { title: 'Actions', key: 'actions', width: 160, fixed: 'right' as const, render: (_: unknown, r: Agent) => actionButtons(r) },
  ];

  return (
    <>
      {/* Header */}
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Title level={3} style={{ margin: 0 }}>Agent Management</Title>
        <Space>
          <Popconfirm
            title={<>Clean up agents with no heartbeat in the last <InputNumber min={1} max={720} value={cleanupHours}
              onChange={(v) => setCleanupHours(v || 24)} size="small" style={{ width: 60 }} /> hours?</>}
            onConfirm={() => cleanupAgents.mutate(cleanupHours, {
              onSuccess: (r: any) => message.success(`Removed ${r?.data?.deleted ?? r?.deleted ?? 0} stale agents`),
            })}
          >
            <Button icon={<ClearOutlined />} loading={cleanupAgents.isPending}>Cleanup Stale</Button>
          </Popconfirm>
          <BUFilter bus={data?.global.bus || []} value={bu} onChange={setBu} />
        </Space>
      </Space>

      {/* Search & Filter Bar */}
      <Space style={{ marginBottom: 12, flexWrap: 'wrap' }}>
        <Input placeholder="Search by name, code, or BU..." prefix={<SearchOutlined />}
          value={search} onChange={e => setSearch(e.target.value)} style={{ width: 260 }} allowClear />
        <Select value={statusFilter} onChange={setStatusFilter} style={{ width: 140 }}
          options={[
            { value: 'all', label: 'All Status' },
            { value: 'running', label: 'Running' },
            { value: 'active', label: 'Active' },
            { value: 'paused', label: 'Paused' },
            { value: 'idle', label: 'Idle' },
            { value: 'stopped', label: 'Stopped' },
            { value: 'killed', label: 'Killed' },
            { value: 'failed', label: 'Failed' },
          ]} />
      </Space>

      {/* Bulk Action Bar */}
      {selectedIds.length > 0 && (
        <Card size="small" style={{ marginBottom: 12, background: '#f0f0ff', borderColor: '#6366f1' }}>
          <Space>
            <Text strong>{selectedIds.length} selected</Text>
            <Select placeholder="Select template" style={{ width: 200 }} value={bulkTemplateId}
              onChange={setBulkTemplateId} allowClear
              options={(templates || []).map(t => ({ value: t.id, label: t.name }))} />
            <Button type="primary" size="small" disabled={!bulkTemplateId}
              loading={applyTemplate.isPending} onClick={handleBulkApply}>Apply Template</Button>
            <Button size="small" danger onClick={handleBulkDetach}>Detach</Button>
            <Button size="small" onClick={() => setSelectedIds([])}>Clear</Button>
          </Space>
        </Card>
      )}

      {/* Agent Table */}
      <Card>
        <Table<Agent>
          columns={columns}
          dataSource={filteredAgents}
          rowKey="id"
          loading={isLoading}
          rowSelection={{
            selectedRowKeys: selectedIds,
            onChange: (keys) => setSelectedIds(keys as string[]),
          }}
          onRow={(record) => ({ onClick: () => setSelectedId(record.id), style: { cursor: 'pointer' } })}
          pagination={{ pageSize: 15, showTotal: (t) => `${t} agents` }}
          size="middle"
          scroll={{ x: 1200 }}
        />
      </Card>

      {/* Agent Detail Drawer */}
      <Drawer
        title={
          <Space>
            {selected?.agent_code && <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 14 }}>{selected.agent_code}</Tag>}
            {selected?.name || 'Agent Detail'}
          </Space>
        }
        open={!!selectedId}
        onClose={() => setSelectedId(null)}
        width={520}
      >
        {selected && (
          <>
            {/* Action Buttons */}
            <Space style={{ marginBottom: 16 }}>
              {(selected.status === 'running' || selected.status === 'active') && (
                <Button icon={<PauseCircleOutlined />} onClick={() => handleAction(selected.id, 'pause')}>Pause</Button>
              )}
              {selected.status === 'paused' && (
                <Button type="primary" icon={<PlayCircleOutlined />} onClick={() => handleAction(selected.id, 'resume')}>Resume</Button>
              )}
              {!['stopped', 'killed', 'stopping'].includes(selected.status) && (
                <>
                  <Button danger icon={<StopOutlined />} onClick={() => handleAction(selected.id, 'stop')}>Stop</Button>
                  <Button danger type="primary" icon={<ThunderboltOutlined />}
                    onClick={() => setKillTarget(selected)}>Kill</Button>
                </>
              )}
            </Space>

            <Descriptions column={1} bordered size="small">
              <Descriptions.Item label="ID"><Text copyable style={{ fontSize: 11 }}>{selected.id}</Text></Descriptions.Item>
              <Descriptions.Item label="BU">{selected.bu}</Descriptions.Item>
              <Descriptions.Item label="Framework">{selected.framework}</Descriptions.Item>
              <Descriptions.Item label="Tier"><TierBadge tier={selected.autonomy_tier} /></Descriptions.Item>
              <Descriptions.Item label="Risk"><RiskBadge risk={selected.risk} /></Descriptions.Item>
              <Descriptions.Item label="Status"><StatusBadge status={selected.status} /></Descriptions.Item>
              <Descriptions.Item label="Cost">${selected.cost_usd.toFixed(4)} / ${selected.cost_budget.toFixed(2)}</Descriptions.Item>
              <Descriptions.Item label="Tool Calls">{selected.tool_calls}</Descriptions.Item>
              <Descriptions.Item label="Iterations">{selected.iterations} / {selected.max_iterations}</Descriptions.Item>
              <Descriptions.Item label="Token Budget">{selected.token_budget.toLocaleString()}</Descriptions.Item>
              <Descriptions.Item label="Override Rate">{(selected.override_rate * 100).toFixed(1)}%</Descriptions.Item>
              <Descriptions.Item label="Approval Required">{selected.require_approval ? 'Yes' : 'No'}</Descriptions.Item>
              {selected.linked_template_id && (
                <Descriptions.Item label="Linked Template">
                  <Tag color="blue">{selected.linked_template_id}</Tag>
                </Descriptions.Item>
              )}
              <Descriptions.Item label="Created">{dayjs(selected.created_at).format('YYYY-MM-DD HH:mm')}</Descriptions.Item>
            </Descriptions>

            {/* Sub-agents / Workflow Flow */}
            {selected.is_workflow && selected.sub_agents && selected.sub_agents.length > 0 && (
              <>
                <Divider>Workflow Flow <Text type="secondary" style={{ fontSize: 11 }}>(click a node to monitor)</Text></Divider>
                <WorkflowFlow subAgents={selected.sub_agents}
                  onNodeClick={(sa: SubAgent) => navigate(`/agents/${selected.id}/monitor/${sa.name}`)} />
              </>
            )}

            {/* Runtime Monitor button for non-workflow agents */}
            {!selected.is_workflow && (
              <div style={{ marginTop: 12 }}>
                <Button type="default" icon={<MonitorOutlined />} block
                  onClick={() => navigate(`/agents/${selected.id}/monitor`)}>
                  Runtime Monitor
                </Button>
              </div>
            )}

            {/* Governance Config */}
            {selected.governance_config_json && Object.keys(selected.governance_config_json).length > 0 && (
              <Collapse style={{ marginTop: 16 }} items={[{
                key: 'gov',
                label: 'Governance Configuration (35 Controls)',
                children: (
                  <pre style={{ fontSize: 11, maxHeight: 300, overflow: 'auto', background: '#f5f5f5', padding: 12, borderRadius: 8 }}>
                    {JSON.stringify(selected.governance_config_json, null, 2)}
                  </pre>
                ),
              }]} />
            )}

            <div style={{ marginTop: 16 }}>
              <Popconfirm
                title="Delete this agent?"
                onConfirm={() => {
                  deleteAgent.mutate(selected.id, {
                    onSuccess: () => { message.success('Agent deleted'); setSelectedId(null); },
                  });
                }}
              >
                <Button danger>Delete Agent</Button>
              </Popconfirm>
            </div>
          </>
        )}
      </Drawer>

      {/* Kill Confirmation Modal */}
      <KillConfirmModal
        open={!!killTarget}
        agentName={killTarget?.name || ''}
        onConfirm={handleKill}
        onCancel={() => setKillTarget(null)}
        loading={killAgent.isPending}
      />
    </>
  );
}
