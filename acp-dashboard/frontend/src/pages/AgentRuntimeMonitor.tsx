import { useParams, useNavigate } from 'react-router-dom';
import {
  Typography, Card, Tag, Space, Button, Row, Col, Table, Tabs, Descriptions, Spin, Empty,
  Alert, Modal, Input, message,
} from 'antd';
import {
  ArrowLeftOutlined, CheckCircleOutlined,
  SafetyCertificateOutlined, ThunderboltOutlined, CodeOutlined,
  ClockCircleOutlined, PauseCircleOutlined,
} from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';
import { useRuntimeMonitor } from '../api/hooks/useRuntimeMonitor';
import { StatusBadge, RiskBadge, TierBadge, AllowedBadge } from '../components/StatusBadge';
import type { RuntimeControlEntry, RuntimeAuditEntry, RuntimeTraceEntry } from '../api/types';

const { Text, Title } = Typography;

/* 36 active controls metadata (Q1-Q36) */
const CONTROLS_META: Record<string, { q: string; name: string; cat: string }> = {
  Q1_LoopGuard: { q: 'Q1', name: 'Loop Guard', cat: 'critical' },
  _LoopGuardControl: { q: 'Q1', name: 'Loop Guard', cat: 'critical' },
  Q2_Policy: { q: 'Q2', name: 'Content Scanner', cat: 'critical' },
  _PolicyControl: { q: 'Q2', name: 'Content Scanner', cat: 'critical' },
  Q3_Versioning: { q: 'Q3', name: 'Versioning', cat: 'core' },
  _VersioningControl: { q: 'Q3', name: 'Versioning', cat: 'core' },
  Q4_Tracing: { q: 'Q4', name: 'Tracing', cat: 'core' },
  _TracingControl: { q: 'Q4', name: 'Tracing', cat: 'core' },
  Q5_Saga: { q: 'Q5', name: 'Saga / Tx Safety', cat: 'core' },
  _SagaControl: { q: 'Q5', name: 'Saga / Tx Safety', cat: 'core' },
  Q6_Autonomy: { q: 'Q6', name: 'Autonomy Gate', cat: 'warning' },
  _AutonomyControl: { q: 'Q6', name: 'Autonomy Gate', cat: 'warning' },
  Q7_Quality: { q: 'Q7', name: 'Quality Gate', cat: 'core' },
  _QualityControl: { q: 'Q7', name: 'Quality Gate', cat: 'core' },
  Q8_Security: { q: 'Q8', name: 'Security Gateway', cat: 'critical' },
  _SecurityControl: { q: 'Q8', name: 'Security Gateway', cat: 'critical' },
  Q9_Determinism: { q: 'Q9', name: 'Determinism', cat: 'core' },
  _DeterminismControl: { q: 'Q9', name: 'Determinism', cat: 'core' },
  Q10_Drift: { q: 'Q10', name: 'Drift Monitor', cat: 'core' },
  _DriftControl: { q: 'Q10', name: 'Drift Monitor', cat: 'core' },
  Q11_Cost: { q: 'Q11', name: 'Cost Budget', cat: 'warning' },
  _CostControl: { q: 'Q11', name: 'Cost Budget', cat: 'warning' },
  Q12_Feedback: { q: 'Q12', name: 'Feedback Loop', cat: 'ops' },
  _FeedbackControl: { q: 'Q12', name: 'Feedback Loop', cat: 'ops' },
  Q13_Compliance: { q: 'Q13', name: 'Compliance', cat: 'ops' },
  _ComplianceControl: { q: 'Q13', name: 'Compliance', cat: 'ops' },
  Q14_Fairness: { q: 'Q14', name: 'Fairness / Bias', cat: 'core' },
  _FairnessControl: { q: 'Q14', name: 'Fairness / Bias', cat: 'core' },
  Q15_Explainability: { q: 'Q15', name: 'Explainability', cat: 'core' },
  _ExplainabilityControl: { q: 'Q15', name: 'Explainability', cat: 'core' },
  Q16_Dependency: { q: 'Q16', name: 'Dependency Check', cat: 'core' },
  _DependencyControl: { q: 'Q16', name: 'Dependency Check', cat: 'core' },
  Q17_Experiment: { q: 'Q17', name: 'Experiment A/B', cat: 'ops' },
  _ExperimentControl: { q: 'Q17', name: 'Experiment A/B', cat: 'ops' },
  Q18_Tenant: { q: 'Q18', name: 'Data Isolation', cat: 'critical' },
  _TenantControl: { q: 'Q18', name: 'Data Isolation', cat: 'critical' },
  Q19_Consent: { q: 'Q19', name: 'Consent Mgmt', cat: 'ops' },
  _ConsentControl: { q: 'Q19', name: 'Consent Mgmt', cat: 'ops' },
  Q20_AgentAuth: { q: 'Q20', name: 'Agent Auth', cat: 'critical' },
  _AgentAuthControl: { q: 'Q20', name: 'Agent Auth', cat: 'critical' },
  Q21_DR: { q: 'Q21', name: 'Disaster Recovery', cat: 'ops' },
  _DisasterRecoveryControl: { q: 'Q21', name: 'Disaster Recovery', cat: 'ops' },
  Q22_SLA: { q: 'Q22', name: 'SLA Monitor', cat: 'core' },
  _SLAControl: { q: 'Q22', name: 'SLA Monitor', cat: 'core' },
  Q23_RedTeam: { q: 'Q23', name: 'Red Team Defense', cat: 'critical' },
  _RedTeamControl: { q: 'Q23', name: 'Red Team Defense', cat: 'critical' },
  Q24_Orchestration: { q: 'Q24', name: 'Multi-Agent Orch', cat: 'ops' },
  _OrchestratorControl: { q: 'Q24', name: 'Multi-Agent Orch', cat: 'ops' },
  Q25_PII: { q: 'Q25', name: 'PII/DLP Scanner', cat: 'critical' },
  Q26_Residency: { q: 'Q26', name: 'Data Residency', cat: 'critical' },
  Q27_Incident: { q: 'Q27', name: 'Incident Escalation', cat: 'critical' },
  // 2026 controls
  Q28_Hallucination: { q: 'Q28', name: 'Hallucination Guard', cat: 'critical' },
  Q29_InjectionFW: { q: 'Q29', name: 'Injection Firewall', cat: 'critical' },
  Q30_ToolPerms: { q: 'Q30', name: 'Tool Permissions', cat: 'warning' },
  Q31_MemoryGov: { q: 'Q31', name: 'Memory Governance', cat: 'ops' },
  Q32_Provenance: { q: 'Q32', name: 'AI Provenance', cat: 'ops' },
  Q33_RateLimiter: { q: 'Q33', name: 'Rate Limiter', cat: 'warning' },
  Q34_Confidentiality: { q: 'Q34', name: 'Confidentiality', cat: 'critical' },
  Q35_DataFlow: { q: 'Q35', name: 'Data Flow Control', cat: 'critical' },
  // v59.6 — wrappers landed; bind both Q36_* and the SDK class name for
  // status reporting symmetry with other entries.
  Q36_MCPTrust: { q: 'Q36', name: 'MCP Server Trust', cat: 'critical' },
  _MCPServerTrustControl: { q: 'Q36', name: 'MCP Server Trust', cat: 'critical' },
  _PIIScannerControl: { q: 'Q25', name: 'PII/DLP Scanner', cat: 'critical' },
  _DataResidencyControl: { q: 'Q26', name: 'Data Residency', cat: 'critical' },
  _IncidentManagerControl: { q: 'Q27', name: 'Incident Escalation', cat: 'critical' },
};

const catColor = (c: string) => c === 'critical' ? 'red' : c === 'warning' ? 'orange' : c === 'ops' ? 'green' : 'blue';
const statusTag = (s: string) => <Tag color={s === 'active' ? 'green' : s === 'warning' ? 'gold' : 'default'} style={{ fontSize: 10 }}>{s.toUpperCase()}</Tag>;

const spanTypeIcon: Record<string, { color: string; label: string }> = {
  llm_call: { color: '#7c3aed', label: 'LLM' },
  tool_call: { color: '#2563eb', label: 'Tool' },
  node: { color: '#16a34a', label: 'Node' },
  decision: { color: '#ea580c', label: 'Decision' },
};

/* ── Metric card ── */
function MetricBox({ label, value, sub, color }: { label: string; value: string | number; sub?: string; color: string }) {
  return (
    <div style={{
      background: `${color}10`, border: `1px solid ${color}30`, borderRadius: 8,
      padding: '8px 12px', textAlign: 'center', flex: 1, minWidth: 80,
    }}>
      <div style={{ fontSize: 20, fontWeight: 700, color }}>{value}</div>
      <div style={{ fontSize: 10, color: '#6b7280' }}>{label}</div>
      {sub && <div style={{ fontSize: 9, color: '#9ca3af' }}>{sub}</div>}
    </div>
  );
}

export default function AgentRuntimeMonitor() {
  const { agentId, subAgentName } = useParams<{ agentId: string; subAgentName?: string }>();
  const navigate = useNavigate();
  const { data, isLoading, error } = useRuntimeMonitor(agentId || '', subAgentName);

  // v59.5: pause-state banner (polls every 15 s). These hooks MUST be called
  // before the isLoading/error early-returns below — otherwise a render that
  // takes the error branch calls fewer hooks than a prior successful render,
  // which React rejects with error #310 ("rendered fewer hooks than expected").
  // Rules of Hooks: hooks run unconditionally, before any conditional return.
  const queryClient = useQueryClient();
  const { data: pauseState } = useQuery<{
    agent_id: string; paused: boolean;
    paused_at: string | null; paused_reason: string; paused_by: string;
  }>({
    queryKey: ['pause-state', agentId],
    queryFn: () => api.get(`/api/agents/${agentId}/pause-state`).then(r => r.data),
    enabled: !!agentId,
    refetchInterval: 15000,
    retry: false,
  });

  if (isLoading) {
    return <div style={{ textAlign: 'center', padding: 80 }}><Spin size="large" /><br /><Text type="secondary">Loading runtime monitor...</Text></div>;
  }

  if (error || !data || (data as any)?.error) {
    return (
      <div style={{ textAlign: 'center', padding: 80 }}>
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/agents')} style={{ marginBottom: 16 }}>Back to Agents</Button>
        <br />
        <Text type="danger">Failed to load runtime monitor: {(data as any)?.error || (error as any)?.message || 'Unknown error'}</Text>
      </div>
    );
  }

  const { agent, controls, recent_audit, recent_traces, metrics } = data;
  const displayName = subAgentName || agent?.name || 'Agent';

  const handleUnpause = () => {
    let rationale = '';
    Modal.confirm({
      title: 'Unpause this agent?',
      content: (
        <div>
          <p style={{ marginBottom: 8 }}>
            Q paused this agent because: <strong>{pauseState?.paused_reason || '(reason unavailable)'}</strong>
          </p>
          <p style={{ marginBottom: 8, fontSize: 12 }}>
            Confirm you've mitigated the underlying issue (patched the
            framework / replaced the affected MCP server / etc.) before
            unpausing. Provide a short rationale for the audit trail:
          </p>
          <Input.TextArea
            rows={3}
            placeholder="e.g. Upgraded LiteLLM to 1.41.2 which patches CVE-2026-30623; verified MCP fingerprint pinned"
            onChange={e => { rationale = e.target.value; }}
            autoFocus
          />
        </div>
      ),
      okText: "Unpause (audited)",
      okType: "danger",
      cancelText: "Keep paused",
      width: 540,
      onOk: async () => {
        try {
          const r = await api.post(`/api/agents/${agentId}/unpause`, { rationale });
          if (r.data?.ok) {
            message.success("Agent unpaused — audit row written");
            queryClient.invalidateQueries({ queryKey: ['pause-state', agentId] });
          } else {
            message.error(r.data?.error || "Unpause failed");
          }
        } catch (e: any) {
          message.error(e?.response?.data?.error || "Unpause failed (admin/CIO role required)");
        }
      },
    });
  };

  /* Audit table columns */
  const auditCols = [
    { title: 'Time', dataIndex: 'created_at', width: 80,
      render: (v: string) => v ? <Text style={{ fontSize: 10 }}>{new Date(v).toLocaleTimeString()}</Text> : '—' },
    { title: 'Tool', dataIndex: 'tool_name',
      render: (v: string) => <Text code style={{ fontSize: 10 }}>{v}</Text> },
    { title: 'Verdict', dataIndex: 'allowed', width: 80,
      render: (v: boolean) => <AllowedBadge allowed={v} /> },
    { title: 'Reason', dataIndex: 'reason', ellipsis: true,
      render: (v: string) => v ? <Text type="danger" style={{ fontSize: 10 }}>{v}</Text> : '—' },
    { title: 'Cost', dataIndex: 'cost_usd', width: 60,
      render: (v: number) => v ? `$${v.toFixed(3)}` : '—' },
    { title: 'Tokens', dataIndex: 'tokens', width: 60,
      render: (v: number) => v ? v.toLocaleString() : '—' },
  ];

  /* Trace table columns */
  const traceCols = [
    { title: 'Type', dataIndex: 'span_type', width: 70,
      render: (v: string) => {
        const info = spanTypeIcon[v] || { color: '#6b7280', label: v };
        return <Tag color={info.color} style={{ fontSize: 10 }}>{info.label}</Tag>;
      } },
    { title: 'Name', dataIndex: 'name',
      render: (v: string) => <Text code style={{ fontSize: 10 }}>{v}</Text> },
    { title: 'Model', dataIndex: 'llm_model', width: 90, ellipsis: true,
      render: (v: string) => v ? <Tag style={{ fontSize: 9 }}>{v}</Tag> : '—' },
    { title: 'Tokens', dataIndex: 'total_tokens', width: 60,
      render: (v: number) => v ? v.toLocaleString() : '—' },
    { title: 'Cost', dataIndex: 'cost_usd', width: 60,
      render: (v: number) => v ? `$${v.toFixed(3)}` : '—' },
    { title: 'Time', dataIndex: 'duration_ms', width: 65,
      render: (v: number) => v ? `${v.toFixed(0)}ms` : '—' },
    { title: 'Status', dataIndex: 'status', width: 75,
      render: (v: string) => <StatusBadge status={v || 'completed'} /> },
  ];

  return (
    <div style={{ overflow: 'hidden' }}>
      {/* Header */}
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, gap: 8 }}>
        <Space size="small" wrap>
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/agents')}>Back</Button>
          {agent?.agent_code && <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 13 }}>{agent.agent_code}</Tag>}
          <Title level={4} style={{ margin: 0 }}>{displayName}</Title>
          <StatusBadge status={agent?.status || 'idle'} />
          <span className="live-pulse" style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, color: '#16a34a' }}>
            <span style={{
              width: 8, height: 8, borderRadius: '50%', background: '#16a34a',
              animation: 'pulse 2s infinite',
            }} />
            Live
          </span>
        </Space>
      </div>

      {/* v59.5: Pause banner — only renders when Q has auto-paused the agent */}
      {pauseState?.paused && (
        <Alert
          type="error"
          showIcon
          icon={<PauseCircleOutlined />}
          style={{ marginBottom: 12 }}
          message={
            <Space wrap>
              <Text strong>This agent is PAUSED by Q</Text>
              <Tag color="red">paused_by: {pauseState.paused_by || 'system'}</Tag>
              {pauseState.paused_at && (
                <Tag>since {new Date(pauseState.paused_at).toLocaleString()}</Tag>
              )}
            </Space>
          }
          description={
            <div style={{ fontSize: 12 }}>
              <p style={{ margin: '4px 0' }}>{pauseState.paused_reason || '(no reason recorded)'}</p>
              <Space>
                <Button danger size="small" onClick={handleUnpause}>
                  Unpause (admin/CIO)
                </Button>
                <Button size="small" type="link" onClick={() => navigate('/cyber-risk/threat-intel')}>
                  View threat library →
                </Button>
              </Space>
            </div>
          }
        />
      )}

      {/* 3-Column Layout */}
      <Row gutter={[12, 12]}>

        {/* LEFT: Agent Identity + Metrics */}
        <Col xs={24} md={12} xl={6}>
          <Card size="small" title={<Text strong style={{ fontSize: 13 }}>Agent Identity</Text>}
            style={{ marginBottom: 8 }} styles={{ body: { padding: '6px 12px' } }}>
            <Descriptions size="small" column={1}
              labelStyle={{ fontSize: 11, color: '#6b7280', width: 75, padding: '3px 6px' }}
              contentStyle={{ fontSize: 12, padding: '3px 6px' }}>
              <Descriptions.Item label="BU"><Tag>{agent?.bu}</Tag></Descriptions.Item>
              <Descriptions.Item label="Framework"><Tag color="blue">{agent?.framework}</Tag></Descriptions.Item>
              <Descriptions.Item label="Tier"><TierBadge tier={agent?.autonomy_tier || 'TIER_2'} /></Descriptions.Item>
              <Descriptions.Item label="Risk"><RiskBadge risk={agent?.risk || 'LOW'} /></Descriptions.Item>
              <Descriptions.Item label="Status"><StatusBadge status={agent?.status || 'idle'} /></Descriptions.Item>
            </Descriptions>
          </Card>

          {/* Real-time metrics */}
          <Card size="small" title={<Space size={4}><ThunderboltOutlined style={{ color: '#ea580c' }} /><Text strong style={{ fontSize: 13 }}>Real-Time Metrics</Text></Space>}
            style={{ marginBottom: 8 }} styles={{ body: { padding: 8 } }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              <MetricBox label="Iterations" value={`${agent?.iterations || 0}/${agent?.max_iterations || 15}`} color="#2563eb" />
              <MetricBox label="Cost" value={`$${(agent?.cost_usd || 0).toFixed(2)}`} sub={`/ $${agent?.cost_budget || 1}`} color="#16a34a" />
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
              <MetricBox label="Tool Calls" value={metrics?.total_tool_calls || 0} color="#7c3aed" />
              <MetricBox label="Blocked" value={metrics?.blocked_calls || 0} sub={`${metrics?.block_rate || 0}%`} color="#dc2626" />
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
              <MetricBox label="Tokens" value={(agent?.token_budget || 50000).toLocaleString()} color="#0891b2" />
              <MetricBox label="Avg Duration" value={`${metrics?.avg_duration_ms || 0}ms`} color="#ca8a04" />
            </div>
          </Card>
        </Col>

        {/* CENTER: 35 Control Status */}
        <Col xs={24} md={12} xl={9}>
          <Card size="small"
            title={<Space size={6}><SafetyCertificateOutlined style={{ color: '#6366f1' }} /><Text strong style={{ fontSize: 13 }}>35 Governance Controls</Text></Space>}
            extra={
              <Space size={8}>
                <Tag color="green">{metrics?.controls_active || 0} Active</Tag>
                <Tag color="gold">{metrics?.controls_warning || 0} Warning</Tag>
                <Tag>{metrics?.controls_inactive || 0} Off</Tag>
              </Space>
            }
            styles={{ body: { padding: '4px 8px', maxHeight: 520, overflow: 'auto' } }}>
            {controls.length > 0 ? (
              <Table size="small" pagination={false} showHeader={false}
                dataSource={controls.map((c: RuntimeControlEntry, i: number) => {
                  const meta = CONTROLS_META[c.control_name] || { q: '?', name: c.control_name, cat: 'core' };
                  return { ...c, _key: i, ...meta };
                })}
                rowKey="_key"
                columns={[
                  { title: 'Q', dataIndex: 'q', width: 45,
                    render: (v: string, r: any) => <Tag color={catColor(r.cat)} style={{ fontSize: 10, fontWeight: 700 }}>{v}</Tag> },
                  { title: 'Control', dataIndex: 'name',
                    render: (v: string) => <Text style={{ fontSize: 12 }}>{v}</Text> },
                  { title: 'Status', dataIndex: 'status', width: 80,
                    render: (v: string) => statusTag(v) },
                  { title: 'Last Check', dataIndex: 'updated_at', width: 80,
                    render: (v: string) => v ? <Text type="secondary" style={{ fontSize: 10 }}>{new Date(v).toLocaleTimeString()}</Text> : '—' },
                ]}
              />
            ) : (
              /* If no control data yet, show all 32 as defaults */
              <div style={{ fontSize: 11 }}>
                <Row gutter={[4, 2]}>
                  {Object.entries(CONTROLS_META)
                    .filter(([k]) => k.startsWith('Q'))
                    .map(([k, v]) => (
                      <Col span={12} key={k} style={{ lineHeight: 1.8 }}>
                        <Tag color={catColor(v.cat)} style={{ fontSize: 10 }}>{v.q}</Tag> {v.name}
                        <Tag style={{ fontSize: 9, marginLeft: 4 }}>—</Tag>
                      </Col>
                    ))}
                </Row>
              </div>
            )}
          </Card>
        </Col>

        {/* RIGHT: Activity Feed (Audit + Traces) */}
        <Col xs={24} md={24} xl={9}>
          <Card size="small"
            title={<Space size={6}><CodeOutlined style={{ color: '#2563eb' }} /><Text strong style={{ fontSize: 13 }}>Activity Feed</Text></Space>}
            styles={{ body: { padding: 0 } }}>
            <Tabs
              size="small"
              defaultActiveKey="audit"
              style={{ padding: '0 8px' }}
              items={[
                {
                  key: 'audit',
                  label: <Space size={4}><CheckCircleOutlined />Tool Calls ({recent_audit.length})</Space>,
                  children: recent_audit.length > 0 ? (
                    <Table<RuntimeAuditEntry>
                      size="small" pagination={{ pageSize: 10, size: 'small' }}
                      dataSource={recent_audit} rowKey="id"
                      columns={auditCols}
                      scroll={{ x: 500 }}
                      rowClassName={(r) => r.allowed ? '' : 'audit-row-blocked'}
                    />
                  ) : (
                    <Empty description="No tool calls recorded yet" image={Empty.PRESENTED_IMAGE_SIMPLE} style={{ padding: 24 }} />
                  ),
                },
                {
                  key: 'traces',
                  label: <Space size={4}><ClockCircleOutlined />Traces ({recent_traces.length})</Space>,
                  children: recent_traces.length > 0 ? (
                    <Table<RuntimeTraceEntry>
                      size="small" pagination={{ pageSize: 10, size: 'small' }}
                      dataSource={recent_traces} rowKey="id"
                      columns={traceCols}
                      scroll={{ x: 550 }}
                    />
                  ) : (
                    <Empty description="No trace spans recorded yet" image={Empty.PRESENTED_IMAGE_SIMPLE} style={{ padding: 24 }} />
                  ),
                },
              ]}
            />
          </Card>
        </Col>
      </Row>
    </div>
  );
}
