import { useState } from 'react';
import { Typography, Card, Row, Col, Statistic, Button, Table, Tag, Space, Select, Modal, message, Spin } from 'antd';
import { FileTextOutlined, DownloadOutlined, ClockCircleOutlined, CheckCircleOutlined, SendOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';

interface Report {
  id: string;
  report_type: string;
  regulation: string;
  period: string;
  status: string;
  generated_at: string;
  submitted_at: string;
  submitted_by: string;
  file_size: number;
}

const REPORT_TYPES = [
  { value: 'rbi_quarterly', label: 'RBI FREE-AI Quarterly Report', regulation: 'RBI', color: '#f97316' },
  { value: 'eu_annual', label: 'EU AI Act Annual Report', regulation: 'EU', color: '#3b82f6' },
  { value: 'eu_annex_iv', label: 'EU AI Act Annex IV — Technical Documentation', regulation: 'EU', color: '#1e40af' },
  { value: 'gdpr_dpa', label: 'GDPR DPA Annual Assessment', regulation: 'GDPR', color: '#22c55e' },
  { value: 'uk_framework', label: 'UK AI Framework Report', regulation: 'UK', color: '#ef4444' },
  { value: 'nist_rmf', label: 'NIST AI RMF Assessment', regulation: 'NIST', color: '#06b6d4' },
  { value: 'owasp_security', label: 'OWASP LLM Security Audit', regulation: 'OWASP', color: '#8b5cf6' },
];

const STATUS_COLORS: Record<string, string> = {
  DRAFT: 'default', GENERATED: 'blue', UNDER_REVIEW: 'orange', SUBMITTED: 'green', ACKNOWLEDGED: 'purple',
};

export default function RegulatoryReports() {
  const [genOpen, setGenOpen] = useState(false);
  const [selectedType, setSelectedType] = useState('rbi_quarterly');
  const [selectedBU, setSelectedBU] = useState<string>('all');
  const [selectedProcess, setSelectedProcess] = useState<string>('all');
  const [selectedAgents, setSelectedAgents] = useState<string[]>([]);

  const { data, isLoading } = useQuery<Report[]>({
    queryKey: ['reports'],
    queryFn: () => api.get('/api/reports').then(r => r.data?.reports || []).catch(() => []),
    retry: false,
  });

  // Fetch agents for filter
  const { data: agentsData } = useQuery<{ agents: any[] }>({
    queryKey: ['agents-for-report'],
    queryFn: () => api.get('/api/agents').then(r => r.data).catch(() => ({ agents: [] })),
  });

  const agents = agentsData?.agents || [];
  const bus = [...new Set(agents.map((a: any) => a.bu || a.business_unit || 'default'))].sort();
  const processes = [...new Set(agents.filter((a: any) => selectedBU === 'all' || (a.bu || a.business_unit) === selectedBU).map((a: any) => a.process_name || '').filter(Boolean))].sort();
  const filteredAgents = agents.filter((a: any) => {
    if (selectedBU !== 'all' && (a.bu || a.business_unit) !== selectedBU) return false;
    if (selectedProcess !== 'all' && a.process_name !== selectedProcess) return false;
    return true;
  });

  const [generating, setGenerating] = useState(false);

  const handleGenerate = async (reportType: string) => {
    setGenerating(true);
    try {
      const response = await api.post('/api/reports/generate', {
        report_type: reportType,
        bu: selectedBU !== 'all' ? selectedBU : undefined,
        process_name: selectedProcess !== 'all' ? selectedProcess : undefined,
        agent_ids: selectedAgents.length > 0 ? selectedAgents : undefined,
      }, { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      const filename = response.headers['content-disposition']?.match(/filename="(.+)"/)?.[1] || `AEGIS_${reportType}.docx`;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      message.success('Report downloaded');
      setGenOpen(false);
    } catch {
      message.error('Report generation failed');
    }
    setGenerating(false);
  };

  const reports = data || [];
  const submitted = reports.filter(r => r.status === 'SUBMITTED').length;
  const pending = reports.filter(r => r.status === 'GENERATED' || r.status === 'UNDER_REVIEW').length;

  const columns = [
    { title: 'Report', dataIndex: 'report_type', key: 'type',
      render: (v: string) => {
        const rt = REPORT_TYPES.find(t => t.value === v);
        return <Space><FileTextOutlined style={{ color: rt?.color }} /><strong>{rt?.label || v}</strong></Space>;
      }},
    { title: 'Regulation', dataIndex: 'regulation', key: 'reg',
      render: (v: string) => {
        const rt = REPORT_TYPES.find(t => t.regulation === v);
        return <Tag color={rt?.color}>{v}</Tag>;
      }},
    { title: 'Period', dataIndex: 'period', key: 'period' },
    { title: 'Status', dataIndex: 'status', key: 'status',
      render: (v: string) => <Tag color={STATUS_COLORS[v]}>{v}</Tag> },
    { title: 'Generated', dataIndex: 'generated_at', key: 'gen',
      render: (t: string) => t ? new Date(t).toLocaleDateString() : '-' },
    { title: 'Submitted', dataIndex: 'submitted_at', key: 'sub',
      render: (t: string) => t ? new Date(t).toLocaleDateString() : '-' },
    { title: 'Actions', key: 'actions', render: (_: unknown, r: Report) => (
      <Space>
        <Button size="small" icon={<DownloadOutlined />} type="link">PDF</Button>
        {r.status === 'GENERATED' && <Button size="small" icon={<SendOutlined />} type="primary" ghost>Submit</Button>}
      </Space>
    )},
  ];

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  return (
    <>
      <Typography.Title level={3}>
        Regulatory Reports
        <Button type="primary" icon={<FileTextOutlined />} onClick={() => setGenOpen(true)} style={{ float: 'right' }}>
          Generate Report
        </Button>
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        One-click regulatory report generation. Auto-populated from compliance scores, audit logs, incident data, and control status.
      </Typography.Paragraph>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Reports" value={reports.length} prefix={<FileTextOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Submitted" value={submitted} prefix={<CheckCircleOutlined />} valueStyle={{ color: '#16a34a' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Pending Review" value={pending} prefix={<ClockCircleOutlined />}
          valueStyle={pending > 0 ? { color: '#ea580c' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="Regulations" value={6} suffix="covered" /></Card></Col>
      </Row>

      {/* Quick generate cards */}
      <Row gutter={16} style={{ marginBottom: 16 }}>
        {REPORT_TYPES.slice(0, 4).map(rt => (
          <Col span={6} key={rt.value}>
            <Card size="small" hoverable onClick={() => { setSelectedType(rt.value); setGenOpen(true); }}
              style={{ borderLeft: `4px solid ${rt.color}`, cursor: 'pointer' }}>
              <div style={{ fontWeight: 600 }}>{rt.label}</div>
              <div style={{ fontSize: 11, color: '#5f6580', marginTop: 4 }}>Click to generate</div>
            </Card>
          </Col>
        ))}
      </Row>

      <Card>
        <Table dataSource={reports} columns={columns} rowKey="id" size="small"
          pagination={{ pageSize: 20 }} locale={{ emptyText: 'No reports generated yet. Click "Generate Report" to create your first one.' }} />
      </Card>

      <Modal title="Generate Regulatory Report" open={genOpen} width={600}
        onCancel={() => setGenOpen(false)}
        footer={[
          <Button key="cancel" onClick={() => setGenOpen(false)}>Cancel</Button>,
          <Button key="gen" type="primary" icon={<FileTextOutlined />} loading={generating}
            onClick={() => handleGenerate(selectedType)}>Generate Word Report</Button>,
        ]}>
        <Typography.Paragraph>Select the report type and scope. Report is auto-populated from your dashboard data.</Typography.Paragraph>

        <div style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Report Type</div>
          <Select value={selectedType} onChange={setSelectedType} style={{ width: '100%' }}
            options={REPORT_TYPES.map(rt => ({ value: rt.value, label: rt.label }))} />
        </div>

        <div style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Business Unit</div>
          <Select value={selectedBU} onChange={(v) => { setSelectedBU(v); setSelectedProcess('all'); setSelectedAgents([]); }} style={{ width: '100%' }}
            options={[{ value: 'all', label: 'All Business Units' }, ...bus.map(b => ({ value: b, label: b }))]} />
        </div>

        <div style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Process</div>
          <Select value={selectedProcess} onChange={(v) => { setSelectedProcess(v); setSelectedAgents([]); }} style={{ width: '100%' }}
            options={[{ value: 'all', label: 'All Processes' }, ...processes.map(p => ({ value: p, label: p }))]} />
        </div>

        <div style={{ marginBottom: 12 }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Agents ({filteredAgents.length} available)</div>
          <Select mode="multiple" value={selectedAgents} onChange={setSelectedAgents} style={{ width: '100%' }}
            placeholder="All agents (leave empty for all)" allowClear maxTagCount={3}
            options={filteredAgents.map((a: any) => ({
              value: a.id, label: `${a.name || a.agent_code} (${a.bu || a.business_unit || 'default'})`
            }))} />
        </div>

        <div style={{ background: '#f5f5ff', padding: '8px 12px', borderRadius: 6, fontSize: 12, color: '#666' }}>
          Scope: {selectedBU === 'all' ? 'All BUs' : selectedBU}
          {selectedProcess !== 'all' ? ` → ${selectedProcess}` : ''}
          {selectedAgents.length > 0 ? ` → ${selectedAgents.length} agent(s)` : ' → All agents'}
        </div>
      </Modal>
    </>
  );
}
