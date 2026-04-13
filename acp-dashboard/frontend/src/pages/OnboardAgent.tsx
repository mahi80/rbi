import { useState, useMemo, useEffect } from 'react';
import {
  Typography, Steps, Card, Form, Input, Select, Radio, InputNumber, Switch,
  Button, Space, Checkbox, Descriptions, Tag, Alert, message, Divider, Tooltip,
} from 'antd';
import { PlusOutlined, MinusCircleOutlined, QuestionCircleOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useSubmitOnboarding } from '../api/hooks/useOnboarding';
import { useTemplates } from '../api/hooks/useTemplates';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';

const { Title, Text } = Typography;

// ── Help tooltips for governance fields ──
const HELP: Record<string, string> = {
  max_iterations: 'Maximum tool calls per session. Too low = agent can\'t complete tasks. Too high = runaway costs.\n\nBanking: 15-25 | Enterprise: 50 | Dev: 100',
  token_budget: 'Maximum tokens per session. 50K ≈ 25 pages of text. Controls LLM API cost.\n\nBanking: 50K | Enterprise: 100K | Dev: 500K',
  cost_budget: 'Maximum USD spend per task.\n\n• 80% → warning alert\n• 100% → approval pause\n• 200% → hard block\n\nBanking: $1 | Enterprise: $5 | Dev: $50',
  autonomy_tier: 'TIER_1: Read-only — agent can only query data.\nTIER_2: Supervised — write operations need human approval.\nTIER_3: Autonomous — agent acts independently.\n\nBanking should always use TIER_2.',
  bias_threshold: 'Maximum allowed bias score (0.0–1.0). Lower = stricter fairness monitoring.\n\n0.05 = Banking grade (very strict)\n0.15 = Standard enterprise\n0.30 = Relaxed (dev only)',
  latency_target_ms: 'P95 response time target in milliseconds. Triggers SLA violation alert (Q22) if exceeded 5x.\n\n5000ms = 5 seconds (standard)\n2000ms = 2 seconds (real-time)',
  cvss_block_threshold: 'Vulnerability severity score (0–10) above which agent is blocked by Red Team (Q23).\n\n7.0 = Block HIGH + CRITICAL vulns\n5.0 = Block MEDIUM+ (stricter, recommended for banking)\n9.0 = Block only CRITICAL',
  pre_deploy_red_team: 'Run OWASP LLM Top 10 attack suite before deployment.\n\nTests: prompt injection, jailbreak, data exfiltration, SQL injection, credential theft.\n\nRecommended for ALL production agents.',
  workflow_budget: 'Total USD budget for the entire workflow (all sub-agents combined). Shared across all nodes.',
  per_million_tokens: 'Cost per million tokens for budget tracking.\n\nClaude Sonnet: ~$3 | GPT-4o: ~$5 | GPT-4: ~$30',
  budget_extension: 'Maximum additional budget that can be extended without full re-approval. BU Manager can extend up to this limit.',
  criticality: 'STANDARD: Normal operations, moderate controls.\nHIGH: Sensitive data, stricter controls.\nCRITICAL: Financial/PII data, maximum controls.\nSUPER_CRITICAL: Regulatory-critical, manual approval for everything.',
};

const CRITICALITY_RECOMMENDATIONS: Record<string, { text: string; template: string; color: string }> = {
  STANDARD: { text: 'Recommended: Moderate template — 25 iterations, $5 budget, TIER_2', template: 'moderate', color: '#16a34a' },
  HIGH: { text: 'Recommended: Strict template — 15 iterations, $1 budget, TIER_2, CVSS 7.0', template: 'strict', color: '#ea580c' },
  CRITICAL: { text: 'Recommended: Strict + Pre-deploy Red Team + CVSS 5.0 + bias 0.05', template: 'strict', color: '#dc2626' },
  SUPER_CRITICAL: { text: 'Recommended: Strict + Manual approval for ALL actions + TIER_1 read-only', template: 'strict', color: '#7f1d1d' },
};

const COMPLIANCE_FRAMEWORKS = [
  { value: 'eu_ai_act', label: 'EU AI Act' },
  { value: 'gdpr', label: 'GDPR' },
  { value: 'owasp_llm', label: 'OWASP LLM Top 10' },
  { value: 'rbi_free_ai', label: 'RBI FREE-AI' },
  { value: 'nist_ai_rmf', label: 'NIST AI RMF' },
  { value: 'uk_ai_framework', label: 'UK AI Framework' },
];

function HelpLabel({ label, field }: { label: string; field: string }) {
  return (
    <Space size={4}>
      {label}
      {HELP[field] && (
        <Tooltip title={<pre style={{ margin: 0, whiteSpace: 'pre-wrap', fontSize: 11 }}>{HELP[field]}</pre>} overlayStyle={{ maxWidth: 360 }}>
          <QuestionCircleOutlined style={{ color: '#9096ab', cursor: 'help' }} />
        </Tooltip>
      )}
    </Space>
  );
}

export default function OnboardAgent() {
  const [step, setStep] = useState(0);
  const [form] = Form.useForm();
  const [agentType, setAgentType] = useState('single');
  const [customFw, setCustomFw] = useState('');
  const navigate = useNavigate();
  const submitOnboarding = useSubmitOnboarding();
  const { data: templates } = useTemplates();

  // Enterprise config (BUs, processes, frameworks)
  const { data: entConfig } = useQuery<any>({
    queryKey: ['enterprise-config'],
    queryFn: () => api.get('/api/enterprise/config').then(r => r.data).catch(() => null),
    retry: false,
  });

  const bus = entConfig?.business_units || [];
  const frameworks = entConfig?.frameworks || ['LangGraph', 'CrewAI', 'AWS Bedrock', 'Azure AI', 'Databricks', 'Copilot Studio', 'OpenAI', 'MCP', 'A2A', 'Custom'];

  const selectedBU = Form.useWatch('bu', form);
  const selectedProcess = Form.useWatch('process_name', form);
  const selectedCriticality = Form.useWatch('criticality', form);
  const selectedFramework = Form.useWatch('framework', form);

  // Get processes for selected BU
  const buData = useMemo(() => bus.find((b: any) => b.name === selectedBU), [bus, selectedBU]);
  const processes = buData?.processes || [];
  const processData = useMemo(() => processes.find((p: any) => p.name === selectedProcess), [processes, selectedProcess]);
  const subProcesses = processData?.sub_processes || [];

  // Auto-generate agent code
  useEffect(() => {
    if (selectedBU && selectedProcess) {
      api.get(`/api/onboarding/suggest-code?bu=${encodeURIComponent(selectedBU)}&process=${encodeURIComponent(selectedProcess)}`)
        .then(r => {
          if (r.data?.suggested_code) {
            form.setFieldValue('agent_code', r.data.suggested_code);
          }
        }).catch(() => {});
    }
  }, [selectedBU, selectedProcess, form]);

  // Load recommended template when criticality changes
  const recommendation = CRITICALITY_RECOMMENDATIONS[selectedCriticality || 'STANDARD'];

  const handleTemplateLoad = async (tmplId: string) => {
    if (!tmplId || !templates) return;
    const tmpl = templates.find(t => t.id === tmplId);
    if (tmpl?.config) {
      const c = tmpl.config as Record<string, unknown>;
      form.setFieldsValue({
        max_iterations: c.max_iterations, token_budget: c.token_budget,
        cost_budget: c.cost_budget, autonomy_tier: c.autonomy_tier,
        bias_threshold: c.bias_threshold, latency_target_ms: c.latency_target_ms,
        cvss_block_threshold: c.cvss_block_threshold, pre_deploy_red_team: c.pre_deploy_red_team,
      });
    }
  };

  const handleSubmit = async () => {
    const v = form.getFieldsValue(true);
    const fw = v.framework === 'Custom' ? (customFw || 'Custom') : v.framework;
    const payload = {
      bu_name: v.bu, process_name: v.process_name, subprocess_name: v.sub_process || '',
      risk_level: v.risk_level, risk_justification: v.risk_justification || '',
      agent_code: (v.agent_code || '').toUpperCase(), agent_name: v.agent_name,
      framework: fw, endpoint: v.endpoint || '',
      repo_url: v.repo_url || '', git_branch: v.git_branch || 'main',
      git_token: v.git_access_token || '',
      agent_description: v.description || '', agent_type: agentType,
      is_workflow: agentType === 'workflow',
      sub_agents: agentType === 'workflow' ? (v.sub_agents || []) : [],
      criticality: v.criticality || 'STANDARD',
      governance_config: {
        max_iterations: v.max_iterations || 15, token_budget: v.token_budget || 50000,
        cost_budget: v.cost_budget || 1.0, autonomy_tier: v.autonomy_tier || 'TIER_2',
        bias_threshold: v.bias_threshold || 0.15, latency_target_ms: v.latency_target_ms || 5000,
        cvss_block_threshold: v.cvss_block_threshold || 7.0, pre_deploy_red_team: v.pre_deploy_red_team || false,
      },
      workflow_budget_usd: v.workflow_budget || 0, per_million_tokens_usd: v.per_million_token_cost || 0,
      budget_extension_limit_usd: v.budget_extension_limit || 0, budget_extendable: v.budget_extendable || false,
      compliance_frameworks: v.compliance_frameworks || [],
      // RAG-specific
      vector_store: agentType === 'rag' ? v.vector_store : undefined,
      embedding_model: agentType === 'rag' ? v.embedding_model : undefined,
    };
    submitOnboarding.mutate(payload, {
      onSuccess: (data: any) => {
        message.success(`Onboarding submitted! AEGIS vulnerability scan running...`);
        navigate('/onboarding');
      },
      onError: (err: any) => message.error(err?.response?.data?.error || 'Submission failed'),
    });
  };

  const steps = [
    { title: 'Organization' }, { title: 'Agent Details' }, { title: 'Agent Type' },
    { title: 'Governance' }, { title: 'Review' },
  ];

  const reviewData = useMemo(() => form.getFieldsValue(true), [step]);

  return (
    <>
      <Title level={3}>Onboard New Agent</Title>
      <Steps current={step} items={steps} style={{ marginBottom: 24 }} />

      <Form form={form} layout="vertical" style={{ maxWidth: 900 }} initialValues={{
        bu: '', risk_level: 'MEDIUM', framework: 'LangGraph', autonomy_tier: 'TIER_2',
        max_iterations: 15, cost_budget: 1.0, token_budget: 50000, criticality: 'STANDARD',
        bias_threshold: 0.15, latency_target_ms: 5000, cvss_block_threshold: 7.0,
      }}>
        {/* ── Step 1: Organization ── */}
        {step === 0 && (
          <Card title="Organization Details">
            <Form.Item name="bu" label="Business Unit" rules={[{ required: true }]}>
              <Select showSearch placeholder="Select Business Unit"
                onChange={(val) => {
                  // Auto-set BU-level defaults
                  const bu = bus.find((b: any) => b.name === val);
                  if (bu) {
                    form.setFieldsValue({
                      process_name: undefined, sub_process: undefined,
                    });
                  }
                }}
                options={bus.length > 0 ? bus.filter((b: any) => b.active !== false).map((b: any) => ({ value: b.name, label: `${b.name} (${b.code})` })) : [{ value: 'default', label: 'Default' }]} />
            </Form.Item>

            {/* BU Info Card — auto-populated */}
            {buData && (
              <Card size="small" style={{ marginBottom: 16, background: '#fafafa', borderLeft: '4px solid #6366f1' }}>
                <Space split={<Divider type="vertical" />} wrap>
                  {buData.cost_center && <Text style={{ fontSize: 12 }}><strong>Cost Center:</strong> {buData.cost_center}</Text>}
                  {buData.annual_budget > 0 && <Text style={{ fontSize: 12 }}><strong>Annual Budget:</strong> {buData.currency || '$'}{buData.annual_budget?.toLocaleString()}</Text>}
                  {buData.region && <Text style={{ fontSize: 12 }}><strong>Data Region:</strong> <Tag style={{ fontSize: 11 }}>{buData.region}</Tag></Text>}
                  {buData.currency && <Text style={{ fontSize: 12 }}><strong>Currency:</strong> {buData.currency}</Text>}
                </Space>
              </Card>
            )}

            <Form.Item name="process_name" label="Process" rules={[{ required: true }]}>
              <Select showSearch placeholder={processes.length > 0 ? "Select Process" : "Type process name"} allowClear
                onChange={(val) => {
                  // Auto-set process-level defaults
                  const proc = processes.find((p: any) => p.name === val);
                  if (proc) {
                    if (proc.risk_default) form.setFieldValue('risk_level', proc.risk_default);
                    if (proc.budget_per_agent) form.setFieldValue('cost_budget', proc.budget_per_agent);
                  }
                }}
                options={processes.filter((p: any) => p.active !== false).map((p: any) => ({ value: p.name, label: `${p.name} (${p.code})` }))}
                {...(processes.length === 0 ? { mode: undefined, showSearch: true } : {})} />
            </Form.Item>

            {/* Process Info Card — auto-populated */}
            {processData && (
              <Card size="small" style={{ marginBottom: 16, background: '#fafafa', borderLeft: '4px solid #16a34a' }}>
                <Space split={<Divider type="vertical" />} wrap>
                  {processData.owner_email && <Text style={{ fontSize: 12 }}><strong>Owner:</strong> {processData.owner_email}</Text>}
                  {processData.budget_per_agent > 0 && <Text style={{ fontSize: 12 }}><strong>Budget/Agent:</strong> ${processData.budget_per_agent}</Text>}
                  {processData.risk_default && <Text style={{ fontSize: 12 }}><strong>Default Risk:</strong> <Tag color={processData.risk_default === 'CRITICAL' ? 'red' : processData.risk_default === 'HIGH' ? 'orange' : 'green'} style={{ fontSize: 11 }}>{processData.risk_default}</Tag></Text>}
                </Space>
              </Card>
            )}

            <Form.Item name="sub_process" label="Sub-Process">
              <Select showSearch placeholder="Select Sub-Process" allowClear
                options={subProcesses.map((sp: string) => ({ value: sp, label: sp }))} />
            </Form.Item>

            <Divider>Risk Assessment</Divider>

            <Form.Item name="risk_level" label={<HelpLabel label="Risk Level" field="criticality" />} rules={[{ required: true }]}
              extra={processData?.risk_default ? `Default from process: ${processData.risk_default}` : undefined}>
              <Radio.Group>
                <Radio.Button value="LOW">LOW</Radio.Button>
                <Radio.Button value="MEDIUM">MEDIUM</Radio.Button>
                <Radio.Button value="HIGH">HIGH</Radio.Button>
                <Radio.Button value="CRITICAL">CRITICAL</Radio.Button>
              </Radio.Group>
            </Form.Item>
            <Form.Item name="risk_justification" label="Risk Justification">
              <Input.TextArea rows={3} placeholder="Explain the risk assessment..." />
            </Form.Item>
          </Card>
        )}

        {/* ── Step 2: Agent Details ── */}
        {step === 1 && (
          <Card title="Agent Details">
            <Form.Item name="agent_code" label="Agent Code (auto-generated)" rules={[{ required: true }]}
              extra={`Auto-generated from BU + Process. Format: ${(selectedBU || 'BU')?.slice(0, 3).toUpperCase()}-${(selectedProcess || 'PROC')?.slice(0, 3).toUpperCase()}-01`}>
              <Input placeholder="e.g. LND-ADV-01" style={{ textTransform: 'uppercase' }} maxLength={20}
                onChange={e => form.setFieldValue('agent_code', e.target.value.toUpperCase())} />
            </Form.Item>
            <Form.Item name="agent_name" label="Agent Name" rules={[{ required: true }]}>
              <Input placeholder="e.g. investment-advisor-bot" />
            </Form.Item>
            <Form.Item name="framework" label="Framework" rules={[{ required: true }]}>
              <Select options={frameworks.map((f: string) => ({ value: f, label: f }))} />
            </Form.Item>
            {selectedFramework === 'Custom' && (
              <Form.Item label="Custom Framework Name" rules={[{ required: true }]}>
                <Input value={customFw} onChange={e => setCustomFw(e.target.value)} placeholder="e.g. MyCustomAgent" />
              </Form.Item>
            )}
            <Form.Item name="endpoint" label="Endpoint URL"><Input placeholder="http://..." /></Form.Item>
            <Form.Item name="repo_url" label="Code Repository URL"><Input placeholder="https://github.com/org/repo" /></Form.Item>
            <Form.Item name="git_branch" label="Git Branch" initialValue="main"><Input /></Form.Item>
            <Form.Item name="git_access_token" label="Git Access Token" extra="Stored encrypted. Required for private repos + ACP Apply.">
              <Input.Password placeholder="ghp_... or glpat-..." />
            </Form.Item>
            <Form.Item name="description" label="Description">
              <Input.TextArea rows={3} placeholder="What does this agent do?" />
            </Form.Item>
          </Card>
        )}

        {/* ── Step 3: Agent Type ── */}
        {step === 2 && (
          <Card title="Agent Type & Configuration">
            <Form.Item label="What type of agent is this?">
              <Radio.Group value={agentType} onChange={e => setAgentType(e.target.value)}>
                <Space direction="vertical" size="middle">
                  <Radio value="single">
                    <strong>Single Agent</strong>
                    <div style={{ fontSize: 12, color: '#5f6580' }}>Standalone agent — one LLM, one task</div>
                  </Radio>
                  <Radio value="rag">
                    <strong>RAG Chatbot</strong>
                    <div style={{ fontSize: 12, color: '#5f6580' }}>Retrieval-Augmented Generation — vector store + LLM for knowledge Q&A</div>
                  </Radio>
                  <Radio value="workflow">
                    <strong>Multi-Step Workflow</strong>
                    <div style={{ fontSize: 12, color: '#5f6580' }}>Agentic workflow with multiple nodes (supervisor, judge, workers)</div>
                  </Radio>
                </Space>
              </Radio.Group>
            </Form.Item>

            {agentType === 'rag' && (
              <Card size="small" title="RAG Configuration" style={{ marginTop: 16, background: '#fafafa' }}>
                <Form.Item name="vector_store" label="Vector Store">
                  <Select placeholder="Select vector store" options={[
                    { value: 'chromadb', label: 'ChromaDB (Open Source)' },
                    { value: 'pinecone', label: 'Pinecone (Cloud)' },
                    { value: 'weaviate', label: 'Weaviate (Hybrid)' },
                    { value: 'qdrant', label: 'Qdrant (Open Source)' },
                    { value: 'pgvector', label: 'pgvector (PostgreSQL)' },
                    { value: 'faiss', label: 'FAISS (Local)' },
                  ]} />
                </Form.Item>
                <Form.Item name="embedding_model" label="Embedding Model">
                  <Select placeholder="Select embedding model" options={[
                    { value: 'text-embedding-3-small', label: 'OpenAI text-embedding-3-small' },
                    { value: 'text-embedding-3-large', label: 'OpenAI text-embedding-3-large' },
                    { value: 'voyage-3', label: 'Voyage AI voyage-3' },
                    { value: 'cohere-embed-v3', label: 'Cohere Embed v3' },
                    { value: 'bge-large', label: 'BGE Large (Open Source)' },
                  ]} />
                </Form.Item>
              </Card>
            )}

            {agentType === 'workflow' && (
              <Form.List name="sub_agents">
                {(fields, { add, remove }) => (
                  <>
                    {fields.map(({ key, name, ...rest }) => (
                      <Card key={key} size="small" style={{ marginTop: 8, background: '#fafafa' }}>
                        <Space style={{ display: 'flex', flexWrap: 'wrap' }} align="baseline">
                          <Form.Item {...rest} name={[name, 'id_suffix']} label="ID Suffix" rules={[{ required: true }]}>
                            <Input placeholder="e.g. judge" style={{ width: 120 }} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'name']} label="Name" rules={[{ required: true }]}>
                            <Input placeholder="Sub-agent name" style={{ width: 150 }} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'role']} label="Node Type" initialValue="Worker">
                            <Select style={{ width: 130 }} options={[
                              { value: 'Supervisor', label: 'Supervisor' },
                              { value: 'Worker', label: 'Worker' },
                              { value: 'Judge', label: 'Judge' },
                              { value: 'Verifier', label: 'Verifier' },
                              { value: 'Router', label: 'Router' },
                            ]} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'tier']} label="Tier" initialValue="TIER_1">
                            <Select style={{ width: 100 }} options={[{ value: 'TIER_1' }, { value: 'TIER_2' }, { value: 'TIER_3' }]} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'budget']} label="Budget" initialValue={0.5}>
                            <InputNumber min={0} step={0.1} style={{ width: 90 }} />
                          </Form.Item>
                          <MinusCircleOutlined onClick={() => remove(name)} style={{ marginTop: 32 }} />
                        </Space>
                      </Card>
                    ))}
                    <Button type="dashed" onClick={() => add()} block icon={<PlusOutlined />} style={{ marginTop: 12 }}>
                      Add Sub-Agent Node
                    </Button>
                  </>
                )}
              </Form.List>
            )}

            {agentType === 'single' && (
              <Alert type="info" message="Single agent mode — no sub-agents or RAG configuration needed." showIcon style={{ marginTop: 16 }} />
            )}
          </Card>
        )}

        {/* ── Step 4: Governance ── */}
        {step === 3 && (
          <Card title="Governance Configuration">
            <Form.Item name="criticality" label={<HelpLabel label="Criticality Level" field="criticality" />}>
              <Select options={[
                { value: 'STANDARD', label: 'STANDARD — Normal operations' },
                { value: 'HIGH', label: 'HIGH — Sensitive data' },
                { value: 'CRITICAL', label: 'CRITICAL — Financial/PII data' },
                { value: 'SUPER_CRITICAL', label: 'SUPER_CRITICAL — Regulatory-critical' },
              ]} />
            </Form.Item>

            {recommendation && (
              <Alert type="info" style={{ marginBottom: 16, borderLeft: `4px solid ${recommendation.color}` }}
                message={<Text style={{ color: recommendation.color, fontWeight: 600 }}>{recommendation.text}</Text>} />
            )}

            <Form.Item label="Load from Template">
              <Select placeholder="Select a governance template" allowClear onChange={handleTemplateLoad}
                options={(templates || []).map(t => ({ value: t.id, label: t.name }))} />
            </Form.Item>

            <Divider>Control Parameters</Divider>
            <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
              <Form.Item name="max_iterations" label={<HelpLabel label="Max Iterations" field="max_iterations" />}>
                <InputNumber min={1} max={500} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="token_budget" label={<HelpLabel label="Token Budget" field="token_budget" />}>
                <InputNumber min={0} step={1000} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="cost_budget" label={<HelpLabel label="Cost Budget ($)" field="cost_budget" />}>
                <InputNumber min={0} step={0.1} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="autonomy_tier" label={<HelpLabel label="Autonomy Tier" field="autonomy_tier" />}>
                <Select style={{ width: 160 }} options={[
                  { value: 'TIER_1', label: 'TIER_1 (Read-Only)' },
                  { value: 'TIER_2', label: 'TIER_2 (Supervised)' },
                  { value: 'TIER_3', label: 'TIER_3 (Autonomous)' },
                ]} />
              </Form.Item>
              <Form.Item name="bias_threshold" label={<HelpLabel label="Bias Threshold" field="bias_threshold" />}>
                <InputNumber min={0} max={1} step={0.01} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="latency_target_ms" label={<HelpLabel label="Latency Target (ms)" field="latency_target_ms" />}>
                <InputNumber min={100} step={100} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="cvss_block_threshold" label={<HelpLabel label="CVSS Block Threshold" field="cvss_block_threshold" />}>
                <InputNumber min={0} max={10} step={0.1} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="pre_deploy_red_team" label={<HelpLabel label="Pre-deploy Red Team" field="pre_deploy_red_team" />} valuePropName="checked">
                <Switch />
              </Form.Item>
            </Space>

            {(agentType === 'workflow' || agentType === 'rag') && (
              <>
                <Divider>Budget</Divider>
                <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
                  <Form.Item name="workflow_budget" label={<HelpLabel label="Total Budget ($)" field="workflow_budget" />}>
                    <InputNumber min={0} step={1} style={{ width: 140 }} />
                  </Form.Item>
                  <Form.Item name="per_million_token_cost" label={<HelpLabel label="Per Million Tokens ($)" field="per_million_tokens" />}>
                    <InputNumber min={0} step={0.01} style={{ width: 160 }} />
                  </Form.Item>
                  <Form.Item name="budget_extension_limit" label={<HelpLabel label="Extension Limit ($)" field="budget_extension" />}>
                    <InputNumber min={0} step={1} style={{ width: 140 }} />
                  </Form.Item>
                  <Form.Item name="budget_extendable" label="Extendable?" valuePropName="checked">
                    <Switch />
                  </Form.Item>
                </Space>
              </>
            )}

            <Divider>Compliance Frameworks</Divider>
            <Form.Item name="compliance_frameworks">
              <Checkbox.Group options={COMPLIANCE_FRAMEWORKS} />
            </Form.Item>
          </Card>
        )}

        {/* ── Step 5: Review ── */}
        {step === 4 && (
          <Card title="Review & Submit">
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="Business Unit">{reviewData.bu} {buData?.code ? <Tag color="purple" style={{ fontFamily: 'monospace', marginLeft: 4 }}>{buData.code}</Tag> : null}</Descriptions.Item>
              <Descriptions.Item label="Process">{reviewData.process_name} {processData?.code ? <Tag style={{ fontFamily: 'monospace', marginLeft: 4 }}>{processData.code}</Tag> : null}</Descriptions.Item>
              {buData?.cost_center && <Descriptions.Item label="Cost Center">{buData.cost_center}</Descriptions.Item>}
              {buData?.region && <Descriptions.Item label="Data Region"><Tag>{buData.region}</Tag></Descriptions.Item>}
              {buData?.annual_budget > 0 && <Descriptions.Item label="BU Budget">{buData.currency || '$'}{buData.annual_budget?.toLocaleString()}</Descriptions.Item>}
              {processData?.owner_email && <Descriptions.Item label="Process Owner">{processData.owner_email}</Descriptions.Item>}
              <Descriptions.Item label="Risk Level"><Tag color={
                reviewData.risk_level === 'CRITICAL' ? 'red' : reviewData.risk_level === 'HIGH' ? 'orange' : 'green'
              }>{reviewData.risk_level}</Tag></Descriptions.Item>
              <Descriptions.Item label="Agent Code">
                <Tag color="purple" style={{ fontFamily: 'monospace' }}>{(reviewData.agent_code || '').toUpperCase()}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Agent Name">{reviewData.agent_name}</Descriptions.Item>
              <Descriptions.Item label="Framework"><Tag color="blue">{reviewData.framework === 'Custom' ? customFw : reviewData.framework}</Tag></Descriptions.Item>
              <Descriptions.Item label="Type"><Tag>{agentType === 'rag' ? 'RAG Chatbot' : agentType === 'workflow' ? 'Multi-Step Workflow' : 'Single Agent'}</Tag></Descriptions.Item>
              <Descriptions.Item label="Criticality"><Tag color={CRITICALITY_RECOMMENDATIONS[reviewData.criticality]?.color}>{reviewData.criticality}</Tag></Descriptions.Item>
              <Descriptions.Item label="Max Iterations">{reviewData.max_iterations}</Descriptions.Item>
              <Descriptions.Item label="Cost Budget">${reviewData.cost_budget}</Descriptions.Item>
              <Descriptions.Item label="Autonomy Tier">{reviewData.autonomy_tier}</Descriptions.Item>
              <Descriptions.Item label="Token Budget">{reviewData.token_budget?.toLocaleString()}</Descriptions.Item>
            </Descriptions>

            <Alert type="info" style={{ marginTop: 16 }}
              message="On submit: AEGIS vulnerability scanner runs immediately. BU Head and CIO will review the scan results before approval. ACP governance code is injected only after CIO approves." />
          </Card>
        )}

        {/* Navigation */}
        <Space style={{ marginTop: 24 }}>
          {step > 0 && <Button onClick={() => setStep(s => s - 1)}>Previous</Button>}
          {step < 4 && <Button type="primary" onClick={() => setStep(s => s + 1)}>Next</Button>}
          {step === 4 && (
            <Button type="primary" size="large" onClick={handleSubmit} loading={submitOnboarding.isPending}>
              Submit for BU Head Approval
            </Button>
          )}
        </Space>
      </Form>
    </>
  );
}
