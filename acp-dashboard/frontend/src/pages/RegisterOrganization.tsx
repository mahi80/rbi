import { useState, useEffect } from 'react';
import {
  Typography, Card, Form, Input, InputNumber, Button, Space, Table, Tag, Modal,
  Select, Popconfirm, message, Divider, Row, Col, Alert, Tooltip,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, BankOutlined, ApartmentOutlined,
  DollarOutlined, SaveOutlined, QuestionCircleOutlined,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

const { Title, Text } = Typography;

interface BUConfig {
  name: string;
  code: string;
  cost_center: string;
  annual_budget: number;
  currency: string;
  region: string;
  processes: ProcessConfig[];
}

interface ProcessConfig {
  name: string;
  code: string;
  owner_email: string;
  risk_default: string;
  budget_per_agent: number;
  sub_processes: string[];
}

function HelpTip({ text }: { text: string }) {
  return (
    <Tooltip title={text}>
      <QuestionCircleOutlined style={{ color: '#9096ab', marginLeft: 4 }} />
    </Tooltip>
  );
}

export default function RegisterOrganization() {
  const qc = useQueryClient();
  const [addBUOpen, setAddBUOpen] = useState(false);
  const [addProcessOpen, setAddProcessOpen] = useState(false);
  const [selectedBU, setSelectedBU] = useState<string | null>(null);
  const [buForm] = Form.useForm();
  const [processForm] = Form.useForm();
  const [orgForm] = Form.useForm();

  const { data: config, isLoading } = useQuery<any>({
    queryKey: ['enterprise-config'],
    queryFn: () => api.get('/api/enterprise/config').then(r => r.data).catch(() => ({})),
    retry: false,
  });

  const saveConfig = useMutation({
    mutationFn: (newConfig: any) => api.post('/api/enterprise/config', newConfig),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['enterprise-config'] }); message.success('Organization configuration saved'); },
    onError: () => message.error('Save failed'),
  });

  const bus: BUConfig[] = config?.business_units || [];
  const frameworks: string[] = config?.frameworks || [];
  const orgName = config?.organization_name || '';
  const orgIndustry = config?.industry || '';

  const handleAddBU = () => {
    const values = buForm.getFieldsValue();
    if (!values.name || !values.code) { message.warning('BU Name and Code are required'); return; }
    const updated = {
      ...config,
      business_units: [...bus, {
        name: values.name,
        code: values.code.toUpperCase(),
        cost_center: values.cost_center || '',
        annual_budget: values.annual_budget || 0,
        currency: values.currency || 'USD',
        region: values.region || 'IN',
        processes: [],
      }],
    };
    saveConfig.mutate(updated);
    buForm.resetFields();
    setAddBUOpen(false);
  };

  const handleDeleteBU = (buName: string) => {
    const updated = { ...config, business_units: bus.filter(b => b.name !== buName) };
    saveConfig.mutate(updated);
  };

  const handleAddProcess = () => {
    const values = processForm.getFieldsValue();
    if (!values.name || !values.code || !selectedBU) { message.warning('All fields required'); return; }
    const updated = {
      ...config,
      business_units: bus.map(b => {
        if (b.name !== selectedBU) return b;
        return {
          ...b,
          processes: [...(b.processes || []), {
            name: values.name,
            code: values.code.toUpperCase(),
            owner_email: values.owner_email || '',
            risk_default: values.risk_default || 'MEDIUM',
            budget_per_agent: values.budget_per_agent || 5.0,
            sub_processes: (values.sub_processes || '').split(',').map((s: string) => s.trim()).filter(Boolean),
          }],
        };
      }),
    };
    saveConfig.mutate(updated);
    processForm.resetFields();
    setAddProcessOpen(false);
  };

  const handleDeleteProcess = (buName: string, procName: string) => {
    const updated = {
      ...config,
      business_units: bus.map(b => {
        if (b.name !== buName) return b;
        return { ...b, processes: (b.processes || []).filter(p => p.name !== procName) };
      }),
    };
    saveConfig.mutate(updated);
  };

  const handleSaveOrg = () => {
    const values = orgForm.getFieldsValue();
    const updated = { ...config, organization_name: values.org_name, industry: values.industry };
    saveConfig.mutate(updated);
  };

  const buColumns = [
    { title: 'Business Unit', dataIndex: 'name', key: 'name', render: (v: string) => <strong>{v}</strong> },
    { title: 'Code', dataIndex: 'code', key: 'code', render: (v: string) => <Tag color="purple" style={{ fontFamily: 'monospace' }}>{v}</Tag> },
    { title: 'Cost Center', dataIndex: 'cost_center', key: 'cc', render: (v: string) => v || '—' },
    { title: 'Annual Budget', dataIndex: 'annual_budget', key: 'budget',
      render: (v: number, r: BUConfig) => v ? `${r.currency || '$'}${v.toLocaleString()}` : '—' },
    { title: 'Region', dataIndex: 'region', key: 'region',
      render: (v: string) => <Tag>{v || 'Global'}</Tag> },
    { title: 'Processes', key: 'procs',
      render: (_: unknown, r: BUConfig) => <Tag color="blue">{(r.processes || []).length}</Tag> },
    { title: 'Actions', key: 'actions', width: 120, render: (_: unknown, r: BUConfig) => (
      <Space>
        <Button size="small" type="link" onClick={() => { setSelectedBU(r.name); setAddProcessOpen(true); }}>+ Process</Button>
        <Popconfirm title={`Delete ${r.name}?`} onConfirm={() => handleDeleteBU(r.name)}>
          <Button size="small" type="text" danger icon={<DeleteOutlined />} />
        </Popconfirm>
      </Space>
    )},
  ];

  return (
    <>
      <Title level={3}><BankOutlined style={{ marginRight: 8 }} /> Register Organization</Title>
      <Text type="secondary" style={{ display: 'block', marginBottom: 16 }}>
        Configure your enterprise structure. Business Units, Processes, Cost Centers, and Budgets defined here
        will be used in the Agent Onboarding wizard.
      </Text>

      {/* ── Organization Info ── */}
      <Card title="Organization Details" size="small" style={{ marginBottom: 16 }}>
        <Form form={orgForm} layout="inline" initialValues={{ org_name: orgName, industry: orgIndustry }}>
          <Form.Item name="org_name" label="Organization Name">
            <Input placeholder="e.g. State Bank of India" style={{ width: 300 }} />
          </Form.Item>
          <Form.Item name="industry" label="Industry">
            <Select style={{ width: 200 }} placeholder="Select industry" options={[
              { value: 'banking', label: 'Banking & Financial Services' },
              { value: 'insurance', label: 'Insurance' },
              { value: 'manufacturing', label: 'Manufacturing' },
              { value: 'healthcare', label: 'Healthcare' },
              { value: 'government', label: 'Government' },
              { value: 'telecom', label: 'Telecom' },
              { value: 'retail', label: 'Retail & E-Commerce' },
              { value: 'technology', label: 'Technology' },
              { value: 'other', label: 'Other' },
            ]} />
          </Form.Item>
          <Form.Item>
            <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveOrg}>Save</Button>
          </Form.Item>
        </Form>
      </Card>

      {/* ── Business Units ── */}
      <Card title={
        <Space>
          <ApartmentOutlined /> Business Units ({bus.length})
          <Button type="primary" size="small" icon={<PlusOutlined />} onClick={() => setAddBUOpen(true)}>Add BU</Button>
        </Space>
      } style={{ marginBottom: 16 }}>
        <Table<BUConfig> dataSource={bus} columns={buColumns} rowKey="name" size="small"
          pagination={false} locale={{ emptyText: 'No business units configured. Click "Add BU" to create your first one.' }}
          expandable={{
            expandedRowRender: (bu) => (
              <div style={{ padding: '8px 0' }}>
                <Text strong>Processes in {bu.name}:</Text>
                {(bu.processes || []).length === 0 ? (
                  <div style={{ color: '#9096ab', marginTop: 8 }}>No processes. Click "+ Process" to add one.</div>
                ) : (
                  <Table size="small" dataSource={bu.processes} rowKey="name" pagination={false} style={{ marginTop: 8 }}
                    columns={[
                      { title: 'Process', dataIndex: 'name', key: 'name', render: (v: string) => <strong>{v}</strong> },
                      { title: 'Code', dataIndex: 'code', key: 'code', render: (v: string) => <Tag style={{ fontFamily: 'monospace' }}>{v}</Tag> },
                      { title: 'Owner', dataIndex: 'owner_email', key: 'owner', render: (v: string) => v || '—' },
                      { title: 'Default Risk', dataIndex: 'risk_default', key: 'risk',
                        render: (v: string) => <Tag color={v === 'CRITICAL' ? 'red' : v === 'HIGH' ? 'orange' : 'green'}>{v || 'MEDIUM'}</Tag> },
                      { title: 'Budget/Agent', dataIndex: 'budget_per_agent', key: 'budget',
                        render: (v: number) => v ? `$${v}` : '—' },
                      { title: 'Sub-Processes', dataIndex: 'sub_processes', key: 'subs',
                        render: (v: string[]) => (v || []).map(s => <Tag key={s} style={{ fontSize: 11 }}>{s}</Tag>) },
                      { title: '', key: 'del', width: 40, render: (_: unknown, p: ProcessConfig) => (
                        <Popconfirm title={`Delete ${p.name}?`} onConfirm={() => handleDeleteProcess(bu.name, p.name)}>
                          <Button size="small" type="text" danger icon={<DeleteOutlined />} />
                        </Popconfirm>
                      )},
                    ]} />
                )}
              </div>
            ),
          }} />
      </Card>

      <Alert type="info" message="These settings are used in the Onboard Agent wizard. BU dropdown, Process dropdown, Sub-Process dropdown, cost budgets, and risk defaults all pull from this configuration." />

      {/* ── Add BU Modal ── */}
      <Modal title="Add Business Unit" open={addBUOpen} onCancel={() => setAddBUOpen(false)}
        onOk={handleAddBU} okText="Add Business Unit" confirmLoading={saveConfig.isPending}>
        <Form form={buForm} layout="vertical">
          <Form.Item name="name" label="BU Name" rules={[{ required: true }]}>
            <Input placeholder="e.g. Lending" />
          </Form.Item>
          <Form.Item name="code" label={<>BU Code <HelpTip text="3-4 letter uppercase code used in agent code generation. E.g. LND, WLT, MFG" /></>} rules={[{ required: true }]}>
            <Input placeholder="e.g. LND" maxLength={5} style={{ textTransform: 'uppercase' }} />
          </Form.Item>
          <Form.Item name="cost_center" label={<>Cost Center <HelpTip text="Your enterprise cost center code for budget tracking and chargeback" /></>}>
            <Input placeholder="e.g. CC-4500-LND" />
          </Form.Item>
          <Form.Item name="annual_budget" label={<>Annual AI Budget <HelpTip text="Total annual budget allocated for AI agents in this BU. Used for cost tracking and alerts." /></>}>
            <InputNumber min={0} step={1000} style={{ width: '100%' }} prefix="$" placeholder="e.g. 100000" />
          </Form.Item>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="currency" label="Currency" initialValue="USD">
                <Select options={[{ value: 'USD' }, { value: 'INR' }, { value: 'EUR' }, { value: 'GBP' }]} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="region" label={<>Data Region <HelpTip text="Data residency region for Q26 enforcement. IN=India (RBI), EU=Europe (GDPR), UK, US" /></>} initialValue="IN">
                <Select options={[
                  { value: 'IN', label: 'India (RBI)' },
                  { value: 'EU', label: 'Europe (GDPR)' },
                  { value: 'UK', label: 'United Kingdom' },
                  { value: 'US', label: 'United States' },
                  { value: 'GLOBAL', label: 'Global' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>

      {/* ── Add Process Modal ── */}
      <Modal title={`Add Process to ${selectedBU}`} open={addProcessOpen} onCancel={() => setAddProcessOpen(false)}
        onOk={handleAddProcess} okText="Add Process" confirmLoading={saveConfig.isPending}>
        <Form form={processForm} layout="vertical">
          <Form.Item name="name" label="Process Name" rules={[{ required: true }]}>
            <Input placeholder="e.g. Investment Advisory" />
          </Form.Item>
          <Form.Item name="code" label={<>Process Code <HelpTip text="3-4 letter code for agent code generation. E.g. ADV, LPN, QCL" /></>} rules={[{ required: true }]}>
            <Input placeholder="e.g. ADV" maxLength={5} style={{ textTransform: 'uppercase' }} />
          </Form.Item>
          <Form.Item name="owner_email" label="Process Owner Email">
            <Input placeholder="e.g. bu.head@company.com" />
          </Form.Item>
          <Form.Item name="risk_default" label={<>Default Risk Level <HelpTip text="Default risk level for agents in this process. Can be overridden during onboarding." /></>} initialValue="MEDIUM">
            <Select options={[
              { value: 'LOW', label: 'LOW' },
              { value: 'MEDIUM', label: 'MEDIUM' },
              { value: 'HIGH', label: 'HIGH' },
              { value: 'CRITICAL', label: 'CRITICAL' },
            ]} />
          </Form.Item>
          <Form.Item name="budget_per_agent" label={<>Budget per Agent ($) <HelpTip text="Default cost budget assigned to each agent in this process." /></>} initialValue={5.0}>
            <InputNumber min={0} step={0.5} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="sub_processes" label={<>Sub-Processes <HelpTip text="Comma-separated list of sub-processes. E.g. Portfolio Analysis, Risk Assessment, Client Onboarding" /></>}>
            <Input.TextArea rows={2} placeholder="e.g. Portfolio Analysis, Risk Assessment, Client Onboarding" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
