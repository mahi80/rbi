import { useState } from 'react';
import { Typography, Card, Row, Col, Progress, Table, Tag, Spin, Collapse, Select, Input, Button, message } from 'antd';
import {
  SafetyCertificateOutlined,
  GlobalOutlined,
  AuditOutlined,
  BankOutlined,
  FlagOutlined,
  CrownOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  ExclamationCircleOutlined,
  MinusCircleOutlined,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useCompliance } from '../api/hooks/useCompliance';
import { useControls } from '../api/hooks/useControls';
import api from '../api/client';

interface RBIChecklistItem {
  id: string | null;
  recommendation: string;
  title: string;
  description: string;
  status: string;
  evidence_text: string;
  evidence_url: string;
  owner: string;
  reviewed_by: string;
  reviewed_at: string | null;
  updated_at: string | null;
}

interface RBIChecklistData {
  checklist: RBIChecklistItem[];
  summary: Record<string, { total: number; compliant: number; in_progress: number; not_started: number; non_compliant: number }>;
  total: number;
}

const CONTROL_FRAMEWORK_MAP: Record<string, { name: string; eu_ai_act: boolean; gdpr: boolean; owasp: boolean; rbi_free_ai: boolean; nist_ai_rmf: boolean; uk_ai: boolean }> = {
  Q1:  { name: 'Loop Guard',        eu_ai_act: true,  gdpr: false, owasp: true,  rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q2:  { name: 'Policy Engine',     eu_ai_act: false, gdpr: false, owasp: true,  rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: false },
  Q3:  { name: 'Versioning',        eu_ai_act: true,  gdpr: false, owasp: false, rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q4:  { name: 'Tracing',           eu_ai_act: true,  gdpr: true,  owasp: false, rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q5:  { name: 'Saga Pattern',      eu_ai_act: true,  gdpr: false, owasp: false, rbi_free_ai: false, nist_ai_rmf: true,  uk_ai: false },
  Q6:  { name: 'Autonomy Tiers',    eu_ai_act: true,  gdpr: true,  owasp: true,  rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q7:  { name: 'Decision Quality',  eu_ai_act: true,  gdpr: false, owasp: true,  rbi_free_ai: true,  nist_ai_rmf: false, uk_ai: true  },
  Q8:  { name: 'Data Security',     eu_ai_act: true,  gdpr: true,  owasp: true,  rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q9:  { name: 'Determinism',       eu_ai_act: false, gdpr: false, owasp: true,  rbi_free_ai: false, nist_ai_rmf: false, uk_ai: false },
  Q10: { name: 'Drift Detection',   eu_ai_act: true,  gdpr: false, owasp: false, rbi_free_ai: true,  nist_ai_rmf: false, uk_ai: false },
  Q11: { name: 'Cost Optimization', eu_ai_act: false, gdpr: false, owasp: false, rbi_free_ai: false, nist_ai_rmf: false, uk_ai: false },
  Q12: { name: 'Human Feedback',    eu_ai_act: true,  gdpr: false, owasp: false, rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q13: { name: 'Compliance',        eu_ai_act: true,  gdpr: true,  owasp: false, rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q14: { name: 'Fairness',          eu_ai_act: true,  gdpr: false, owasp: false, rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q15: { name: 'Explainability',    eu_ai_act: true,  gdpr: true,  owasp: true,  rbi_free_ai: true,  nist_ai_rmf: false, uk_ai: true  },
  Q16: { name: 'Dependency Mgmt',   eu_ai_act: true,  gdpr: false, owasp: true,  rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: false },
  Q17: { name: 'A/B Testing',       eu_ai_act: false, gdpr: false, owasp: false, rbi_free_ai: false, nist_ai_rmf: false, uk_ai: false },
  Q18: { name: 'Multi-Tenancy',     eu_ai_act: true,  gdpr: true,  owasp: false, rbi_free_ai: true,  nist_ai_rmf: false, uk_ai: false },
  Q19: { name: 'User Consent',      eu_ai_act: true,  gdpr: true,  owasp: false, rbi_free_ai: true,  nist_ai_rmf: false, uk_ai: true  },
  Q20: { name: 'Agent Auth',        eu_ai_act: false, gdpr: true,  owasp: true,  rbi_free_ai: false, nist_ai_rmf: false, uk_ai: false },
  Q21: { name: 'Disaster Recovery', eu_ai_act: false, gdpr: false, owasp: false, rbi_free_ai: false, nist_ai_rmf: false, uk_ai: false },
  Q22: { name: 'SLA Monitor',       eu_ai_act: false, gdpr: false, owasp: false, rbi_free_ai: false, nist_ai_rmf: false, uk_ai: false },
  Q23: { name: 'Red Team',          eu_ai_act: true,  gdpr: false, owasp: true,  rbi_free_ai: true,  nist_ai_rmf: true,  uk_ai: true  },
  Q24: { name: 'Orchestration',     eu_ai_act: false, gdpr: false, owasp: false, rbi_free_ai: true,  nist_ai_rmf: false, uk_ai: false },
};

const REC_NAMES: Record<string, string> = {
  '16': 'Rec 16 — AI System Governance',
  '17': 'Rec 17 — Product Approval',
  '18': 'Rec 18 — Consumer Protection',
  '19': 'Rec 19 — Cybersecurity',
  '21': 'Rec 21 — BCP for AI',
  '22': 'Rec 22 — Incident Reporting',
  '23': 'Rec 23 — AI Inventory',
  '24': 'Rec 24 — AI Audit',
  '25': 'Rec 25 — Disclosures',
};

const STATUS_OPTIONS = [
  { value: 'not_started', label: 'Not Started' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'compliant', label: 'Compliant' },
  { value: 'non_compliant', label: 'Non-Compliant' },
];

function scoreColor(score: number): string {
  if (score >= 80) return '#389e0d';
  if (score >= 50) return '#d48806';
  return '#cf1322';
}

export default function Compliance() {
  const queryClient = useQueryClient();
  const { data: complianceData, isLoading: compLoading } = useCompliance();
  const { data: controls, isLoading: ctrlLoading } = useControls();
  const { data: rbiData, isLoading: rbiLoading } = useQuery<RBIChecklistData>({
    queryKey: ['rbi-checklist'],
    queryFn: () => api.get('/api/compliance/rbi/checklist').then(r => r.data),
    refetchInterval: 60000,
  });

  const updateMutation = useMutation({
    mutationFn: ({ rec, body }: { rec: string; body: Record<string, string> }) =>
      api.put(`/api/compliance/rbi/checklist/${rec}`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['rbi-checklist'] });
      message.success('Updated');
    },
  });

  const [editingEvidence, setEditingEvidence] = useState<Record<string, string>>({});

  if (compLoading || ctrlLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const frameworks = complianceData?.frameworks || {};
  const euScore = frameworks['EU_AI_ACT']?.score || 0;
  const gdprScore = frameworks['GDPR']?.score || 0;
  const owaspScore = frameworks['OWASP_LLM_TOP_10']?.score || 0;
  const rbiScore = frameworks['RBI_FREE_AI']?.score || 0;
  const nistScore = frameworks['NIST_AI_RMF']?.score || 0;
  const ukScore = frameworks['UK_AI_FRAMEWORK']?.score || 0;

  const controlStatusMap: Record<string, string> = {};
  (controls || []).forEach(c => {
    const key = c.control_name?.replace(/\s.*/, '');
    if (key) controlStatusMap[key] = c.status;
  });

  const controlRows = Object.entries(CONTROL_FRAMEWORK_MAP).map(([id, info]) => ({
    key: id, id, name: info.name,
    eu_ai_act: info.eu_ai_act, gdpr: info.gdpr, owasp: info.owasp,
    rbi_free_ai: info.rbi_free_ai, nist_ai_rmf: info.nist_ai_rmf, uk_ai: info.uk_ai,
    status: controlStatusMap[id] || 'inactive',
  }));

  const controlColumns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 55, render: (id: string) => <Tag>{id}</Tag> },
    { title: 'Control', dataIndex: 'name', key: 'name', width: 130 },
    { title: 'EU AI Act', dataIndex: 'eu_ai_act', key: 'eu', width: 80,
      render: (v: boolean) => v ? <Tag color="blue">Yes</Tag> : <Tag>-</Tag> },
    { title: 'GDPR', dataIndex: 'gdpr', key: 'gdpr', width: 70,
      render: (v: boolean) => v ? <Tag color="green">Yes</Tag> : <Tag>-</Tag> },
    { title: 'OWASP', dataIndex: 'owasp', key: 'owasp', width: 75,
      render: (v: boolean) => v ? <Tag color="orange">Yes</Tag> : <Tag>-</Tag> },
    { title: 'RBI', dataIndex: 'rbi_free_ai', key: 'rbi', width: 65,
      render: (v: boolean) => v ? <Tag color="purple">Yes</Tag> : <Tag>-</Tag> },
    { title: 'NIST', dataIndex: 'nist_ai_rmf', key: 'nist', width: 65,
      render: (v: boolean) => v ? <Tag color="red">Yes</Tag> : <Tag>-</Tag> },
    { title: 'UK', dataIndex: 'uk_ai', key: 'uk', width: 60,
      render: (v: boolean) => v ? <Tag color="cyan">Yes</Tag> : <Tag>-</Tag> },
    { title: 'Status', dataIndex: 'status', key: 'status', width: 80,
      render: (s: string) => <Tag color={s === 'active' ? 'green' : s === 'warning' ? 'orange' : 'default'}>{s}</Tag> },
  ];

  // Group RBI checklist items by recommendation
  const rbiChecklist = rbiData?.checklist || [];
  const rbiSummary = rbiData?.summary || {};
  const grouped: Record<string, RBIChecklistItem[]> = {};
  rbiChecklist.forEach(item => {
    const rec = item.recommendation.split('.')[0];
    if (!grouped[rec]) grouped[rec] = [];
    grouped[rec].push(item);
  });

  const totalItems = rbiChecklist.length;
  const compliantItems = rbiChecklist.filter(i => i.status === 'compliant').length;
  const rbiChecklistScore = totalItems > 0 ? Math.round(compliantItems / totalItems * 100) : 0;

  const collapseItems = Object.entries(grouped).map(([rec, items]) => {
    const stats = rbiSummary[rec] || { total: items.length, compliant: 0, in_progress: 0, not_started: 0, non_compliant: 0 };
    const pct = stats.total > 0 ? Math.round(stats.compliant / stats.total * 100) : 0;

    return {
      key: rec,
      label: (
        <span>
          <strong>{REC_NAMES[rec] || `Rec ${rec}`}</strong>
          <Tag color={pct >= 80 ? 'green' : pct >= 50 ? 'orange' : 'red'} style={{ marginLeft: 12 }}>
            {stats.compliant}/{stats.total} ({pct}%)
          </Tag>
        </span>
      ),
      children: (
        <Table
          dataSource={items}
          rowKey="recommendation"
          size="small"
          pagination={false}
          columns={[
            { title: 'Sub-Control', dataIndex: 'recommendation', key: 'rec', width: 80,
              render: (v: string) => <Tag>{v}</Tag> },
            { title: 'Title', dataIndex: 'title', key: 'title', width: 200 },
            { title: 'Status', dataIndex: 'status', key: 'status', width: 150,
              render: (status: string, record: RBIChecklistItem) => (
                <Select
                  value={status}
                  size="small"
                  style={{ width: 140 }}
                  options={STATUS_OPTIONS}
                  onChange={(val) => updateMutation.mutate({ rec: record.recommendation, body: { status: val } })}
                />
              ),
            },
            { title: 'Evidence', dataIndex: 'evidence_text', key: 'evidence', width: 250,
              render: (text: string, record: RBIChecklistItem) => (
                <Input.Search
                  size="small"
                  placeholder="Add evidence..."
                  defaultValue={text}
                  enterButton="Save"
                  onChange={(e) => setEditingEvidence(prev => ({ ...prev, [record.recommendation]: e.target.value }))}
                  onSearch={(val) => updateMutation.mutate({ rec: record.recommendation, body: { evidence_text: val || editingEvidence[record.recommendation] || '' } })}
                />
              ),
            },
            { title: 'Owner', dataIndex: 'owner', key: 'owner', width: 120,
              render: (owner: string, record: RBIChecklistItem) => (
                <Input
                  size="small"
                  placeholder="Assign..."
                  defaultValue={owner}
                  onBlur={(e) => {
                    if (e.target.value !== owner) {
                      updateMutation.mutate({ rec: record.recommendation, body: { owner: e.target.value } });
                    }
                  }}
                />
              ),
            },
          ]}
        />
      ),
    };
  });

  return (
    <>
      <Typography.Title level={3}>Compliance</Typography.Title>

      {/* Row 1: EU, GDPR, OWASP */}
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}>
          <Card style={{ textAlign: 'center' }}>
            <SafetyCertificateOutlined style={{ fontSize: 22, color: '#1677ff', marginBottom: 6 }} />
            <Typography.Title level={5} style={{ marginBottom: 12 }}>EU AI Act</Typography.Title>
            <Progress type="circle" percent={Math.round(euScore)} strokeColor={scoreColor(euScore)} size={90} />
          </Card>
        </Col>
        <Col span={8}>
          <Card style={{ textAlign: 'center' }}>
            <GlobalOutlined style={{ fontSize: 22, color: '#389e0d', marginBottom: 6 }} />
            <Typography.Title level={5} style={{ marginBottom: 12 }}>GDPR</Typography.Title>
            <Progress type="circle" percent={Math.round(gdprScore)} strokeColor={scoreColor(gdprScore)} size={90} />
          </Card>
        </Col>
        <Col span={8}>
          <Card style={{ textAlign: 'center' }}>
            <AuditOutlined style={{ fontSize: 22, color: '#d48806', marginBottom: 6 }} />
            <Typography.Title level={5} style={{ marginBottom: 12 }}>OWASP LLM Top 10</Typography.Title>
            <Progress type="circle" percent={Math.round(owaspScore)} strokeColor={scoreColor(owaspScore)} size={90} />
          </Card>
        </Col>
      </Row>

      {/* Row 2: RBI, NIST, UK */}
      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col span={8}>
          <Card style={{ textAlign: 'center' }}>
            <BankOutlined style={{ fontSize: 22, color: '#722ed1', marginBottom: 6 }} />
            <Typography.Title level={5} style={{ marginBottom: 12 }}>RBI FREE-AI</Typography.Title>
            <Progress type="circle" percent={Math.round(rbiScore)} strokeColor={scoreColor(rbiScore)} size={90} />
          </Card>
        </Col>
        <Col span={8}>
          <Card style={{ textAlign: 'center' }}>
            <FlagOutlined style={{ fontSize: 22, color: '#cf1322', marginBottom: 6 }} />
            <Typography.Title level={5} style={{ marginBottom: 12 }}>US NIST AI RMF</Typography.Title>
            <Progress type="circle" percent={Math.round(nistScore)} strokeColor={scoreColor(nistScore)} size={90} />
          </Card>
        </Col>
        <Col span={8}>
          <Card style={{ textAlign: 'center' }}>
            <CrownOutlined style={{ fontSize: 22, color: '#08979c', marginBottom: 6 }} />
            <Typography.Title level={5} style={{ marginBottom: 12 }}>UK AI Framework</Typography.Title>
            <Progress type="circle" percent={Math.round(ukScore)} strokeColor={scoreColor(ukScore)} size={90} />
          </Card>
        </Col>
      </Row>

      <Card title="Control-to-Framework Mapping (24 Controls)" style={{ marginBottom: 24 }}>
        <Table
          dataSource={controlRows}
          columns={controlColumns}
          rowKey="key"
          size="small"
          pagination={false}
          scroll={{ x: 800 }}
        />
      </Card>

      <Card
        title={
          <span>
            <BankOutlined style={{ marginRight: 8, color: '#722ed1' }} />
            RBI FREE-AI Compliance Checklist ({compliantItems}/{totalItems} — {rbiChecklistScore}%)
          </span>
        }
        extra={
          <Button size="small" onClick={() => window.open('/api/compliance/rbi/checklist/export', '_blank')}>
            Export for Auditors
          </Button>
        }
      >
        {rbiLoading ? (
          <Spin style={{ display: 'block', margin: '40px auto' }} />
        ) : (
          <>
            <Row gutter={8} style={{ marginBottom: 16 }}>
              {Object.entries(rbiSummary).map(([rec, stats]) => {
                const pct = stats.total > 0 ? Math.round(stats.compliant / stats.total * 100) : 0;
                return (
                  <Col key={rec} span={Math.floor(24 / Object.keys(rbiSummary).length)}>
                    <div style={{ textAlign: 'center', padding: '4px 0' }}>
                      <Progress type="circle" percent={pct} size={50} strokeColor={scoreColor(pct)} format={() => `${pct}%`} />
                      <div style={{ fontSize: 11, marginTop: 4 }}>Rec {rec}</div>
                    </div>
                  </Col>
                );
              })}
            </Row>
            <Collapse items={collapseItems} />
          </>
        )}
      </Card>
    </>
  );
}
