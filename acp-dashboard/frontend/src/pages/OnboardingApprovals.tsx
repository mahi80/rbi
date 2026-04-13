import { useState } from 'react';
import {
  Typography, Table, Card, Drawer, Tag, Space, Button, Segmented, Descriptions,
  Timeline, Collapse, Popconfirm, Input, message, Spin, Divider, Row, Col, Modal,
} from 'antd';
import {
  CheckCircleOutlined, CloseCircleOutlined, DownloadOutlined,
  FileSearchOutlined, BugOutlined, AuditOutlined,
} from '@ant-design/icons';
import {
  useOnboardingRequests, useOnboardingRequest, useBUApprove, useCIOApprove,
  useAuditTrail, downloadVulnPdf,
} from '../api/hooks/useOnboarding';
import { useAuth } from '../api/hooks/useAuth';
import { StatusBadge, RiskBadge } from '../components/StatusBadge';
import type { OnboardingRequest, OnboardingAuditEntry } from '../api/types';

const { Title, Text } = Typography;

const STATUS_STEPS: Record<string, { color: string; order: number }> = {
  SUBMITTED: { color: '#6366f1', order: 0 },
  SCANNED: { color: '#2563eb', order: 1 },
  VULN_SCANNED: { color: '#ca8a04', order: 2 },
  BU_APPROVED: { color: '#ea580c', order: 3 },
  CIO_APPROVED: { color: '#16a34a', order: 4 },
  REGISTERED: { color: '#16a34a', order: 5 },
  REJECTED: { color: '#dc2626', order: -1 },
};

function SeverityBoxes({ summary }: { summary: Record<string, unknown> | null }) {
  if (!summary) return null;
  const bySeverity = (summary.by_severity || summary) as Record<string, number>;
  const items = [
    { key: 'CRITICAL', label: 'Critical', cls: 'critical' },
    { key: 'HIGH', label: 'High', cls: 'high' },
    { key: 'MEDIUM', label: 'Medium', cls: 'medium' },
    { key: 'LOW', label: 'Low', cls: 'low' },
  ];
  const total = Object.values(bySeverity).reduce((s, v) => s + (typeof v === 'number' ? v : 0), 0);

  return (
    <Space size="middle" wrap>
      {items.map(({ key, label, cls }) => (
        <div key={key} className={`severity-box ${cls}`}>
          <span className="count">{bySeverity[key] || bySeverity[key.toLowerCase()] || 0}</span>
          <span className="label">{label}</span>
        </div>
      ))}
      <div className="severity-box" style={{ background: '#f3f4f6', color: '#374151' }}>
        <span className="count">{total}</span>
        <span className="label">Total</span>
      </div>
    </Space>
  );
}

function AuditTimeline({ trail }: { trail: OnboardingAuditEntry[] }) {
  if (!trail || trail.length === 0) return <Text type="secondary">No audit entries</Text>;

  return (
    <Timeline items={trail.map(e => ({
      color: STATUS_STEPS[e.action]?.color || '#9096ab',
      children: (
        <div>
          <Tag color={STATUS_STEPS[e.action]?.color}>{e.action}</Tag>
          <Text style={{ fontSize: 12 }}> by {(e as any).actor_email || e.actor || 'system'}</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 11 }}>
            {new Date((e as any).timestamp || e.created_at).toLocaleString()}
          </Text>
          {((e as any).comments || e.details) && <div style={{ fontSize: 11, color: '#5f6580', marginTop: 2 }}>{(e as any).comments || e.details}</div>}
        </div>
      ),
    }))} />
  );
}

export default function OnboardingApprovals() {
  const [filter, setFilter] = useState('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rejectComment, setRejectComment] = useState('');
  const [pdfLoading, setPdfLoading] = useState(false);

  const { data: requests, isLoading } = useOnboardingRequests();
  const { data: detail } = useOnboardingRequest(selectedId);
  const { data: trail } = useAuditTrail(selectedId);
  const { data: auth } = useAuth();
  const buApprove = useBUApprove();
  const cioApprove = useCIOApprove();

  const userEmail = auth?.user?.email || '';
  const isAdmin = userEmail === 'kmsb80@gmail.com';

  const filtered = (Array.isArray(requests) ? requests : []).filter(r => {
    if (filter === 'all') return true;
    if (filter === 'pending_bu') return r.status === 'VULN_SCANNED' || r.status === 'SCANNED' || r.status === 'PENDING_BU_REVIEW';
    if (filter === 'pending_cio') return r.status === 'BU_APPROVED' || r.status === 'PENDING_CIO_REVIEW' || r.status === 'PENDING_CIO_APPROVAL';
    if (filter === 'approved') return r.status === 'CIO_APPROVED' || r.status === 'REGISTERED' || r.status === 'ACTIVE';
    if (filter === 'rejected') return r.status === 'REJECTED';
    return true;
  });

  const handleBUApprove = (id: string) => {
    buApprove.mutate({ id }, {
      onSuccess: () => { message.success('BU Head approved'); },
    });
  };

  const handleCIOApprove = (id: string) => {
    cioApprove.mutate({ id }, {
      onSuccess: (data: any) => {
        const branch = data?.data?.applied_branch || data?.applied_branch;
        const agentId = data?.data?.agent_id || data?.agent_id;
        if (branch) {
          Modal.success({
            title: 'Agent Registered + Governance Applied',
            width: 560,
            content: (
              <Space direction="vertical" style={{ width: '100%', marginTop: 12 }}>
                <Descriptions bordered size="small" column={1}>
                  <Descriptions.Item label="Agent ID"><Text code>{agentId}</Text></Descriptions.Item>
                  <Descriptions.Item label="Branch"><Tag color="purple" style={{ fontFamily: 'monospace' }}>{branch}</Tag></Descriptions.Item>
                  <Descriptions.Item label="What was applied">govern() injected + .env.sample + acp-sdk added to requirements.txt</Descriptions.Item>
                </Descriptions>
                {detail?.repo_url && (
                  <Button type="primary" href={`${detail.repo_url.replace('.git', '')}/tree/${branch}`} target="_blank">
                    View Branch on GitHub
                  </Button>
                )}
              </Space>
            ),
          });
        } else {
          message.success('CIO approved — agent registered');
        }
      },
    });
  };

  const handleDownloadPdf = async (id: string) => {
    setPdfLoading(true);
    try {
      await downloadVulnPdf(id);
    } catch {
      message.error('Failed to download PDF');
    }
    setPdfLoading(false);
  };

  const columns = [
    { title: 'Code', dataIndex: 'agent_code', key: 'code',
      render: (v: string) => <Tag color="purple" style={{ fontFamily: 'monospace' }}>{v}</Tag> },
    { title: 'Agent', dataIndex: 'agent_name', key: 'name', render: (v: string, r: OnboardingRequest) =>
      <Button type="link" style={{ padding: 0, fontWeight: 600 }} onClick={(e) => { e.stopPropagation(); setSelectedId(r.id); }}>{v}</Button> },
    { title: 'BU', dataIndex: 'bu', key: 'bu', render: (v: string) => <Tag>{v}</Tag> },
    { title: 'Framework', dataIndex: 'framework', key: 'fw' },
    { title: 'Criticality', dataIndex: 'criticality', key: 'crit',
      render: (v: string) => <RiskBadge risk={v || 'STANDARD'} /> },
    { title: 'Status', dataIndex: 'status', key: 'status',
      render: (v: string) => <StatusBadge status={v?.toLowerCase() || 'pending'} /> },
    { title: 'Submitted', dataIndex: 'created_at', key: 'time',
      render: (v: string) => v ? new Date(v).toLocaleDateString() : '—' },
  ];

  const scanReport = detail?.scan_report_json || (detail as any)?.scan_report;
  const vulnSummary = detail?.vuln_summary_json || (detail as any)?.vuln_summary;

  return (
    <>
      <Title level={3}>Onboarding Approvals</Title>

      <Segmented
        value={filter}
        onChange={v => setFilter(v as string)}
        options={[
          { value: 'all', label: 'All' },
          { value: 'pending_bu', label: 'Pending BU' },
          { value: 'pending_cio', label: 'Pending CIO' },
          { value: 'approved', label: 'Approved' },
          { value: 'rejected', label: 'Rejected' },
        ]}
        style={{ marginBottom: 16 }}
      />

      <Card>
        <Table<OnboardingRequest>
          dataSource={filtered}
          columns={columns}
          rowKey="id"
          loading={isLoading}
          onRow={(r) => ({ onClick: () => setSelectedId(r.id), style: { cursor: 'pointer' } })}
          pagination={{ pageSize: 15 }}
          size="small"
        />
      </Card>

      {/* Detail Drawer */}
      <Drawer
        title={detail ? `${detail.agent_code} — ${detail.agent_name}` : 'Request Details'}
        open={!!selectedId}
        onClose={() => { setSelectedId(null); setRejectComment(''); }}
        width={640}
      >
        {!detail ? <Spin /> : (
          <>
            {/* Agent Info */}
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="BU">{detail.bu || (detail as any).bu_name}</Descriptions.Item>
              <Descriptions.Item label="Process">{detail.process_name || (detail as any).process_name}</Descriptions.Item>
              <Descriptions.Item label="Framework"><Tag color="blue">{detail.framework}</Tag></Descriptions.Item>
              <Descriptions.Item label="Criticality"><RiskBadge risk={detail.criticality || 'STANDARD'} /></Descriptions.Item>
              <Descriptions.Item label="Risk Level"><RiskBadge risk={detail.risk_level || 'MEDIUM'} /></Descriptions.Item>
              <Descriptions.Item label="Status"><StatusBadge status={detail.status?.toLowerCase() || 'pending'} /></Descriptions.Item>
              <Descriptions.Item label="Repository" span={2}>
                <Text code style={{ fontSize: 11 }}>{detail.repo_url || 'None'}</Text>
              </Descriptions.Item>
            </Descriptions>

            {/* ACP Scan Report */}
            {scanReport && (
              <>
                <Divider />
                <Collapse items={[{
                  key: 'scan',
                  label: <Space><FileSearchOutlined /> ACP Scan Report <Tag color="green">Completed</Tag></Space>,
                  children: (
                    <Space direction="vertical" style={{ width: '100%' }}>
                      <Row gutter={16}>
                        <Col span={8}><Text type="secondary">Files Scanned:</Text> <strong>{String(scanReport.files_scanned || scanReport.python_files || 0)}</strong></Col>
                        <Col span={8}><Text type="secondary">Primary Framework:</Text> <Tag color="blue">{String(scanReport.primary_framework || scanReport.framework || '—')}</Tag></Col>
                        <Col span={8}><Text type="secondary">Integration Points:</Text> <strong>{String(scanReport.integration_count || 0)}</strong></Col>
                      </Row>
                      {Array.isArray(scanReport.frameworks_detected) && (
                        <div>
                          <Text strong>Frameworks: </Text>
                          {(scanReport.frameworks_detected as string[]).map((f: string) => <Tag key={f} color="blue">{f}</Tag>)}
                        </div>
                      )}
                      {Array.isArray(scanReport.agents_found) && (scanReport.agents_found as any[]).length > 0 && (
                        <div>
                          <Text strong>Agents Found:</Text>
                          <Table size="small" pagination={false} dataSource={scanReport.agents_found as any[]}
                            rowKey="name"
                            columns={[
                              { title: 'Name', dataIndex: 'name' },
                              { title: 'Type', dataIndex: 'type' },
                              { title: 'File', dataIndex: 'file', render: (v: string) => <Text code style={{ fontSize: 10 }}>{v}</Text> },
                            ]} />
                        </div>
                      )}
                    </Space>
                  ),
                }]} />
              </>
            )}

            {/* AEGIS Vulnerability Report */}
            <>
              <Divider />
              <Collapse items={[{
                key: 'vuln',
                label: <Space><BugOutlined /> AEGIS Vulnerability Report {
                  vulnSummary ? <Tag color="green">Completed</Tag> :
                  ((detail as any).vuln_scan_status === 'failed' || detail.vuln_status === 'failed')
                    ? <Tag color="red">Scan Failed</Tag>
                    : <Tag color="default">Not Available</Tag>
                }</Space>,
                children: vulnSummary ? (
                  <Space direction="vertical" style={{ width: '100%' }} size="middle">
                    <SeverityBoxes summary={vulnSummary ?? null} />
                    {((detail as any).vuln_pdf_path || (detail as any).vuln_pdf_data) && (
                      <Button icon={<DownloadOutlined />} type="primary" ghost
                        loading={pdfLoading}
                        onClick={() => handleDownloadPdf(detail.id)}>
                        Download AEGIS PDF Report
                      </Button>
                    )}
                  </Space>
                ) : (
                  <div style={{ color: '#9096ab', fontSize: 13 }}>
                    {((detail as any).vuln_scan_status === 'failed' || detail.vuln_status === 'failed')
                      ? 'Vulnerability scan failed — repo may require git access token or the scan encountered an error.'
                      : 'No vulnerability scan data available for this request.'}
                  </div>
                ),
              }]} />
            </>

            {/* Audit Trail */}
            <Divider />
            <Collapse defaultActiveKey={['trail']} items={[{
              key: 'trail',
              label: <Space><AuditOutlined /> Compliance Audit Trail</Space>,
              children: <AuditTimeline trail={trail || []} />,
            }]} />

            {/* ACP Applied Code — shows after CIO approval */}
            {(detail as any).applied_branch && (
              <>
                <Divider />
                <Collapse items={[{
                  key: 'applied',
                  label: <Space><CheckCircleOutlined style={{ color: '#16a34a' }} /> ACP Governance Applied <Tag color="green">{(detail as any).applied_branch}</Tag></Space>,
                  children: (
                    <Space direction="vertical" style={{ width: '100%' }} size="small">
                      <Descriptions bordered size="small" column={1}>
                        <Descriptions.Item label="Branch"><Tag color="purple" style={{ fontFamily: 'monospace' }}>{(detail as any).applied_branch}</Tag></Descriptions.Item>
                        <Descriptions.Item label="Repository"><Text code style={{ fontSize: 11 }}>{detail.repo_url}</Text></Descriptions.Item>
                      </Descriptions>
                      <Text strong>What was injected:</Text>
                      <pre style={{ fontSize: 11, background: '#f5f5f5', padding: 12, borderRadius: 8, overflow: 'auto', maxHeight: 200 }}>{`# ACP Governance — injected by AEGIS
from acp import govern
compiled = govern(
    compiled,
    name="${detail.agent_name}",
    bu="${(detail as any).bu_name || detail.bu}",
    budget=${(detail as any).governance_config?.cost_budget || 5.0},
    dashboard_url=os.environ.get("ACP_DASHBOARD_URL"),
    license_key=os.environ.get("ACP_LICENSE_KEY"),
)`}</pre>
                      <Text strong>Files added/modified:</Text>
                      <Space wrap size={4}>
                        <Tag>orchestrator/graph.py (+govern())</Tag>
                        <Tag>.acp_scan_report.json</Tag>
                        <Tag>.env.sample (+ACP vars)</Tag>
                        <Tag>requirements.txt (+acp-sdk)</Tag>
                      </Space>
                      {detail.repo_url && (
                        <Button type="primary" size="small" href={`${detail.repo_url.replace('.git', '')}/tree/${(detail as any).applied_branch}`} target="_blank">
                          View Branch on GitHub
                        </Button>
                      )}
                    </Space>
                  ),
                }]} />
              </>
            )}

            {/* Approval Actions */}
            {isAdmin && (
              <>
                <Divider />
                {(detail.status === 'VULN_SCANNED' || detail.status === 'SCANNED' || detail.status === 'PENDING_BU_REVIEW') && (
                  <Space>
                    <Button type="primary" icon={<CheckCircleOutlined />}
                      loading={buApprove.isPending}
                      onClick={() => handleBUApprove(detail.id)}>
                      BU Head Approve
                    </Button>
                    <Popconfirm title="Reject this request?"
                      description={<Input.TextArea value={rejectComment}
                        onChange={e => setRejectComment(e.target.value)}
                        placeholder="Rejection reason" rows={2} />}
                      onConfirm={() => {
                        const isCIO = detail.status === 'BU_APPROVED' || detail.status === 'PENDING_CIO_APPROVAL';
                        const mutate = isCIO ? cioApprove : buApprove;
                        mutate.mutate({ id: detail.id, action: 'reject', comments: rejectComment }, {
                          onSuccess: () => { message.success('Request rejected'); setSelectedId(null); setRejectComment(''); },
                        });
                      }}>
                      <Button danger icon={<CloseCircleOutlined />}>Reject</Button>
                    </Popconfirm>
                  </Space>
                )}
                {(detail.status === 'BU_APPROVED' || detail.status === 'PENDING_CIO_APPROVAL') && (
                  <Space>
                    <Button type="primary" icon={<CheckCircleOutlined />}
                      loading={cioApprove.isPending}
                      onClick={() => handleCIOApprove(detail.id)}>
                      CIO Approve & Register
                    </Button>
                    <Popconfirm title="Reject this request?"
                      description={<Input.TextArea value={rejectComment}
                        onChange={e => setRejectComment(e.target.value)}
                        placeholder="Rejection reason" rows={2} />}
                      onConfirm={() => {
                        const isCIO = detail.status === 'BU_APPROVED' || detail.status === 'PENDING_CIO_APPROVAL';
                        const mutate = isCIO ? cioApprove : buApprove;
                        mutate.mutate({ id: detail.id, action: 'reject', comments: rejectComment }, {
                          onSuccess: () => { message.success('Request rejected'); setSelectedId(null); setRejectComment(''); },
                        });
                      }}>
                      <Button danger icon={<CloseCircleOutlined />}>Reject</Button>
                    </Popconfirm>
                  </Space>
                )}
              </>
            )}
          </>
        )}
      </Drawer>
    </>
  );
}
