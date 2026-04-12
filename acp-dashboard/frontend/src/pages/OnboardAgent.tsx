import { useState, useMemo } from 'react';
import {
  Typography, Steps, Card, Form, Input, Select, Radio, InputNumber, Switch,
  Button, Space, Checkbox, Descriptions, Tag, Alert, message, Divider,
} from 'antd';
import { PlusOutlined, MinusCircleOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useSubmitOnboarding } from '../api/hooks/useOnboarding';
import { useTemplates } from '../api/hooks/useTemplates';
import { useAgents } from '../api/hooks/useAgents';

const { Title, Text } = Typography;

const FRAMEWORKS = [
  'LangGraph', 'CrewAI', 'AWS Bedrock', 'Azure AI', 'Databricks', 'Copilot Studio', 'OpenAI',
];

const GIT_PROVIDERS: Record<string, string> = {
  'github.com': 'github',
  'gitlab.com': 'gitlab',
  'dev.azure.com': 'azure_devops',
  'codecommit': 'aws_codecommit',
  'bitbucket.org': 'bitbucket',
};

function detectGitProvider(url: string): string {
  for (const [domain, provider] of Object.entries(GIT_PROVIDERS)) {
    if (url.toLowerCase().includes(domain)) return provider;
  }
  return 'github';
}

const COMPLIANCE_FRAMEWORKS = [
  { value: 'eu_ai_act', label: 'EU AI Act' },
  { value: 'gdpr', label: 'GDPR' },
  { value: 'owasp_llm', label: 'OWASP LLM Top 10' },
  { value: 'rbi_free_ai', label: 'RBI FREE-AI' },
  { value: 'nist_ai_rmf', label: 'NIST AI RMF' },
  { value: 'uk_ai_framework', label: 'UK AI Framework' },
];

export default function OnboardAgent() {
  const [step, setStep] = useState(0);
  const [form] = Form.useForm();
  const [isWorkflow, setIsWorkflow] = useState(false);
  const navigate = useNavigate();
  const submitOnboarding = useSubmitOnboarding();
  const { data: templates } = useTemplates();
  const { data: agentData } = useAgents();
  const existingBUs = agentData?.global.bus || [];

  const handleTemplateLoad = async (tmplId: string) => {
    if (!tmplId || !templates) return;
    const tmpl = templates.find(t => t.id === tmplId);
    if (tmpl?.config) {
      const c = tmpl.config as Record<string, unknown>;
      form.setFieldsValue({
        max_iterations: c.max_iterations,
        token_budget: c.token_budget,
        cost_budget: c.cost_budget,
        autonomy_tier: c.autonomy_tier,
        bias_threshold: c.bias_threshold,
        latency_target_ms: c.latency_target_ms,
        cvss_block_threshold: c.cvss_block_threshold,
        pre_deploy_red_team: c.pre_deploy_red_team,
      });
    }
  };

  const handleSubmit = async () => {
    const v = form.getFieldsValue(true);
    const payload = {
      bu: v.bu,
      process_name: v.process_name,
      sub_process: v.sub_process || '',
      risk_level: v.risk_level,
      risk_justification: v.risk_justification || '',
      agent_code: (v.agent_code || '').toUpperCase(),
      agent_name: v.agent_name,
      framework: v.framework,
      endpoint: v.endpoint || '',
      repo_url: v.repo_url || '',
      git_provider: v.repo_url ? detectGitProvider(v.repo_url) : '',
      git_branch: v.git_branch || 'main',
      git_access_token: v.git_access_token || '',
      description: v.description || '',
      is_workflow: isWorkflow,
      sub_agents_json: isWorkflow ? (v.sub_agents || []) : [],
      criticality: v.criticality || 'STANDARD',
      governance_config_json: {
        max_iterations: v.max_iterations || 15,
        token_budget: v.token_budget || 50000,
        cost_budget: v.cost_budget || 1.0,
        autonomy_tier: v.autonomy_tier || 'TIER_2',
        bias_threshold: v.bias_threshold || 0.15,
        latency_target_ms: v.latency_target_ms || 5000,
        cvss_block_threshold: v.cvss_block_threshold || 7.0,
        pre_deploy_red_team: v.pre_deploy_red_team || false,
      },
      workflow_budget: v.workflow_budget || 0,
      per_million_token_cost: v.per_million_token_cost || 0,
      budget_extension_limit: v.budget_extension_limit || 0,
      budget_extendable: v.budget_extendable || false,
      compliance_frameworks: v.compliance_frameworks || [],
    };

    submitOnboarding.mutate(payload, {
      onSuccess: (data: any) => {
        message.success(`Onboarding request submitted (ID: ${data.id || data.request_id || 'created'})`);
        navigate('/onboarding');
      },
      onError: (err: any) => message.error(err?.response?.data?.error || 'Submission failed'),
    });
  };

  const steps = [
    { title: 'Organization' },
    { title: 'Agent Details' },
    { title: 'Sub-Agents' },
    { title: 'Governance' },
    { title: 'Review' },
  ];

  const reviewData = useMemo(() => form.getFieldsValue(true), [step]);

  return (
    <>
      <Title level={3}>Onboard New Agent</Title>
      <Steps current={step} items={steps} style={{ marginBottom: 24 }} />

      <Form form={form} layout="vertical" style={{ maxWidth: 900 }} initialValues={{
        bu: 'default', risk_level: 'MEDIUM', framework: 'LangGraph', autonomy_tier: 'TIER_2',
        max_iterations: 15, cost_budget: 1.0, token_budget: 50000, criticality: 'STANDARD',
        bias_threshold: 0.15, latency_target_ms: 5000, cvss_block_threshold: 7.0,
      }}>
        {/* Step 1: Organization */}
        {step === 0 && (
          <Card title="Organization Details">
            <Form.Item name="bu" label="Business Unit" rules={[{ required: true }]}>
              <Select showSearch allowClear placeholder="Select BU"
                options={[...existingBUs.map(b => ({ value: b, label: b })), { value: 'default', label: 'default' }]} />
            </Form.Item>
            <Form.Item name="process_name" label="Process Name" rules={[{ required: true }]}>
              <Input placeholder="e.g. Investment Advisory" />
            </Form.Item>
            <Form.Item name="sub_process" label="Sub-Process">
              <Input placeholder="e.g. Portfolio Analysis" />
            </Form.Item>
            <Form.Item name="risk_level" label="Risk Level" rules={[{ required: true }]}>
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

        {/* Step 2: Agent Details */}
        {step === 1 && (
          <Card title="Agent Details">
            <Form.Item name="agent_code" label="Agent Code" rules={[{ required: true }]}
              extra="Unique identifier, auto-uppercased (e.g. NAV-01, JSW-04)">
              <Input placeholder="e.g. NAV-01" style={{ textTransform: 'uppercase' }} maxLength={20}
                onChange={e => form.setFieldValue('agent_code', e.target.value.toUpperCase())} />
            </Form.Item>
            <Form.Item name="agent_name" label="Agent Name" rules={[{ required: true }]}>
              <Input placeholder="e.g. niveshai-investment-advisor" />
            </Form.Item>
            <Form.Item name="framework" label="Framework" rules={[{ required: true }]}>
              <Select options={FRAMEWORKS.map(f => ({ value: f, label: f }))} />
            </Form.Item>
            <Form.Item name="endpoint" label="Endpoint URL">
              <Input placeholder="http://..." />
            </Form.Item>
            <Form.Item name="repo_url" label="Code Repository URL">
              <Input placeholder="https://github.com/org/repo" />
            </Form.Item>
            <Form.Item name="git_branch" label="Git Branch" initialValue="main">
              <Input />
            </Form.Item>
            <Form.Item name="git_access_token" label="Git Access Token"
              extra="Stored encrypted. Required for private repos.">
              <Input.Password placeholder="ghp_... or glpat-..." />
            </Form.Item>
            <Form.Item name="description" label="Description">
              <Input.TextArea rows={3} placeholder="What does this agent do?" />
            </Form.Item>
          </Card>
        )}

        {/* Step 3: Sub-Agents */}
        {step === 2 && (
          <Card title="Sub-Agent Configuration">
            <Form.Item label="Agent Type">
              <Radio.Group value={isWorkflow ? 'workflow' : 'single'}
                onChange={e => setIsWorkflow(e.target.value === 'workflow')}>
                <Radio.Button value="single">Single Agent</Radio.Button>
                <Radio.Button value="workflow">Workflow (Multi-Agent)</Radio.Button>
              </Radio.Group>
            </Form.Item>
            {isWorkflow && (
              <Form.List name="sub_agents">
                {(fields, { add, remove }) => (
                  <>
                    {fields.map(({ key, name, ...rest }) => (
                      <Card key={key} size="small" style={{ marginBottom: 8, background: '#fafafa' }}>
                        <Space style={{ display: 'flex', flexWrap: 'wrap' }} align="baseline">
                          <Form.Item {...rest} name={[name, 'id_suffix']} label="ID Suffix" rules={[{ required: true }]}>
                            <Input placeholder="e.g. judge" style={{ width: 120 }} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'name']} label="Name" rules={[{ required: true }]}>
                            <Input placeholder="Sub-agent name" style={{ width: 160 }} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'role']} label="Role" initialValue="Worker">
                            <Input placeholder="Role" style={{ width: 120 }} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'tier']} label="Tier" initialValue="TIER_1">
                            <Select style={{ width: 100 }} options={[
                              { value: 'TIER_1' }, { value: 'TIER_2' }, { value: 'TIER_3' },
                            ]} />
                          </Form.Item>
                          <Form.Item {...rest} name={[name, 'budget']} label="Budget" initialValue={0.5}>
                            <InputNumber min={0} step={0.1} style={{ width: 90 }} />
                          </Form.Item>
                          <MinusCircleOutlined onClick={() => remove(name)} style={{ marginTop: 32 }} />
                        </Space>
                      </Card>
                    ))}
                    <Button type="dashed" onClick={() => add()} block icon={<PlusOutlined />}>
                      Add Sub-Agent
                    </Button>
                  </>
                )}
              </Form.List>
            )}
            {!isWorkflow && (
              <Alert type="info" message="Single agent mode — no sub-agents needed." showIcon />
            )}
          </Card>
        )}

        {/* Step 4: Governance */}
        {step === 3 && (
          <Card title="Governance Configuration">
            <Form.Item name="criticality" label="Criticality Level">
              <Select options={[
                { value: 'STANDARD', label: 'STANDARD' },
                { value: 'HIGH', label: 'HIGH' },
                { value: 'CRITICAL', label: 'CRITICAL' },
                { value: 'SUPER_CRITICAL', label: 'SUPER_CRITICAL' },
              ]} />
            </Form.Item>
            <Form.Item label="Load from Template">
              <Select placeholder="Select a governance template" allowClear
                onChange={handleTemplateLoad}
                options={(templates || []).map(t => ({ value: t.id, label: t.name }))} />
            </Form.Item>

            <Divider>Control Parameters</Divider>
            <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
              <Form.Item name="max_iterations" label="Max Iterations">
                <InputNumber min={1} max={100} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="token_budget" label="Token Budget">
                <InputNumber min={0} step={1000} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="cost_budget" label="Cost Budget ($)">
                <InputNumber min={0} step={0.1} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="autonomy_tier" label="Autonomy Tier">
                <Select style={{ width: 140 }} options={[
                  { value: 'TIER_1', label: 'TIER_1 (Auto)' },
                  { value: 'TIER_2', label: 'TIER_2 (Review)' },
                  { value: 'TIER_3', label: 'TIER_3 (Manual)' },
                ]} />
              </Form.Item>
              <Form.Item name="bias_threshold" label="Bias Threshold">
                <InputNumber min={0} max={1} step={0.01} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="latency_target_ms" label="Latency Target (ms)">
                <InputNumber min={100} step={100} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="cvss_block_threshold" label="CVSS Block Threshold">
                <InputNumber min={0} max={10} step={0.1} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="pre_deploy_red_team" label="Pre-deploy Red Team" valuePropName="checked">
                <Switch />
              </Form.Item>
            </Space>

            {isWorkflow && (
              <>
                <Divider>Workflow Budget</Divider>
                <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
                  <Form.Item name="workflow_budget" label="Total Budget ($)">
                    <InputNumber min={0} step={1} style={{ width: 140 }} />
                  </Form.Item>
                  <Form.Item name="per_million_token_cost" label="Per Million Tokens ($)">
                    <InputNumber min={0} step={0.01} style={{ width: 160 }} />
                  </Form.Item>
                  <Form.Item name="budget_extension_limit" label="Extension Limit ($)">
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

        {/* Step 5: Review */}
        {step === 4 && (
          <Card title="Review & Submit">
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="Business Unit">{reviewData.bu}</Descriptions.Item>
              <Descriptions.Item label="Process">{reviewData.process_name}</Descriptions.Item>
              <Descriptions.Item label="Risk Level"><Tag color={
                reviewData.risk_level === 'CRITICAL' ? 'red' : reviewData.risk_level === 'HIGH' ? 'orange' : 'green'
              }>{reviewData.risk_level}</Tag></Descriptions.Item>
              <Descriptions.Item label="Agent Code">
                <Tag color="purple" style={{ fontFamily: 'monospace' }}>{(reviewData.agent_code || '').toUpperCase()}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Agent Name">{reviewData.agent_name}</Descriptions.Item>
              <Descriptions.Item label="Framework"><Tag color="blue">{reviewData.framework}</Tag></Descriptions.Item>
              <Descriptions.Item label="Repository" span={2}>
                <Text code style={{ fontSize: 11 }}>{reviewData.repo_url || 'None'}</Text>
              </Descriptions.Item>
              <Descriptions.Item label="Type">{isWorkflow ? 'Workflow' : 'Single Agent'}</Descriptions.Item>
              <Descriptions.Item label="Criticality"><Tag>{reviewData.criticality}</Tag></Descriptions.Item>
              <Descriptions.Item label="Max Iterations">{reviewData.max_iterations}</Descriptions.Item>
              <Descriptions.Item label="Cost Budget">${reviewData.cost_budget}</Descriptions.Item>
              <Descriptions.Item label="Token Budget">{reviewData.token_budget?.toLocaleString()}</Descriptions.Item>
              <Descriptions.Item label="Autonomy Tier">{reviewData.autonomy_tier}</Descriptions.Item>
            </Descriptions>

            {isWorkflow && reviewData.sub_agents?.length > 0 && (
              <>
                <Divider>Sub-Agents ({reviewData.sub_agents.length})</Divider>
                {reviewData.sub_agents.map((sa: any, i: number) => (
                  <Tag key={i} style={{ marginBottom: 4 }}>{sa.name || sa.id_suffix} ({sa.tier})</Tag>
                ))}
              </>
            )}

            <Alert type="info" message="Submitting will send this request for BU Head approval."
              showIcon style={{ marginTop: 16 }} />
          </Card>
        )}

        {/* Navigation */}
        <Space style={{ marginTop: 24 }}>
          {step > 0 && <Button onClick={() => setStep(s => s - 1)}>Previous</Button>}
          {step < 4 && <Button type="primary" onClick={() => setStep(s => s + 1)}>Next</Button>}
          {step === 4 && (
            <Button type="primary" size="large" onClick={handleSubmit}
              loading={submitOnboarding.isPending}>
              Submit for BU Head Approval
            </Button>
          )}
        </Space>
      </Form>
    </>
  );
}
