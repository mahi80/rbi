import { useState } from 'react';
import {
  Typography, Card, Form, Input, InputNumber, Button, Space, Table, Tag, Modal,
  Select, message, Divider, Row, Col, Alert, Tooltip, Switch, Upload, Avatar,
  Collapse,
} from 'antd';
import {
  PlusOutlined, BankOutlined, ApartmentOutlined, SaveOutlined, QuestionCircleOutlined,
  UploadOutlined, PictureOutlined, ThunderboltFilled,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';
import { useOrgDraft } from '../store/useOrgDraft';
import { useGuideStore } from '../store/useGuideStore';

// The /organization industry select uses slightly different codes than
// the synthesizer's industry pills (e.g. "banking" vs "bank"). This map
// normalises the synthesizer codes to the form's option values.
const INDUSTRY_CODE_MAP: Record<string, string> = {
  bank: 'banking',
  nbfc: 'banking',
  insurance: 'insurance',
  fintech: 'banking',
  healthcare: 'healthcare',
  manufacturing: 'manufacturing',
  tech: 'technology',
  govt: 'government',
  other: 'other',
};

const { Title, Text } = Typography;

interface BUConfig {
  name: string;
  code: string;
  cost_center: string;
  annual_budget: number;
  currency: string;
  region: string;
  active: boolean;
  processes: ProcessConfig[];
}

interface ProcessConfig {
  name: string;
  code: string;
  owner_email: string;
  risk_default: string;
  budget_per_agent: number;
  active: boolean;
  sub_processes: string[];
}

function HelpTip({ text }: { text: string }) {
  return <Tooltip title={text}><QuestionCircleOutlined style={{ color: '#9096ab', marginLeft: 4 }} /></Tooltip>;
}

export default function RegisterOrganization() {
  const qc = useQueryClient();
  const [addBUOpen, setAddBUOpen] = useState(false);
  const [addProcessOpen, setAddProcessOpen] = useState(false);
  const [selectedBU, setSelectedBU] = useState<string | null>(null);
  const [buForm] = Form.useForm();
  const [processForm] = Form.useForm();
  const [orgForm] = Form.useForm();

  const { data: config } = useQuery<any>({
    queryKey: ['enterprise-config'],
    queryFn: () => api.get('/api/enterprise/config').then(r => r.data).catch(() => ({})),
    retry: false,
  });

  // Used by toggleBU to count running agents under a BU before deactivation —
  // shows a warning modal if any are running, since deactivation is not enforced
  // server-side (existing agents continue to run, only the wizard hides the BU).
  const { data: agentsResp } = useQuery<{ agents?: Array<{ bu?: string; status?: string }> }>({
    queryKey: ['agents-for-bu-toggle'],
    queryFn: () => api.get('/api/agents').then(r => r.data).catch(() => ({ agents: [] })),
    retry: false,
  });
  const allAgents = agentsResp?.agents || [];

  const saveConfig = useMutation({
    mutationFn: (newConfig: any) => api.post('/api/enterprise/config', newConfig),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['enterprise-config'] }); message.success('Configuration saved'); },
    onError: () => message.error('Save failed'),
  });

  const bus: BUConfig[] = (config?.business_units || []).map((b: any) => ({ ...b, active: b.active !== false }));
  const orgName = config?.organization_name || '';
  const orgIndustry = config?.industry || '';

  // ── Q smart-interview org draft consumer (Phase 3) ──
  const orgDraft = useOrgDraft((s) => s.draft);
  const orgDraftReasoning = useOrgDraft((s) => s.reasoning);
  const orgDraftProfile = useOrgDraft((s) => s.profile);
  const clearOrgDraft = useOrgDraft((s) => s.clearDraft);

  const applyOrgDraft = () => {
    if (!orgDraft) return;
    // Merge Q's draft into the existing config — keep any BUs the user
    // already added (de-duped on name), pull in starter BUs the user
    // doesn't have. Industry uses the normalised code so the form's
    // Select displays the right label.
    const existingBuNames = new Set((config?.business_units || []).map((b: any) => (b.name || '').toLowerCase()));
    const mergedBUs = [
      ...(config?.business_units || []),
      ...(orgDraft.starter_business_units || []).filter(
        (sb) => !existingBuNames.has((sb.name || '').toLowerCase()),
      ),
    ];
    const merged = {
      ...(config || {}),
      organization_name: orgDraft.organization_name || config?.organization_name,
      industry: INDUSTRY_CODE_MAP[orgDraft.industry || 'other'] || orgDraft.industry,
      jurisdictions: orgDraft.regions || config?.jurisdictions,
      compliance_frameworks: orgDraft.compliance_frameworks || config?.compliance_frameworks,
      primary_regulator: orgDraft.primary_regulator || config?.primary_regulator,
      business_units: mergedBUs,
    };
    saveConfig.mutate(merged);
    orgForm.setFieldsValue({
      org_name: merged.organization_name,
      industry: merged.industry,
    });
    clearOrgDraft();
    message.success("Q's organisation draft applied — review and refine the BUs as needed.");
  };

  // ── BU Actions ──
  const handleAddBU = () => {
    const v = buForm.getFieldsValue();
    if (!v.name || !v.code) { message.warning('BU Name and Code required'); return; }
    const updated = { ...config, business_units: [...bus, {
      name: v.name, code: v.code.toUpperCase(), cost_center: v.cost_center || '',
      annual_budget: v.annual_budget || 0, currency: v.currency || 'USD',
      region: v.region || 'IN', active: true, processes: [],
    }] };
    saveConfig.mutate(updated);
    buForm.resetFields();
    setAddBUOpen(false);
  };

  const toggleBU = (buName: string) => {
    const target = bus.find(b => b.name === buName);
    if (!target) return;
    const willDeactivate = target.active;
    const persist = () => {
      const updated = { ...config, business_units: bus.map(b =>
        b.name === buName ? { ...b, active: !b.active } : b
      ) };
      saveConfig.mutate(updated);
    };
    if (willDeactivate) {
      const runningCount = allAgents.filter((a) =>
        (a.bu || '').toLowerCase() === buName.toLowerCase() &&
        (a.status || '').toUpperCase() === 'RUNNING'
      ).length;
      if (runningCount > 0) {
        Modal.confirm({
          title: `Deactivate "${buName}"?`,
          content: (
            <div>
              <p style={{ marginBottom: 8 }}>
                <strong>{runningCount} running agent{runningCount === 1 ? ' is' : 's are'} currently under this BU.</strong>
              </p>
              <p style={{ marginBottom: 0, color: '#64748b' }}>
                Deactivation only hides this BU from the Onboard Agent wizard — existing agents continue to run, heartbeat, and incur cost. To stop them, pause each agent individually from its monitor page.
              </p>
            </div>
          ),
          okText: 'Deactivate anyway',
          okButtonProps: { danger: true },
          cancelText: 'Cancel',
          onOk: persist,
        });
        return;
      }
    }
    persist();
  };

  // ── Process Actions ──
  const handleAddProcess = () => {
    const v = processForm.getFieldsValue();
    if (!v.name || !v.code || !selectedBU) { message.warning('All fields required'); return; }
    const updated = { ...config, business_units: bus.map(b => {
      if (b.name !== selectedBU) return b;
      return { ...b, processes: [...(b.processes || []), {
        name: v.name, code: v.code.toUpperCase(), owner_email: v.owner_email || '',
        risk_default: v.risk_default || 'MEDIUM', budget_per_agent: v.budget_per_agent || 5.0,
        active: true,
        sub_processes: (v.sub_processes || '').split(',').map((s: string) => s.trim()).filter(Boolean),
      }] };
    }) };
    saveConfig.mutate(updated);
    processForm.resetFields();
    setAddProcessOpen(false);
  };

  const toggleProcess = (buName: string, procName: string) => {
    const updated = { ...config, business_units: bus.map(b => {
      if (b.name !== buName) return b;
      return { ...b, processes: (b.processes || []).map(p =>
        p.name === procName ? { ...p, active: !p.active } : p
      ) };
    }) };
    saveConfig.mutate(updated);
  };

  const handleSaveOrg = () => {
    const v = orgForm.getFieldsValue();
    saveConfig.mutate({ ...config, organization_name: v.org_name, industry: v.industry });
  };

  // ── Table columns ──
  const buColumns = [
    { title: 'Business Unit', dataIndex: 'name', key: 'name',
      render: (v: string, r: BUConfig) => <Text strong style={{ color: r.active ? undefined : '#9096ab' }}>{v}</Text> },
    { title: 'Code', dataIndex: 'code', key: 'code',
      render: (v: string) => <Tag color="purple" style={{ fontFamily: 'monospace' }}>{v}</Tag> },
    { title: 'Cost Center', dataIndex: 'cost_center', key: 'cc', render: (v: string) => v || '—' },
    { title: 'Budget', dataIndex: 'annual_budget', key: 'budget',
      render: (v: number, r: BUConfig) => v ? `${r.currency || '$'}${v.toLocaleString()}` : '—' },
    { title: 'Region', dataIndex: 'region', key: 'region', render: (v: string) => <Tag>{v || 'Global'}</Tag> },
    { title: 'Processes', key: 'procs',
      render: (_: unknown, r: BUConfig) => {
        const active = (r.processes || []).filter(p => p.active !== false).length;
        const total = (r.processes || []).length;
        return <Tag color="blue">{active}/{total}</Tag>;
      } },
    { title: 'Status', key: 'status',
      render: (_: unknown, r: BUConfig) => (
        <Switch size="small" checked={r.active} onChange={() => toggleBU(r.name)}
          checkedChildren="Active" unCheckedChildren="Inactive" />
      ) },
    { title: '', key: 'add', width: 90,
      render: (_: unknown, r: BUConfig) => (
        <Button size="small" type="link" disabled={!r.active}
          onClick={() => { setSelectedBU(r.name); setAddProcessOpen(true); }}>+ Process</Button>
      ) },
  ];

  return (
    <>
      <Title level={3}><BankOutlined style={{ marginRight: 8 }} /> Register Organization</Title>
      <Text type="secondary" style={{ display: 'block', marginBottom: 16 }}>
        Configure your enterprise structure. Only <strong>active</strong> BUs and Processes appear in the Agent Onboarding wizard.
        Deactivated items are preserved for audit trail but hidden from new onboarding.
      </Text>

      {/* Q smart-interview draft banner. Renders only when the user landed
          here from the org-setup interview (orgDraft is non-null). */}
      {orgDraft && (
        <Alert
          type="info"
          showIcon
          icon={<ThunderboltFilled style={{ color: '#6366f1' }} />}
          style={{
            marginBottom: 16,
            background: 'rgba(99, 102, 241, 0.08)',
            border: '1px solid rgba(99, 102, 241, 0.4)',
          }}
          message={
            <Space>
              <span style={{ fontWeight: 600 }}>
                Q drafted your organisation setup
              </span>
              {orgDraftProfile && (
                <Tag color="purple" style={{ margin: 0 }}>
                  {orgDraftProfile} org
                </Tag>
              )}
              <Tag color="blue" style={{ margin: 0 }}>
                {(orgDraft.starter_business_units || []).length} starter BUs
              </Tag>
              <Tag color="cyan" style={{ margin: 0 }}>
                {(orgDraft.compliance_frameworks || []).length} frameworks
              </Tag>
            </Space>
          }
          description={
            <div>
              <div style={{ fontSize: 12, color: '#475569', marginBottom: 6 }}>
                Apply Q's draft to pre-fill industry, frameworks, and starter BUs in one click — or dismiss and configure manually.
              </div>
              {orgDraftReasoning.length > 0 && (
                <Collapse
                  size="small"
                  ghost
                  items={[{
                    key: 'why',
                    label: <span style={{ fontSize: 12, color: '#6366f1' }}>Why these settings?</span>,
                    children: (
                      <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, lineHeight: 1.5 }}>
                        {orgDraftReasoning.map((r, i) => (
                          <li key={i} style={{ marginBottom: 4 }}>{r.why}</li>
                        ))}
                      </ul>
                    ),
                  }]}
                />
              )}
              <Space style={{ marginTop: 6 }}>
                <Button type="primary" size="small" onClick={applyOrgDraft}>
                  Apply Q's draft
                </Button>
                <Button
                  size="small"
                  type="link"
                  onClick={() => {
                    clearOrgDraft();
                    useGuideStore.getState().setActiveTab('guide');
                    window.dispatchEvent(new CustomEvent('q:auto-open', { detail: { tab: 'guide' } }));
                  }}
                  style={{ padding: 0 }}
                >
                  🪄 Re-run interview
                </Button>
                <Button
                  size="small"
                  type="link"
                  onClick={clearOrgDraft}
                  style={{ padding: 0, color: '#94a3b8' }}
                >
                  Dismiss
                </Button>
              </Space>
            </div>
          }
        />
      )}

      {/* Org Info */}
      <Card title="Organization Profile" size="small" style={{ marginBottom: 16 }}>
        <Row gutter={24} align="middle">
          <Col flex="none">
            <div style={{ textAlign: 'center' }}>
              {config?.logo_url ? (
                <Avatar src={config.logo_url} size={80} shape="square" style={{ borderRadius: 12, border: '2px solid #e8e8ec' }} />
              ) : (
                <Avatar icon={<BankOutlined />} size={80} shape="square"
                  style={{ borderRadius: 12, background: '#6366f1', fontSize: 32 }} />
              )}
              <div style={{ marginTop: 8 }}>
                <Upload
                  accept="image/*"
                  showUploadList={false}
                  beforeUpload={(file) => {
                    const reader = new FileReader();
                    reader.onload = (e) => {
                      const dataUrl = e.target?.result as string;
                      saveConfig.mutate({ ...config, logo_url: dataUrl });
                    };
                    reader.readAsDataURL(file);
                    return false;
                  }}
                >
                  <Button size="small" icon={<UploadOutlined />} type="link">
                    {config?.logo_url ? 'Change Logo' : 'Upload Logo'}
                  </Button>
                </Upload>
              </div>
            </div>
          </Col>
          <Col flex="auto">
            <Form form={orgForm} layout="vertical" initialValues={{ org_name: orgName, industry: orgIndustry }}>
              <Row gutter={16}>
                <Col span={12}>
                  <Form.Item name="org_name" label="Organization Name" style={{ marginBottom: 12 }}>
                    <Input placeholder="e.g. ITC Limited" style={{ fontSize: 16, fontWeight: 600 }} />
                  </Form.Item>
                </Col>
                <Col span={8}>
                  <Form.Item name="industry" label="Industry" style={{ marginBottom: 12 }}>
                    <Select placeholder="Select industry" options={[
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
                </Col>
                <Col span={4} style={{ display: 'flex', alignItems: 'center', paddingTop: 8 }}>
                  <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveOrg}>Save</Button>
                </Col>
              </Row>
            </Form>
          </Col>
        </Row>
      </Card>

      {/* Business Units */}
      <Card title={<Space><ApartmentOutlined /> Business Units ({bus.filter(b => b.active).length} active / {bus.length} total)
        <Button type="primary" size="small" icon={<PlusOutlined />} onClick={() => setAddBUOpen(true)}>Add BU</Button>
      </Space>} style={{ marginBottom: 16 }}>
        <Table<BUConfig> dataSource={bus} columns={buColumns} rowKey="name" size="small"
          pagination={false} rowClassName={r => r.active ? '' : 'ant-table-row-inactive'}
          locale={{ emptyText: 'No business units. Click "Add BU" to start.' }}
          expandable={{
            expandedRowRender: (bu) => (
              <div style={{ padding: '8px 0' }}>
                <Text strong>Processes in {bu.name}:</Text>
                {(bu.processes || []).length === 0 ? (
                  <div style={{ color: '#9096ab', marginTop: 8 }}>No processes. Click "+ Process" to add one.</div>
                ) : (
                  <Table size="small" dataSource={bu.processes.map(p => ({ ...p, active: p.active !== false }))} rowKey="name" pagination={false} style={{ marginTop: 8 }}
                    rowClassName={r => (r as any).active ? '' : 'ant-table-row-inactive'}
                    columns={[
                      { title: 'Process', dataIndex: 'name', key: 'name',
                        render: (v: string, r: any) => <Text strong style={{ color: r.active ? undefined : '#9096ab' }}>{v}</Text> },
                      { title: 'Code', dataIndex: 'code', key: 'code', render: (v: string) => <Tag style={{ fontFamily: 'monospace' }}>{v}</Tag> },
                      { title: 'Owner', dataIndex: 'owner_email', key: 'owner', render: (v: string) => v || '—' },
                      { title: 'Risk', dataIndex: 'risk_default', key: 'risk',
                        render: (v: string) => <Tag color={v === 'CRITICAL' ? 'red' : v === 'HIGH' ? 'orange' : 'green'}>{v || 'MEDIUM'}</Tag> },
                      { title: '$/Agent', dataIndex: 'budget_per_agent', key: 'budget', render: (v: number) => v ? `$${v}` : '—' },
                      { title: 'Sub-Processes', dataIndex: 'sub_processes', key: 'subs',
                        render: (v: string[]) => (v || []).map(s => <Tag key={s} style={{ fontSize: 11 }}>{s}</Tag>) },
                      { title: 'Status', key: 'status',
                        render: (_: unknown, p: any) => (
                          <Switch size="small" checked={p.active} onChange={() => toggleProcess(bu.name, p.name)}
                            checkedChildren="Active" unCheckedChildren="Off" />
                        ) },
                    ]} />
                )}
              </div>
            ),
          }} />
      </Card>

      <Alert type="info" message="Active BUs and Processes appear in the Onboard Agent wizard. Deactivated items are preserved for audit trail and historical reports." />

      {/* Add BU Modal */}
      <Modal title="Add Business Unit" open={addBUOpen} onCancel={() => setAddBUOpen(false)}
        onOk={handleAddBU} okText="Add Business Unit" confirmLoading={saveConfig.isPending}>
        <Form form={buForm} layout="vertical">
          <Form.Item name="name" label="BU Name" rules={[{ required: true }]}><Input placeholder="e.g. Lending" /></Form.Item>
          <Form.Item name="code" label={<>BU Code <HelpTip text="3-4 letter code for agent code generation. E.g. LND, WLT, MFG" /></>} rules={[{ required: true }]}>
            <Input placeholder="e.g. LND" maxLength={5} style={{ textTransform: 'uppercase' }} />
          </Form.Item>
          <Form.Item name="cost_center" label={<>Cost Center <HelpTip text="Enterprise cost center for budget tracking and chargeback" /></>}>
            <Input placeholder="e.g. CC-4500-LND" />
          </Form.Item>
          <Form.Item name="annual_budget" label={<>Annual AI Budget <HelpTip text="Total annual budget for AI agents in this BU" /></>}>
            <InputNumber min={0} step={1000} style={{ width: '100%' }} placeholder="e.g. 100000" />
          </Form.Item>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="currency" label="Currency" initialValue="USD">
                <Select options={[{ value: 'USD' }, { value: 'INR' }, { value: 'EUR' }, { value: 'GBP' }]} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="region" label={<>Data Region <HelpTip text="Q26 Data Residency: IN=India (RBI), EU=Europe (GDPR), UK, US" /></>} initialValue="IN">
                <Select options={[
                  { value: 'IN', label: 'India (RBI)' }, { value: 'EU', label: 'Europe (GDPR)' },
                  { value: 'UK', label: 'United Kingdom' }, { value: 'US', label: 'United States' },
                  { value: 'GLOBAL', label: 'Global' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>

      {/* Add Process Modal */}
      <Modal title={`Add Process to ${selectedBU}`} open={addProcessOpen} onCancel={() => setAddProcessOpen(false)}
        onOk={handleAddProcess} okText="Add Process" confirmLoading={saveConfig.isPending}>
        <Form form={processForm} layout="vertical">
          <Form.Item name="name" label="Process Name" rules={[{ required: true }]}><Input placeholder="e.g. Investment Advisory" /></Form.Item>
          <Form.Item name="code" label={<>Process Code <HelpTip text="3-4 letter code for agent code generation. E.g. ADV, LPN, QCL" /></>} rules={[{ required: true }]}>
            <Input placeholder="e.g. ADV" maxLength={5} style={{ textTransform: 'uppercase' }} />
          </Form.Item>
          <Form.Item name="owner_email" label="Process Owner Email"><Input placeholder="e.g. bu.head@company.com" /></Form.Item>
          <Form.Item name="risk_default" label={<>Default Risk <HelpTip text="Default risk level for agents. Overridable during onboarding." /></>} initialValue="MEDIUM">
            <Select options={[{ value: 'LOW' }, { value: 'MEDIUM' }, { value: 'HIGH' }, { value: 'CRITICAL' }]} />
          </Form.Item>
          <Form.Item name="budget_per_agent" label={<>Budget/Agent ($) <HelpTip text="Default cost budget per agent in this process." /></>} initialValue={5.0}>
            <InputNumber min={0} step={0.5} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="sub_processes" label={<>Sub-Processes <HelpTip text="Comma-separated. E.g. Portfolio Analysis, Risk Assessment" /></>}>
            <Input.TextArea rows={2} placeholder="e.g. Portfolio Analysis, Risk Assessment" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
