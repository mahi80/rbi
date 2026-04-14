import { useState } from 'react';
import { Card, Col, Row, Typography, Modal, Table, Tag, Progress, Statistic, Divider, Alert } from 'antd';
import {
  CheckCircleOutlined, WarningOutlined, CloseCircleOutlined,
  SafetyCertificateOutlined, DollarOutlined, AuditOutlined,
  LockOutlined, EyeOutlined, ThunderboltOutlined,
} from '@ant-design/icons';
import { useControls } from '../api/hooks/useControls';
import dayjs from 'dayjs';

const { Title, Text, Paragraph } = Typography;

// CIO-friendly grouping: business risk categories instead of Q-codes
const RISK_CATEGORIES = [
  {
    title: 'Safety & Security',
    icon: <LockOutlined style={{ fontSize: 20, color: '#1890ff' }} />,
    color: '#1890ff',
    description: 'Prevents data breaches, blocks SQL injection, enforces access control',
    controls: [
      { id: 'Q1', name: 'Runaway Prevention', risk: 'Agent loops infinitely, burns budget', dbKeys: ['_LoopGuardControl', 'loop_guard', 'Q1_LoopGuard'] },
      { id: 'Q8', name: 'Data Protection', risk: 'PII leakage, credential exposure', dbKeys: ['_SecurityControl', 'security', 'Q8_Security'] },
      { id: 'Q18', name: 'Data Isolation', risk: 'Cross-plant/BU data access', dbKeys: ['_TenantControl', 'tenant', 'Q18_Tenant'] },
      { id: 'Q20', name: 'Agent Identity', risk: 'Unauthorized agent actions', dbKeys: ['agent_auth', '_AgentAuthControl', 'Q20_AgentAuth'] },
      { id: 'Q23', name: 'Adversarial Defense', risk: 'Prompt injection, jailbreak attacks', dbKeys: ['_OutputScanControl', '_RedTeamControl', 'redteam', 'Q23_RedTeam'] },
      { id: 'Q29', name: 'Injection Firewall', risk: 'Semantic prompt injection in MCP/A2A inputs', dbKeys: ['Q29_InjectionFW', '_InjectionFirewallControl', 'injection_firewall'] },
      { id: 'Q34', name: 'Confidentiality', risk: 'Restricted data leaking to wrong audience', dbKeys: ['Q34_Confidentiality', '_ConfidentialityControl', 'confidentiality'] },
      { id: 'Q25', name: 'PII Scanner', risk: 'Personal data exposure in outputs', dbKeys: ['Q25_PII', 'pii_scanner', '_PIIControl'] },
      { id: 'Q26', name: 'Data Residency', risk: 'Data processed outside permitted region', dbKeys: ['Q26_Residency', 'data_residency', '_ResidencyControl'] },
    ],
  },
  {
    title: 'Cost & Performance',
    icon: <DollarOutlined style={{ fontSize: 20, color: '#52c41a' }} />,
    color: '#52c41a',
    description: 'Controls AI spend, enforces budgets, monitors SLA compliance',
    controls: [
      { id: 'Q11', name: 'Budget Enforcement', risk: 'Uncontrolled API spend', dbKeys: ['_CostControl', 'cost', 'Q11_Cost'] },
      { id: 'Q22', name: 'SLA Compliance', risk: 'Response time breaches', dbKeys: ['sla', '_SLAControl', 'Q22_SLA'] },
      { id: 'Q16', name: 'Service Resilience', risk: 'Downstream service failures cascade', dbKeys: ['_DependencyControl', 'dependency', 'Q16_Dependency'] },
      { id: 'Q10', name: 'Quality Drift', risk: 'AI accuracy degrades silently', dbKeys: ['_DriftControl', 'drift', 'Q10_Drift'] },
      { id: 'Q7', name: 'Decision Quality', risk: 'Poor decisions on high-value queries', dbKeys: ['quality', '_QualityControl', 'Q7_Quality'] },
      { id: 'Q33', name: 'Rate Limiter', risk: 'Agent overwhelms APIs with burst traffic', dbKeys: ['Q33_RateLimiter', '_RateLimiterControl', 'rate_limiter'] },
    ],
  },
  {
    title: 'Compliance & Audit',
    icon: <AuditOutlined style={{ fontSize: 20, color: '#722ed1' }} />,
    color: '#722ed1',
    description: 'EU AI Act readiness, GDPR compliance, full audit trail for regulators',
    controls: [
      { id: 'Q13', name: 'Regulatory Mapping', risk: 'Fails EU AI Act / GDPR audit', dbKeys: ['_ComplianceControl', 'compliance', 'Q13_Compliance'] },
      { id: 'Q4', name: 'Full Traceability', risk: 'Cannot explain AI decision to regulator', dbKeys: ['tracing', '_TracingControl', 'Q4_Tracing'] },
      { id: 'Q15', name: 'Explainability', risk: '"Why did AI say this?" — no answer', dbKeys: ['_ExplainabilityControl', 'explainability', 'Q15_Explainability'] },
      { id: 'Q19', name: 'Consent Management', risk: 'Processing data without user consent', dbKeys: ['consent', '_ConsentControl', 'Q19_Consent'] },
      { id: 'Q14', name: 'Fairness & Bias', risk: 'Biased outputs across demographics', dbKeys: ['fairness', '_FairnessControl', 'Q14_Fairness'] },
      { id: 'Q32', name: 'AI Provenance', risk: 'Cannot prove AI-generated content origin', dbKeys: ['Q32_Provenance', '_ProvenanceControl', 'provenance'] },
      { id: 'Q35', name: 'Data Flow Control', risk: 'Untracked cross-agent PII transfer', dbKeys: ['Q35_DataFlow', '_DataFlowControl', 'data_flow'] },
    ],
  },
  {
    title: 'Governance & Control',
    icon: <SafetyCertificateOutlined style={{ fontSize: 20, color: '#fa8c16' }} />,
    color: '#fa8c16',
    description: 'Human-in-the-loop approvals, policy enforcement, change management',
    controls: [
      { id: 'Q6', name: 'Human Approval', risk: 'Agent takes action without oversight', dbKeys: ['_AutonomyControl', 'autonomy', 'Q6_Autonomy'] },
      { id: 'Q2', name: 'Policy Enforcement', risk: 'Business rules bypassed by AI', dbKeys: ['_PolicyControl', '_PolicyEngineControl', 'policy', 'Q2_Policy'] },
      { id: 'Q3', name: 'Version Control', risk: 'Untested prompt changes in production', dbKeys: ['versioning', '_VersioningControl', '_PromptRegistryControl', 'Q3_Versioning'] },
      { id: 'Q12', name: 'Continuous Learning', risk: 'No feedback loop to improve AI', dbKeys: ['feedback', '_FeedbackControl', 'Q12_Feedback'] },
      { id: 'Q21', name: 'Disaster Recovery', risk: 'AI state lost on failure', dbKeys: ['disaster_recovery', '_DisasterRecoveryControl', 'Q21_DR'] },
      { id: 'Q31', name: 'Memory Governance', risk: 'GDPR violation from retained PII', dbKeys: ['Q31_MemoryGov', '_MemoryGovernanceControl', 'memory_governance'] },
      { id: 'Q30', name: 'Tool Permissions', risk: 'Agent calls unauthorized MCP tools', dbKeys: ['Q30_ToolPerms', '_ToolPermissionControl', 'tool_permissions'] },
    ],
  },
  {
    title: 'Operations',
    icon: <ThunderboltOutlined style={{ fontSize: 20, color: '#13c2c2' }} />,
    color: '#13c2c2',
    description: 'Multi-agent coordination, A/B testing, deterministic execution',
    controls: [
      { id: 'Q24', name: 'Agent Coordination', risk: 'Deadlocks in multi-agent workflows', dbKeys: ['orchestration', '_OrchestratorControl', 'Q24_Orchestration'] },
      { id: 'Q5', name: 'Transaction Safety', risk: 'Partial execution with no rollback', dbKeys: ['saga', '_SagaControl', 'Q5_Saga'] },
      { id: 'Q9', name: 'Predictability', risk: 'Same input gives different outputs', dbKeys: ['determinism', '_DeterminismControl', 'Q9_Determinism'] },
      { id: 'Q17', name: 'A/B Testing', risk: 'No data-driven optimization', dbKeys: ['experiment', '_ExperimentControl', 'Q17_Experiment'] },
      { id: 'Q28', name: 'Hallucination Guard', risk: 'Fabricated facts in AI outputs', dbKeys: ['Q28_Hallucination', '_HallucinationGuardControl', 'hallucination_guard'] },
      { id: 'Q27', name: 'Incident Escalation', risk: 'Critical incidents without proper response', dbKeys: ['Q27_Incident', 'incident', '_IncidentControl'] },
    ],
  },
];

export default function Controls() {
  const { data: controls } = useControls();
  const [selectedCategory, setSelectedCategory] = useState<typeof RISK_CATEGORIES[0] | null>(null);
  const [drillFilter, setDrillFilter] = useState<'warning' | 'inactive' | null>(null);

  const getStatus = (dbKeys: string[]) => {
    const match = controls?.find(c => dbKeys.includes(c.control_name));
    return match?.status || 'inactive';
  };

  const getDetails = (dbKeys: string[]) => {
    const match = controls?.find(c => dbKeys.includes(c.control_name));
    return (match?.details || {}) as Record<string, unknown>;
  };

  // Summary stats
  const totalActive = RISK_CATEGORIES.flatMap(cat => cat.controls).filter(c => getStatus(c.dbKeys) === 'active').length;
  const totalWarning = RISK_CATEGORIES.flatMap(cat => cat.controls).filter(c => getStatus(c.dbKeys) === 'warning').length;
  const totalControls = RISK_CATEGORIES.flatMap(cat => cat.controls).length;
  const totalInactive = totalControls - totalActive - totalWarning;

  return (
    <>
      <Title level={3}>AI Governance Controls</Title>
      <Paragraph type="secondary">
        35 enterprise controls protecting your AI agents. Green = active and healthy. Yellow = needs attention. Grey = not yet configured.
      </Paragraph>

      {/* Executive Summary */}
      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col span={6}>
          <Card>
            <Statistic title="Overall Health" value={Math.round((totalActive / totalControls) * 100)} suffix="%" valueStyle={{ color: totalActive > 25 ? '#52c41a' : '#faad14' }} />
            <Progress percent={Math.round((totalActive / totalControls) * 100)} showInfo={false} strokeColor="#52c41a" />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Active Controls" value={totalActive} suffix={`/ ${totalControls}`} prefix={<CheckCircleOutlined />} valueStyle={{ color: '#52c41a' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card hoverable onClick={() => totalWarning > 0 && setDrillFilter('warning')} style={{ cursor: totalWarning > 0 ? 'pointer' : 'default' }}>
            <Statistic title="Needs Attention" value={totalWarning} prefix={<WarningOutlined />} valueStyle={{ color: totalWarning > 0 ? '#faad14' : '#52c41a' }} />
            {totalWarning > 0 && <Text type="secondary" style={{ fontSize: 11 }}>Click to see affected agents</Text>}
          </Card>
        </Col>
        <Col span={6}>
          <Card hoverable onClick={() => totalInactive > 0 && setDrillFilter('inactive')} style={{ cursor: totalInactive > 0 ? 'pointer' : 'default' }}>
            <Statistic title="Not Configured" value={totalInactive} prefix={<CloseCircleOutlined />} valueStyle={{ color: totalInactive > 5 ? '#ff4d4f' : '#d9d9d9' }} />
            {totalInactive > 0 && <Text type="secondary" style={{ fontSize: 11 }}>Click to see what's missing</Text>}
          </Card>
        </Col>
      </Row>

      {/* Risk Categories */}
      <Row gutter={[16, 16]}>
        {RISK_CATEGORIES.map((category) => {
          const active = category.controls.filter(c => getStatus(c.dbKeys) === 'active').length;
          const warning = category.controls.filter(c => getStatus(c.dbKeys) === 'warning').length;
          const total = category.controls.length;

          return (
            <Col xs={24} md={12} lg={8} key={category.title}>
              <Card
                hoverable
                onClick={() => setSelectedCategory(category)}
                title={
                  <span>
                    {category.icon}
                    <span style={{ marginLeft: 8 }}>{category.title}</span>
                  </span>
                }
                extra={
                  <Tag color={active === total ? 'success' : warning > 0 ? 'warning' : 'default'}>
                    {active}/{total} active
                  </Tag>
                }
                style={{ borderTop: `3px solid ${category.color}` }}
              >
                <Paragraph type="secondary" style={{ fontSize: 13, marginBottom: 12 }}>
                  {category.description}
                </Paragraph>
                {category.controls.map((ctrl) => {
                  const status = getStatus(ctrl.dbKeys);
                  return (
                    <div key={ctrl.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '6px 0', borderBottom: '1px solid #f5f5f5' }}>
                      <div>
                        <Text strong style={{ fontSize: 13 }}>{ctrl.name}</Text>
                        <br />
                        <Text type="secondary" style={{ fontSize: 11 }}>{ctrl.risk}</Text>
                      </div>
                      <Tag color={status === 'active' ? 'green' : status === 'warning' ? 'gold' : 'default'} style={{ marginLeft: 8 }}>
                        {status === 'active' ? 'Protected' : status === 'warning' ? 'Warning' : 'Off'}
                      </Tag>
                    </div>
                  );
                })}
              </Card>
            </Col>
          );
        })}
      </Row>

      {/* Category Detail Modal */}
      <Modal
        title={selectedCategory ? (
          <span>{selectedCategory.icon} <span style={{ marginLeft: 8 }}>{selectedCategory.title}</span></span>
        ) : ''}
        open={!!selectedCategory}
        onCancel={() => setSelectedCategory(null)}
        footer={null}
        width={800}
      >
        {selectedCategory && (
          <>
            <Alert
              message={selectedCategory.description}
              type="info"
              showIcon
              style={{ marginBottom: 16 }}
            />
            <Table
              columns={[
                { title: 'Control', key: 'name', render: (_, r) => (
                  <div>
                    <Text strong>{r.name}</Text>
                    <br /><Text type="secondary" style={{ fontSize: 11 }}>{r.id} — {r.risk}</Text>
                  </div>
                )},
                { title: 'Status', key: 'status', width: 100, render: (_, r) => {
                  const s = getStatus(r.dbKeys);
                  return <Tag color={s === 'active' ? 'green' : s === 'warning' ? 'gold' : 'default'}>{s === 'active' ? 'Protected' : s === 'warning' ? 'Warning' : 'Off'}</Tag>;
                }},
                { title: 'Details', key: 'details', render: (_, r) => {
                  const d = getDetails(r.dbKeys);
                  const entries = Object.entries(d).filter(([k]) => k !== 'violations');
                  if (entries.length === 0) return <Text type="secondary">—</Text>;
                  return entries.map(([k, v]) => (
                    <Tag key={k} style={{ marginBottom: 2 }}>
                      {k.replace(/_/g, ' ')}: {typeof v === 'number' ? (v < 1 && v > 0 ? `${(v * 100).toFixed(0)}%` : v.toFixed(1)) : String(v)}
                    </Tag>
                  ));
                }},
                { title: 'Last Check', key: 'time', width: 140, render: (_, r) => {
                  const match = controls?.find(c => r.dbKeys.includes(c.control_name));
                  return match?.updated_at ? dayjs(match.updated_at).format('MMM DD, HH:mm') : '—';
                }},
              ]}
              dataSource={selectedCategory.controls}
              rowKey="id"
              pagination={false}
              size="middle"
            />
          </>
        )}
      </Modal>

      {/* Drill-down Modal for Warning / Not Configured */}
      <Modal
        title={drillFilter === 'warning' ? (
          <span><WarningOutlined style={{ color: '#faad14', marginRight: 8 }} />Controls Needing Attention</span>
        ) : (
          <span><CloseCircleOutlined style={{ color: '#ff4d4f', marginRight: 8 }} />Controls Not Yet Configured</span>
        )}
        open={!!drillFilter}
        onCancel={() => setDrillFilter(null)}
        footer={null}
        width={850}
      >
        {drillFilter && (() => {
          const allControls = RISK_CATEGORIES.flatMap(cat =>
            cat.controls.map(c => ({ ...c, category: cat.title }))
          );
          const filtered = allControls.filter(c => getStatus(c.dbKeys) === (drillFilter === 'warning' ? 'warning' : 'inactive'));

          return (
            <>
              <Alert
                message={drillFilter === 'warning'
                  ? `${filtered.length} control(s) are in warning state — review the affected agents and take action.`
                  : `${filtered.length} control(s) are not yet active — configure them to improve your governance posture.`
                }
                type={drillFilter === 'warning' ? 'warning' : 'info'}
                showIcon
                style={{ marginBottom: 16 }}
              />
              <Table
                columns={[
                  { title: 'Control', key: 'name', render: (_, r) => (
                    <div>
                      <Text strong>{r.name}</Text>
                      <Tag style={{ marginLeft: 8 }}>{r.category}</Tag>
                      <br /><Text type="secondary" style={{ fontSize: 11 }}>{r.risk}</Text>
                    </div>
                  )},
                  { title: 'Affected Agents', key: 'agents', render: (_, r) => {
                    const matching = controls?.filter(c => r.dbKeys.includes(c.control_name)) || [];
                    if (matching.length === 0) return <Text type="secondary">No agents reporting</Text>;
                    return matching.map(m => (
                      <Tag key={m.id} color={m.status === 'warning' ? 'gold' : 'default'} style={{ marginBottom: 2 }}>
                        {m.agent_id.replace('agent_', '').substring(0, 20)}
                      </Tag>
                    ));
                  }},
                  { title: 'Action', key: 'action', width: 200, render: (_, r) => {
                    if (drillFilter === 'warning') {
                      return <Text type="secondary" style={{ fontSize: 12 }}>Review agent config or check logs</Text>;
                    }
                    return <Text type="secondary" style={{ fontSize: 12 }}>Enable in agent govern() call</Text>;
                  }},
                ]}
                dataSource={filtered}
                rowKey="id"
                pagination={false}
                size="middle"
              />
            </>
          );
        })()}
      </Modal>
    </>
  );
}
