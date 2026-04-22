import { useRef, useState } from 'react';
import { Typography, Card, Steps, Form, Input, Select, Radio, Button, Space, Descriptions, Alert, message, Table, Tag, Modal } from 'antd';
import { FileProtectOutlined, SafetyCertificateOutlined, SaveOutlined, PlusOutlined } from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

const { Title, Paragraph } = Typography;

const DPIA_SECTIONS = [
  { title: 'Processing Description' },
  { title: 'Necessity Assessment' },
  { title: 'Risk Assessment' },
  { title: 'Mitigation Measures' },
  { title: 'DPO Review' },
];

const RISK_MATRIX = [
  { likelihood: 'Low', impact: 'Low', score: 'Low', color: '#16a34a' },
  { likelihood: 'Low', impact: 'Medium', score: 'Low-Medium', color: '#ca8a04' },
  { likelihood: 'Low', impact: 'High', score: 'Medium', color: '#ea580c' },
  { likelihood: 'Medium', impact: 'Low', score: 'Low-Medium', color: '#ca8a04' },
  { likelihood: 'Medium', impact: 'Medium', score: 'Medium', color: '#ea580c' },
  { likelihood: 'Medium', impact: 'High', score: 'High', color: '#dc2626' },
  { likelihood: 'High', impact: 'Low', score: 'Medium', color: '#ea580c' },
  { likelihood: 'High', impact: 'Medium', score: 'High', color: '#dc2626' },
  { likelihood: 'High', impact: 'High', score: 'Critical', color: '#7f1d1d' },
];

interface DpiaRow {
  id: string;
  system_name: string;
  bu: string;
  status: string;
  risk_score: string;
  dpo_decision: string;
  dpo_name: string;
  created_at: string;
  updated_at: string;
  pdf_sha256: string;
}

export default function DPIA() {
  const [step, setStep] = useState(0);
  const [form] = Form.useForm();
  const [dpiaId, setDpiaId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [dirty, setDirty] = useState(false);
  // Snapshot of form values at last successful save; used to compute `dirty`
  // even across field changes Ant Design doesn't surface natively.
  const lastSavedRef = useRef<Record<string, unknown>>({});
  const qc = useQueryClient();

  const { data: listData, refetch: refetchList } = useQuery<{ dpia: DpiaRow[] }>({
    queryKey: ['dpia'],
    queryFn: () => api.get('/api/dpia').then((r) => r.data),
    // Keep list fresh while user is on the page without hammering.
    refetchInterval: 30_000,
  });

  const saveDraft = async (status: 'draft' | 'final' = 'draft') => {
    setSaving(true);
    try {
      const values = form.getFieldsValue();
      const { data } = await api.post('/api/dpia', {
        id: dpiaId,
        status,
        bu: '',
        system_name: values.system_name || '',
        form: values,
      });
      if (data?.dpia?.id) setDpiaId(data.dpia.id);
      lastSavedRef.current = { ...values };
      setDirty(false);
      message.success(`DPIA ${status === 'final' ? 'finalised' : 'draft saved'}`);
      // invalidateQueries is async — await ensures the list row's new
      // updated_at / status land before the user sees stale data.
      await qc.invalidateQueries({ queryKey: ['dpia'] });
      return data?.dpia?.id as string | undefined;
    } catch (e) {
      message.error('Save failed');
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const id = dpiaId || (await saveDraft('final'));
      if (!id) return;
      const resp = await api.post(`/api/dpia/${id}/export`, {}, { responseType: 'blob' });
      const blob = new Blob([resp.data], { type: 'application/pdf' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `AEGIS_DPIA_${id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      message.success('Signed DPIA PDF downloaded');
      // Refetch list AND the specific row so the pdf_sha256 column + the
      // loaded-in-wizard snapshot both reflect the post-export state.
      await refetchList();
      try {
        const fresh = await api.get(`/api/dpia/${id}`);
        form.setFieldsValue(fresh.data?.dpia?.form || {});
        lastSavedRef.current = { ...(fresh.data?.dpia?.form || {}) };
        setDirty(false);
      } catch { /* non-fatal */ }
    } catch (e) {
      message.error('Export failed');
    } finally {
      setExporting(false);
    }
  };

  const rehydrateFrom = async (id: string, niceName?: string) => {
    try {
      const { data } = await api.get(`/api/dpia/${id}`);
      const values = data?.dpia?.form || {};
      // resetFields clears every stale field, including the ones the new
      // record doesn't touch — required because Ant Design's setFieldsValue
      // is a merge, not a replace.
      form.resetFields();
      form.setFieldsValue(values);
      lastSavedRef.current = { ...values };
      setDpiaId(id);
      setStep(0);
      setDirty(false);
      message.info(`Loaded ${niceName || id}`);
    } catch {
      message.error('Load failed');
    }
  };

  const openExisting = async (row: DpiaRow) => {
    // Guard unsaved changes — if the user has typed anything since the last
    // save, confirm before we blow the form state away.
    if (dirty) {
      Modal.confirm({
        title: 'Discard unsaved changes?',
        content: `Loading ${row.system_name || row.id} will replace whatever is in the wizard now. You have unsaved edits.`,
        okText: 'Discard + load',
        cancelText: 'Stay here',
        onOk: () => rehydrateFrom(row.id, row.system_name),
      });
      return;
    }
    await rehydrateFrom(row.id, row.system_name);
  };

  const startNew = () => {
    const doIt = () => {
      form.resetFields();
      lastSavedRef.current = {};
      setDpiaId(null);
      setStep(0);
      setDirty(false);
      message.info('New DPIA — fill section 1 to begin');
    };
    if (dirty) {
      Modal.confirm({
        title: 'Discard unsaved changes?',
        content: 'Starting a new DPIA will clear the form. You have unsaved edits.',
        okText: 'Discard + start new',
        cancelText: 'Stay here',
        onOk: doIt,
      });
      return;
    }
    doIt();
  };

  const existing = listData?.dpia || [];

  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap' }}>
        <div>
          <Title level={3} style={{ marginBottom: 0 }}>
            <FileProtectOutlined style={{ marginRight: 8 }} />
            Data Protection Impact Assessment (DPIA)
          </Title>
          <Paragraph type="secondary" style={{ marginTop: 4 }}>
            GDPR Article 35 — Required before deploying AI systems that process personal data at scale.
          </Paragraph>
        </div>
        <Space>
          {dpiaId && (
            <Tag color="blue" style={{ fontFamily: 'monospace' }}>editing {dpiaId}</Tag>
          )}
          {dirty && <Tag color="orange">unsaved</Tag>}
          <Button icon={<PlusOutlined />} onClick={startNew}>New DPIA</Button>
        </Space>
      </div>

      {existing.length > 0 && (
        <Card size="small" style={{ marginBottom: 16 }} title={`Existing DPIAs (${existing.length})`}>
          <Table<DpiaRow>
            size="small"
            dataSource={existing}
            rowKey="id"
            pagination={{ pageSize: 5, size: 'small' }}
            columns={[
              { title: 'System', dataIndex: 'system_name', render: (v, r) => <a onClick={() => openExisting(r)}>{v || r.id}</a> },
              { title: 'Status', dataIndex: 'status', render: (s: string) => <Tag color={s === 'final' ? 'green' : 'blue'}>{s}</Tag> },
              { title: 'Risk', dataIndex: 'risk_score' },
              { title: 'DPO', dataIndex: 'dpo_decision' },
              { title: 'Updated', dataIndex: 'updated_at', render: (v: string) => (v ? new Date(v).toLocaleString() : '—') },
              { title: 'PDF hash', dataIndex: 'pdf_sha256', render: (v: string) => v ? <code style={{ fontSize: 10 }}>{v.slice(0, 10)}…</code> : <span style={{ color: '#9096AB' }}>not exported</span> },
            ]}
          />
        </Card>
      )}

      <Steps current={step} items={DPIA_SECTIONS} style={{ marginBottom: 24 }} />

      <Form
        form={form}
        layout="vertical"
        style={{ maxWidth: 900 }}
        onValuesChange={() => {
          if (!dirty) setDirty(true);
        }}
      >
        {step === 0 && (
          <Card title="1. Description of Processing Operations">
            <Form.Item name="system_name" label="AI System Name" rules={[{ required: true }]}>
              <Input placeholder="e.g. NiveshAI Investment Advisor" />
            </Form.Item>
            <Form.Item name="purpose" label="Purpose of Processing" rules={[{ required: true }]}>
              <Input.TextArea rows={3} placeholder="Describe why this AI system processes personal data" />
            </Form.Item>
            <Form.Item name="data_categories" label="Categories of Personal Data">
              <Select mode="multiple" placeholder="Select data categories"
                options={[
                  { value: 'name', label: 'Name' }, { value: 'email', label: 'Email' },
                  { value: 'financial', label: 'Financial Data' }, { value: 'biometric', label: 'Biometric' },
                  { value: 'health', label: 'Health Data' }, { value: 'location', label: 'Location' },
                  { value: 'behavioral', label: 'Behavioral Patterns' }, { value: 'political', label: 'Political Opinions' },
                ]} />
            </Form.Item>
            <Form.Item name="data_subjects" label="Data Subjects">
              <Select mode="multiple" placeholder="Who is affected?"
                options={[
                  { value: 'customers', label: 'Customers' }, { value: 'employees', label: 'Employees' },
                  { value: 'third_party', label: 'Third Parties' }, { value: 'minors', label: 'Minors' },
                ]} />
            </Form.Item>
            <Form.Item name="recipients" label="Data Recipients">
              <Input.TextArea rows={2} placeholder="Who receives or can access the processed data?" />
            </Form.Item>
            <Form.Item name="retention" label="Retention Period">
              <Select options={[
                { value: '30d', label: '30 Days' }, { value: '1y', label: '1 Year' },
                { value: '3y', label: '3 Years' }, { value: '5y', label: '5 Years (RBI)' },
                { value: '7y', label: '7 Years' }, { value: 'indefinite', label: 'Indefinite' },
              ]} />
            </Form.Item>
          </Card>
        )}

        {step === 1 && (
          <Card title="2. Necessity and Proportionality Assessment">
            <Form.Item name="legal_basis" label="Legal Basis for Processing" rules={[{ required: true }]}>
              <Select options={[
                { value: 'consent', label: 'Consent (Art. 6(1)(a))' },
                { value: 'contract', label: 'Contract Performance (Art. 6(1)(b))' },
                { value: 'legal_obligation', label: 'Legal Obligation (Art. 6(1)(c))' },
                { value: 'legitimate_interest', label: 'Legitimate Interest (Art. 6(1)(f))' },
                { value: 'public_interest', label: 'Public Interest (Art. 6(1)(e))' },
              ]} />
            </Form.Item>
            <Form.Item name="necessity" label="Is this processing necessary for the stated purpose?">
              <Radio.Group>
                <Radio value="yes">Yes — no less invasive alternative exists</Radio>
                <Radio value="partial">Partially — some data could be minimized</Radio>
                <Radio value="no">No — alternatives should be explored</Radio>
              </Radio.Group>
            </Form.Item>
            <Form.Item name="proportionality" label="Proportionality Assessment">
              <Input.TextArea rows={3} placeholder="Explain why the amount of data processed is proportionate to the objective" />
            </Form.Item>
          </Card>
        )}

        {step === 2 && (
          <Card title="3. Risk Assessment">
            <Alert type="info" message="Assess the risks to data subjects' rights and freedoms" style={{ marginBottom: 16 }} />
            <Form.Item name="risk_likelihood" label="Likelihood of Harm">
              <Radio.Group>
                <Radio.Button value="low">Low</Radio.Button>
                <Radio.Button value="medium">Medium</Radio.Button>
                <Radio.Button value="high">High</Radio.Button>
              </Radio.Group>
            </Form.Item>
            <Form.Item name="risk_impact" label="Severity of Impact">
              <Radio.Group>
                <Radio.Button value="low">Low</Radio.Button>
                <Radio.Button value="medium">Medium</Radio.Button>
                <Radio.Button value="high">High</Radio.Button>
              </Radio.Group>
            </Form.Item>
            <Form.Item name="risk_description" label="Risk Description">
              <Input.TextArea rows={3} placeholder="Describe specific risks: unauthorized access, discrimination, financial loss, etc." />
            </Form.Item>
            <Card size="small" title="Risk Matrix" style={{ background: '#fafafa' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                <thead><tr><th></th><th>Low Impact</th><th>Medium Impact</th><th>High Impact</th></tr></thead>
                <tbody>
                  {['High', 'Medium', 'Low'].map(l => (
                    <tr key={l}>
                      <td style={{ fontWeight: 600 }}>{l} Likelihood</td>
                      {['Low', 'Medium', 'High'].map(i => {
                        const cell = RISK_MATRIX.find(r => r.likelihood === l && r.impact === i);
                        return <td key={i} style={{ padding: 8, background: cell?.color + '20', color: cell?.color, fontWeight: 600, textAlign: 'center' }}>{cell?.score}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </Card>
        )}

        {step === 3 && (
          <Card title="4. Mitigation Measures">
            <Form.Item name="technical_measures" label="Technical Measures">
              <Select mode="multiple" placeholder="Select implemented measures"
                options={[
                  { value: 'encryption', label: 'Encryption at Rest (AES-256)' },
                  { value: 'tls', label: 'Encryption in Transit (TLS 1.3)' },
                  { value: 'pii_dlp', label: 'PII/DLP Scanner (Q25)' },
                  { value: 'data_residency', label: 'Data Residency Enforcement (Q26)' },
                  { value: 'access_control', label: 'Role-Based Access Control' },
                  { value: 'audit_trail', label: 'Immutable Audit Trail' },
                  { value: 'anonymization', label: 'Data Anonymization/Pseudonymization' },
                  { value: 'backup', label: 'Automated Backups' },
                ]} />
            </Form.Item>
            <Form.Item name="organizational_measures" label="Organizational Measures">
              <Select mode="multiple" placeholder="Select organizational controls"
                options={[
                  { value: 'training', label: 'Staff Training on Data Protection' },
                  { value: 'dpo', label: 'Data Protection Officer Appointed' },
                  { value: 'incident_response', label: 'Incident Response Plan' },
                  { value: 'vendor_assessment', label: 'Third-Party Vendor Assessment' },
                  { value: 'retention_policy', label: 'Data Retention Policy' },
                  { value: 'consent_mgmt', label: 'Consent Management System' },
                ]} />
            </Form.Item>
            <Form.Item name="residual_risk" label="Residual Risk After Mitigation">
              <Radio.Group>
                <Radio.Button value="acceptable">Acceptable</Radio.Button>
                <Radio.Button value="tolerable">Tolerable with monitoring</Radio.Button>
                <Radio.Button value="unacceptable">Unacceptable — requires redesign</Radio.Button>
              </Radio.Group>
            </Form.Item>
          </Card>
        )}

        {step === 4 && (
          <Card title="5. DPO Review & Sign-Off">
            <Descriptions bordered size="small" column={1}>
              <Descriptions.Item label="System">{form.getFieldValue('system_name') || '—'}</Descriptions.Item>
              <Descriptions.Item label="Purpose">{form.getFieldValue('purpose') || '—'}</Descriptions.Item>
              <Descriptions.Item label="Legal Basis">{form.getFieldValue('legal_basis') || '—'}</Descriptions.Item>
              <Descriptions.Item label="Residual Risk">{form.getFieldValue('residual_risk') || '—'}</Descriptions.Item>
            </Descriptions>

            <Form.Item name="dpo_name" label="DPO Name" style={{ marginTop: 16 }}>
              <Input placeholder="Data Protection Officer name" />
            </Form.Item>
            <Form.Item name="dpo_opinion" label="DPO Opinion">
              <Input.TextArea rows={3} placeholder="DPO's assessment and recommendations" />
            </Form.Item>
            <Form.Item name="dpo_approval" label="DPO Decision">
              <Radio.Group>
                <Radio value="approved">Approved — processing may proceed</Radio>
                <Radio value="conditional">Conditional — proceed with additional safeguards</Radio>
                <Radio value="rejected">Rejected — processing must not proceed</Radio>
              </Radio.Group>
            </Form.Item>

            <Alert type="info" message="The completed DPIA will be stored in the regulatory reporting system and available for export as PDF." style={{ marginTop: 16 }} />
          </Card>
        )}

        <Space style={{ marginTop: 24 }}>
          {step > 0 && <Button onClick={() => setStep(s => s - 1)}>Previous</Button>}
          {step < 4 && <Button type="primary" onClick={() => setStep(s => s + 1)}>Next</Button>}
          <Button icon={<SaveOutlined />} loading={saving} onClick={() => saveDraft('draft')}>
            {dpiaId ? 'Save draft' : 'Save new draft'}
          </Button>
          {step === 4 && (
            <Button type="primary" size="large" icon={<SafetyCertificateOutlined />} loading={exporting} onClick={handleExport}>
              Complete &amp; Export signed PDF
            </Button>
          )}
          {dpiaId && (
            <Paragraph type="secondary" style={{ margin: 0, fontSize: 12 }}>
              DPIA id: <code>{dpiaId}</code>
            </Paragraph>
          )}
        </Space>
      </Form>
    </>
  );
}
