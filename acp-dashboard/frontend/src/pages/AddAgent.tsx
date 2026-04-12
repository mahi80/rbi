import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Typography, Card, Form, Input, InputNumber, Select, Radio, Switch, Button, message, Space } from 'antd';
import {
  PlusOutlined,
  MinusCircleOutlined,
} from '@ant-design/icons';
import { useRegisterAgent } from '../api/hooks/useRegisterAgent';
import { usePolicies } from '../api/hooks/usePolicies';
import { useAgents } from '../api/hooks/useAgents';

export default function AddAgent() {
  const [form] = Form.useForm();
  const [isWorkflow, setIsWorkflow] = useState(false);
  const navigate = useNavigate();
  const registerAgent = useRegisterAgent();
  const { data: policies } = usePolicies();
  const { data: agentData } = useAgents();
  const existingBUs = agentData?.global.bus || [];

  const handleSubmit = async () => {
    const values = await form.validateFields();
    const payload = {
      name: values.name,
      bu: values.bu,
      framework: values.framework,
      endpoint: values.endpoint || '',
      max_iterations: values.max_iterations,
      cost_budget: values.cost_budget,
      token_budget: values.token_budget,
      autonomy_tier: values.autonomy_tier,
      require_approval: values.require_approval || false,
      webhook_url: values.webhook_url || '',
      approval_timeout_hrs: values.approval_timeout_hrs,
      is_workflow: isWorkflow,
      sub_agents: isWorkflow ? (values.sub_agents || []) : [],
      policies: values.policies || [],
    };

    registerAgent.mutate(payload, {
      onSuccess: () => {
        message.success('Agent registered successfully');
        navigate('/agents');
      },
      onError: (err: any) => {
        if (err?.response?.status === 409) {
          message.error('Agent code already exists. Choose a different code.');
        } else {
          message.error(err?.response?.data?.error || 'Registration failed');
        }
      },
    });
  };

  return (
    <>
      <Typography.Title level={3}>Register New Agent</Typography.Title>

      <Form form={form} layout="vertical" style={{ maxWidth: 800 }} initialValues={{
        framework: 'LangGraph', autonomy_tier: 'TIER_2', bu: 'default',
        max_iterations: 15, cost_budget: 1.0, token_budget: 50000, approval_timeout_hrs: 24,
      }}>
        {/* Basic Info */}
        <Card title="Basic Information" style={{ marginBottom: 16 }}>
          <Form.Item name="name" label="Agent Name" rules={[{ required: true, message: 'Agent name is required' }]}>
            <Input placeholder="e.g. jindal-nl2sparql" />
          </Form.Item>
          <Form.Item name="bu" label="Business Unit">
            <Select
              showSearch
              allowClear
              placeholder="Select or type BU"
              options={[...existingBUs.map(b => ({ value: b, label: b })), { value: 'default', label: 'default' }]}
            />
          </Form.Item>
          <Form.Item name="framework" label="Framework">
            <Select options={[
              { value: 'LangGraph', label: 'LangGraph' },
              { value: 'LangChain', label: 'LangChain' },
              { value: 'CrewAI', label: 'CrewAI' },
              { value: 'AutoGen', label: 'AutoGen' },
              { value: 'Custom', label: 'Custom' },
            ]} />
          </Form.Item>
          <Form.Item name="endpoint" label="Endpoint URL"><Input placeholder="http://..." /></Form.Item>
        </Card>

        {/* Governance Config */}
        <Card title="Governance Configuration" style={{ marginBottom: 16 }}>
          <Form.Item name="autonomy_tier" label="Autonomy Tier">
            <Radio.Group>
              <Radio.Button value="TIER_1">TIER_1 (Auto)</Radio.Button>
              <Radio.Button value="TIER_2">TIER_2 (Review)</Radio.Button>
              <Radio.Button value="TIER_3">TIER_3 (Manual)</Radio.Button>
            </Radio.Group>
          </Form.Item>
          <Form.Item name="max_iterations" label="Max Iterations"><InputNumber min={1} max={100} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="cost_budget" label="Cost Budget (USD)"><InputNumber min={0} step={0.1} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="token_budget" label="Token Budget"><InputNumber min={0} step={1000} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="require_approval" label="Require Approval" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item name="webhook_url" label="Approval Webhook URL"><Input placeholder="https://..." /></Form.Item>
          <Form.Item name="approval_timeout_hrs" label="Approval Timeout (hours)"><InputNumber min={1} max={168} style={{ width: '100%' }} /></Form.Item>
        </Card>

        {/* Policies */}
        <Card title="Policies" style={{ marginBottom: 16 }}>
          <Form.Item name="policies" label="Apply Global Policies">
            <Select
              mode="multiple"
              placeholder="Select policies to apply"
              options={(policies || []).filter(p => p.enabled).map(p => ({ value: p.id, label: `${p.name} (${p.severity})` }))}
            />
          </Form.Item>
        </Card>

        {/* Workflow / Sub-agents */}
        <Card title="Workflow Configuration" style={{ marginBottom: 16 }}>
          <Form.Item label="Is Workflow?">
            <Switch checked={isWorkflow} onChange={setIsWorkflow} />
          </Form.Item>
          {isWorkflow && (
            <Form.List name="sub_agents">
              {(fields, { add, remove }) => (
                <>
                  {fields.map(({ key, name, ...restField }) => (
                    <Space key={key} style={{ display: 'flex', marginBottom: 8 }} align="baseline">
                      <Form.Item {...restField} name={[name, 'name']} rules={[{ required: true, message: 'Name required' }]}>
                        <Input placeholder="Sub-agent name" />
                      </Form.Item>
                      <Form.Item {...restField} name={[name, 'tier']} initialValue="TIER_1">
                        <Select style={{ width: 120 }} options={[{ value: 'TIER_1' }, { value: 'TIER_2' }, { value: 'TIER_3' }]} />
                      </Form.Item>
                      <Form.Item {...restField} name={[name, 'budget']} initialValue={0.5}>
                        <InputNumber placeholder="Budget" min={0} step={0.1} />
                      </Form.Item>
                      <Form.Item {...restField} name={[name, 'role']} initialValue="Worker">
                        <Input placeholder="Role" style={{ width: 100 }} />
                      </Form.Item>
                      <MinusCircleOutlined onClick={() => remove(name)} />
                    </Space>
                  ))}
                  <Button type="dashed" onClick={() => add()} block icon={<PlusOutlined />}>Add Sub-Agent</Button>
                </>
              )}
            </Form.List>
          )}
        </Card>

        <Button type="primary" size="large" onClick={handleSubmit} loading={registerAgent.isPending} block>
          Register Agent
        </Button>
      </Form>
    </>
  );
}
