import { useState } from 'react';
import {
  Card,
  Row,
  Col,
  Statistic,
  Table,
  Tag,
  Button,
  Modal,
  Form,
  Checkbox,
  Switch,
  Input,
  Space,
  Tooltip,
  message,
  Empty,
  Progress,
  Drawer,
} from 'antd';
import {
  SafetyCertificateOutlined,
  AuditOutlined,
  WarningOutlined,
  ExperimentOutlined,
  DownloadOutlined,
  HistoryOutlined,
} from '@ant-design/icons';
import {
  useEuAiActArticles,
  useEuAiActSummary,
  useEuAiActAgents,
  useClassifyAgent,
  useAssessAgent,
  downloadCompliancePack,
  usePackHistory,
  type EuAiActAgentRow,
  type ClassifyAnswers,
  type EuAiActPackExport,
} from '../api/hooks/useEuAiAct';

const TIER_COLOR: Record<string, string> = {
  prohibited: 'red',
  high_risk: 'volcano',
  limited_risk: 'gold',
  minimal_risk: 'green',
  gpai_provider: 'purple',
  unclassified: 'default',
};

function tierColor(tier: string | null): string {
  return TIER_COLOR[tier ?? 'unclassified'] ?? 'default';
}

export default function EuAiAct() {
  const articles = useEuAiActArticles();
  const summary = useEuAiActSummary();
  const agents = useEuAiActAgents();
  const classify = useClassifyAgent();
  const assess = useAssessAgent();

  const [classifyOpen, setClassifyOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [packDownloading, setPackDownloading] = useState<string | null>(null);
  const [activeAgent, setActiveAgent] = useState<EuAiActAgentRow | null>(null);
  const [historyAgent, setHistoryAgent] = useState<EuAiActAgentRow | null>(null);
  const [form] = Form.useForm<ClassifyAnswers>();
  const history = usePackHistory(historyAgent?.agent_id);

  const openClassify = (agent: EuAiActAgentRow) => {
    setActiveAgent(agent);
    form.resetFields();
    setClassifyOpen(true);
  };

  const submitClassify = async () => {
    if (!activeAgent) return;
    const values = await form.validateFields();
    try {
      const result = await classify.mutateAsync({
        agentId: activeAgent.agent_id,
        answers: values,
      });
      message.success(
        `${activeAgent.agent_code} classified as ${result.classification.tier}`,
      );
      setClassifyOpen(false);
    } catch (e: unknown) {
      message.error('Classification failed');
    }
  };

  const onAssess = async (agent: EuAiActAgentRow) => {
    try {
      const result = await assess.mutateAsync({ agentId: agent.agent_id });
      message.success(
        `Assessed ${agent.agent_code}: ${(
          result.scorecard.overall_score * 100
        ).toFixed(0)}% (${result.scorecard.fully_satisfied_count}/${
          result.scorecard.applicable_count
        } articles satisfied)`,
      );
    } catch {
      message.error('Assessment failed');
    }
  };

  const onDownloadPack = async (agent: EuAiActAgentRow) => {
    setPackDownloading(agent.agent_id);
    try {
      const r = await downloadCompliancePack(agent.agent_id);
      message.success(
        `Pack downloaded — ${r.filename} (${(r.size / 1024).toFixed(1)} KB)`,
      );
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Pack generation failed';
      message.error(msg);
    } finally {
      setPackDownloading(null);
    }
  };

  const openHistory = (agent: EuAiActAgentRow) => {
    setHistoryAgent(agent);
    setHistoryOpen(true);
  };

  const totalAgents = summary.data?.total_agents ?? 0;
  const highRiskTotal = summary.data?.high_risk_total ?? 0;
  const highRiskReady = summary.data?.high_risk_audit_ready ?? 0;
  const avgScore = summary.data?.average_score;

  const columns = [
    {
      title: 'Agent',
      dataIndex: 'agent_code',
      key: 'agent_code',
      render: (code: string, row: EuAiActAgentRow) => (
        <Space direction="vertical" size={0}>
          <strong>{code}</strong>
          <span style={{ fontSize: 12, opacity: 0.65 }}>
            {row.name} · {row.bu}
          </span>
        </Space>
      ),
    },
    {
      title: 'EU AI Act tier',
      dataIndex: 'tier_label',
      key: 'tier_label',
      render: (label: string, row: EuAiActAgentRow) => (
        <Tag color={tierColor(row.tier)}>{label}</Tag>
      ),
      filters: [
        { text: 'Prohibited', value: 'prohibited' },
        { text: 'High-risk', value: 'high_risk' },
        { text: 'Limited risk', value: 'limited_risk' },
        { text: 'Minimal risk', value: 'minimal_risk' },
        { text: 'GPAI provider', value: 'gpai_provider' },
        { text: 'Unclassified', value: '' },
      ],
      onFilter: (value: unknown, row: EuAiActAgentRow) =>
        (row.tier ?? '') === (value as string),
    },
    {
      title: 'Coverage',
      dataIndex: 'overall_score',
      key: 'overall_score',
      render: (score: number | null) =>
        score == null ? (
          <span style={{ opacity: 0.5 }}>—</span>
        ) : (
          <Progress
            percent={Math.round(score * 100)}
            size="small"
            status={score >= 0.85 ? 'success' : score >= 0.6 ? 'normal' : 'exception'}
          />
        ),
      sorter: (a: EuAiActAgentRow, b: EuAiActAgentRow) =>
        (a.overall_score ?? -1) - (b.overall_score ?? -1),
    },
    {
      title: 'Articles satisfied',
      key: 'satisfied',
      render: (_: unknown, row: EuAiActAgentRow) =>
        row.applicable_count == null
          ? '—'
          : `${row.fully_satisfied_count}/${row.applicable_count}`,
    },
    {
      title: 'Last assessed',
      dataIndex: 'last_assessed_at',
      key: 'last_assessed_at',
      render: (ts: string | null) =>
        ts ? new Date(ts).toLocaleString() : <span style={{ opacity: 0.5 }}>never</span>,
    },
    {
      title: 'Actions',
      key: 'actions',
      render: (_: unknown, row: EuAiActAgentRow) => (
        <Space wrap>
          <Button size="small" onClick={() => openClassify(row)}>
            {row.tier ? 'Re-classify' : 'Classify'}
          </Button>
          <Button
            size="small"
            disabled={!row.tier}
            onClick={() => onAssess(row)}
          >
            Assess
          </Button>
          <Tooltip
            title={
              !row.tier
                ? 'Classify the agent before generating a pack'
                : 'Generate the EU AI Act compliance zip — articles map, evidence, audit log CSV'
            }
          >
            <Button
              size="small"
              type="primary"
              icon={<DownloadOutlined />}
              disabled={!row.tier}
              loading={packDownloading === row.agent_id}
              onClick={() => onDownloadPack(row)}
            >
              Pack
            </Button>
          </Tooltip>
          <Tooltip title="Show pack export history (Article 12 audit trail)">
            <Button
              size="small"
              icon={<HistoryOutlined />}
              onClick={() => openHistory(row)}
            />
          </Tooltip>
        </Space>
      ),
    },
  ];

  return (
    <div style={{ padding: 24 }}>
      <Card
        title={
          <Space>
            <SafetyCertificateOutlined />
            <strong>EU AI Act Compliance Pack</strong>
          </Space>
        }
        extra={
          <Tooltip title="Classify each agent against EU AI Act risk tiers, then run an assessment to see article coverage. Sprint 2 will add zip-pack generation for notified bodies.">
            <Tag color="blue">Sprint 1 — classification + scorecard</Tag>
          </Tooltip>
        }
        style={{ marginBottom: 24 }}
      >
        <Row gutter={16}>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title="Total agents"
              value={totalAgents}
              prefix={<AuditOutlined />}
            />
          </Col>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title="High-risk agents"
              value={highRiskTotal}
              valueStyle={{ color: '#fa541c' }}
              prefix={<WarningOutlined />}
            />
          </Col>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title="High-risk audit-ready (≥85%)"
              value={highRiskReady}
              suffix={highRiskTotal > 0 ? `/ ${highRiskTotal}` : undefined}
              valueStyle={{
                color: highRiskTotal > 0 && highRiskReady === highRiskTotal ? '#52c41a' : undefined,
              }}
            />
          </Col>
          <Col xs={24} sm={12} md={6}>
            <Statistic
              title="Average coverage"
              value={avgScore == null ? '—' : `${Math.round(avgScore * 100)}%`}
              prefix={<ExperimentOutlined />}
            />
          </Col>
        </Row>
      </Card>

      <Card title="Agents — classification & coverage">
        {agents.data?.agents?.length ? (
          <Table
            rowKey="agent_id"
            dataSource={agents.data.agents}
            columns={columns}
            pagination={{ pageSize: 20 }}
            loading={agents.isLoading}
          />
        ) : (
          <Empty
            description="No agents registered yet"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
          />
        )}
      </Card>

      <Modal
        title={
          activeAgent
            ? `Classify ${activeAgent.agent_code} under EU AI Act`
            : 'Classify agent'
        }
        open={classifyOpen}
        onOk={submitClassify}
        onCancel={() => setClassifyOpen(false)}
        confirmLoading={classify.isPending}
        width={720}
        okText="Classify"
      >
        <p style={{ color: '#666', marginTop: 0 }}>
          Answer honestly. The wizard derives a risk tier from the EU AI Act
          framework (Articles 5, 6, 50, 53/55) and persists the rationale on
          the agent for audit trail.
        </p>

        <Form form={form} layout="vertical" initialValues={{ claims_exemption: false }}>
          <Form.Item
            label="Article 5 — Prohibited uses (BLOCKING — cannot be placed on EU market if any apply)"
            name="prohibited_uses"
            tooltip="Real-time biometric ID, social scoring, emotion recognition in workplace, predictive policing, untargeted facial scraping, etc."
          >
            <Checkbox.Group
              options={
                articles.data?.prohibited_use_cases.map((p) => ({
                  label: p.title,
                  value: p.id,
                })) ?? []
              }
            />
          </Form.Item>

          <Form.Item
            label="Annex III — High-risk use cases (Article 6)"
            name="annex_iii_categories"
            tooltip="If any apply, the agent is classified high-risk and must satisfy Articles 9-15, 17, 43, 72, 73."
          >
            <Checkbox.Group
              options={
                articles.data?.annex_iii_categories.map((c) => ({
                  label: c.title,
                  value: c.id,
                })) ?? []
              }
            />
          </Form.Item>

          <Form.Item
            label="Article 6(3) exemption claimed?"
            name="claims_exemption"
            valuePropName="checked"
            tooltip="Narrow procedural / preparatory tasks may exempt from high-risk classification. Document rationale below if claiming."
          >
            <Switch />
          </Form.Item>

          <Form.Item
            label="Exemption rationale (required if claiming)"
            name="exemption_rationale"
          >
            <Input.TextArea rows={2} placeholder="e.g., This agent only formats data; final decision is made by a human credit officer." />
          </Form.Item>

          <Form.Item
            label="Generative or chatbot agent? (Article 50 — limited risk transparency)"
            name="is_chatbot_or_generative"
            valuePropName="checked"
          >
            <Switch />
          </Form.Item>

          <Form.Item
            label="GPAI provider? (Article 53/55 — separate obligations)"
            name="is_gpai_provider"
            valuePropName="checked"
            tooltip="Are you a foundation-model PROVIDER (you train/distribute the model)? Not a deployer (you use someone else's model)."
          >
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      <Drawer
        title={
          historyAgent
            ? `Pack export history — ${historyAgent.agent_code}`
            : 'Pack export history'
        }
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        width={680}
      >
        <p style={{ color: '#666', marginTop: 0 }}>
          Every generation of the EU AI Act compliance pack is logged here for
          Article 12 record-keeping. Auditors expect this trail to exist
          alongside the packs themselves.
        </p>
        <Table<EuAiActPackExport>
          rowKey="id"
          dataSource={history.data?.exports ?? []}
          loading={history.isLoading}
          pagination={{ pageSize: 10 }}
          columns={[
            {
              title: 'Generated at',
              dataIndex: 'exported_at',
              key: 'exported_at',
              render: (ts: string | null) =>
                ts ? new Date(ts).toLocaleString() : '—',
            },
            {
              title: 'By',
              dataIndex: 'exported_by',
              key: 'exported_by',
            },
            {
              title: 'Tier',
              dataIndex: 'tier',
              key: 'tier',
              render: (t: string | null) =>
                t ? <Tag color={tierColor(t)}>{t}</Tag> : '—',
            },
            {
              title: 'Score',
              dataIndex: 'scorecard_overall',
              key: 'scorecard_overall',
              render: (s: number | null) =>
                s == null ? '—' : `${Math.round(s * 100)}%`,
            },
            {
              title: 'Size',
              dataIndex: 'file_size_bytes',
              key: 'file_size_bytes',
              render: (b: number | null) =>
                b == null ? '—' : `${(b / 1024).toFixed(1)} KB`,
            },
            {
              title: 'Articles',
              dataIndex: 'articles_included',
              key: 'articles_included',
              render: (a: string[] | undefined) =>
                a && a.length ? `${a.length}` : '—',
            },
          ]}
        />
      </Drawer>
    </div>
  );
}
