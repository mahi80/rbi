import { useState } from 'react';
import {
  Typography, Table, Card, Tag, Space, Button, Select, Descriptions,
  Timeline, Collapse, Popconfirm, Input, message, Spin, Row, Col, Modal,
  Alert, Tooltip,
} from 'antd';
import {
  CheckCircleOutlined, CloseCircleOutlined, DownloadOutlined,
  FileSearchOutlined, BugOutlined, AuditOutlined, ArrowLeftOutlined,
  BranchesOutlined, SafetyCertificateOutlined, GithubOutlined,
  ExclamationCircleOutlined,
} from '@ant-design/icons';
import {
  useOnboardingRequests, useOnboardingRequest, useBUApprove, useCIOApprove,
  useAuditTrail, downloadVulnPdf,
} from '../api/hooks/useOnboarding';
import { useAuth } from '../api/hooks/useAuth';
import { StatusBadge, RiskBadge } from '../components/StatusBadge';
import { ALL_Q_SLOTS, CONTROL_COUNTS, type ControlRef } from '../constants/controls';
import type { OnboardingRequest, OnboardingAuditEntry } from '../api/types';

const { Title, Text } = Typography;

const STATUS_STEPS: Record<string, { color: string; order: number }> = {
  SUBMITTED: { color: '#6366f1', order: 0 },
  SCANNED: { color: '#2563eb', order: 1 },
  VULN_SCANNED: { color: '#ca8a04', order: 2 },
  BU_APPROVED: { color: '#ea580c', order: 3 },
  CIO_APPROVED: { color: '#16a34a', order: 4 },
  ACP_APPLIED: { color: '#059669', order: 5 },
  REGISTERED: { color: '#16a34a', order: 6 },
  REJECTED: { color: '#dc2626', order: -1 },
};

type AppliedState = 'enabled' | 'disabled' | 'always_on' | 'reserved';

function controlState(c: ControlRef, enabled: Set<string>, disabled: Set<string>): AppliedState {
  if (c.status === 'always_on') return 'always_on';
  if (c.status === 'reserved') return 'reserved';
  if (disabled.has(c.id)) return 'disabled';
  // Toggleable controls default to enabled if not explicitly disabled.
  if (enabled.has(c.id) || enabled.size === 0) return 'enabled';
  return 'disabled';
}

const STATE_STYLE: Record<AppliedState, { color: string; label: string; opacity: number; strike: boolean }> = {
  enabled:   { color: 'green',  label: 'ON',       opacity: 1,    strike: false },
  always_on: { color: 'blue',   label: 'ALWAYS',   opacity: 1,    strike: false },
  disabled:  { color: 'red',    label: 'OFF',      opacity: 0.6,  strike: true  },
  reserved:  { color: 'default', label: 'RESERVED', opacity: 0.45, strike: false },
};

function SeverityBoxes({ summary }: { summary: Record<string, unknown> | null }) {
  if (!summary) return null;
  const bySeverity = (summary.by_severity || summary) as Record<string, number>;
  const items = [
    { key: 'CRITICAL', label: 'CRIT', bg: '#fef2f2', color: '#dc2626', border: '#fecaca' },
    { key: 'HIGH', label: 'HIGH', bg: '#fff7ed', color: '#ea580c', border: '#fed7aa' },
    { key: 'MEDIUM', label: 'MED', bg: '#fefce8', color: '#ca8a04', border: '#fef08a' },
    { key: 'LOW', label: 'LOW', bg: '#f0fdf4', color: '#16a34a', border: '#bbf7d0' },
  ];
  const total = Object.values(bySeverity).reduce((s, v) => s + (typeof v === 'number' ? v : 0), 0);

  return (
    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      {items.map(({ key, label, bg, color, border }) => (
        <div key={key} style={{
          background: bg, border: `1px solid ${border}`, borderRadius: 8,
          padding: '6px 14px', textAlign: 'center', minWidth: 60,
        }}>
          <div style={{ fontSize: 20, fontWeight: 700, color }}>{bySeverity[key] || bySeverity[key.toLowerCase()] || 0}</div>
          <div style={{ fontSize: 10, fontWeight: 600, color, letterSpacing: 0.5 }}>{label}</div>
        </div>
      ))}
      <div style={{
        background: '#f3f4f6', border: '1px solid #e5e7eb', borderRadius: 8,
        padding: '6px 14px', textAlign: 'center', minWidth: 60,
      }}>
        <div style={{ fontSize: 20, fontWeight: 700, color: '#374151' }}>{total}</div>
        <div style={{ fontSize: 10, fontWeight: 600, color: '#6b7280', letterSpacing: 0.5 }}>TOTAL</div>
      </div>
    </div>
  );
}

function ControlsGrid({ enabled, disabled, compact }: { enabled: Set<string>; disabled: Set<string>; compact?: boolean }) {
  const fontSize = compact ? 10 : 11;
  const tagSize = compact ? 9 : 10;
  return (
    <Row gutter={[4, 1]}>
      {ALL_Q_SLOTS.map(c => {
        const state = controlState(c, enabled, disabled);
        const s = STATE_STYLE[state];
        return (
          <Col span={12} key={c.id} style={{ fontSize, lineHeight: 1.7, opacity: s.opacity }}>
            <Tag color={s.color} style={{ fontSize: tagSize, padding: '0 4px' }}>{c.id}</Tag>
            <span style={{ textDecoration: s.strike ? 'line-through' : 'none' }}>{c.name}</span>
          </Col>
        );
      })}
    </Row>
  );
}

function AuditTimeline({ trail }: { trail: OnboardingAuditEntry[] }) {
  if (!trail || trail.length === 0) return <Text type="secondary" style={{ fontSize: 12 }}>No audit entries</Text>;
  return (
    <Timeline style={{ marginTop: 8 }} items={trail.map(e => ({
      color: STATUS_STEPS[e.action]?.color || '#9096ab',
      children: (
        <div style={{ lineHeight: 1.4 }}>
          <Tag color={STATUS_STEPS[e.action]?.color} style={{ fontSize: 10 }}>{e.action}</Tag>
          <Text style={{ fontSize: 11 }}> {(e as any).actor_email || e.actor || 'system'}</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 10 }}>
            {new Date((e as any).timestamp || e.created_at).toLocaleString()}
          </Text>
          {((e as any).comments || e.details) && (
            <div style={{ fontSize: 10, color: '#5f6580', marginTop: 1 }}>{(e as any).comments || e.details}</div>
          )}
        </div>
      ),
    }))} />
  );
}

/* ─── Compact section card ─── */
function Section({ icon, title, tag, children, defaultOpen = true }: {
  icon: React.ReactNode; title: string; tag?: React.ReactNode;
  children: React.ReactNode; defaultOpen?: boolean;
}) {
  return (
    <Collapse
      size="small"
      defaultActiveKey={defaultOpen ? ['s'] : []}
      style={{ marginBottom: 8 }}
      items={[{
        key: 's',
        label: <Space size={6}>{icon}<Text strong style={{ fontSize: 13 }}>{title}</Text>{tag}</Space>,
        children,
      }]}
    />
  );
}

export default function OnboardingApprovals() {
  // v34: default to 'pending_bu'. "All" was removed because no single role
  // holds both BU Head AND CIO approval rights — a BU Head sees Pending BU
  // items, a CIO sees Pending CIO items. Mixing them on one tab blurred
  // the separation-of-duties boundary.
  const [filter, setFilter] = useState<string>('pending_bu');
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
    if (filter === 'pending_bu') return r.status === 'VULN_SCANNED' || r.status === 'SCANNED' || r.status === 'PENDING_BU_REVIEW';
    if (filter === 'pending_cio') return r.status === 'BU_APPROVED' || r.status === 'PENDING_CIO_REVIEW' || r.status === 'PENDING_CIO_APPROVAL';
    if (filter === 'approved') return r.status === 'CIO_APPROVED' || r.status === 'REGISTERED' || r.status === 'ACTIVE';
    if (filter === 'rejected') return r.status === 'REJECTED';
    return false;
  });

  const handleBUApprove = (id: string) => {
    buApprove.mutate({ id }, { onSuccess: () => message.success('BU Head approved') });
  };

  const handleCIOApprove = (id: string) => {
    cioApprove.mutate({ id }, {
      onSuccess: (data: any) => {
        const branch = data?.data?.applied_branch || data?.applied_branch;
        const agentId = data?.data?.agent_id || data?.agent_id;
        if (branch) {
          const gc = (detail as any)?.governance_config || {};
          const enabled = new Set<string>(Array.isArray(gc.enabled_controls) ? gc.enabled_controls : []);
          const disabled = new Set<string>(Array.isArray(gc.disabled_controls) ? gc.disabled_controls : []);
          const states = ALL_Q_SLOTS.map(c => ({ c, state: controlState(c, enabled, disabled) }));
          const counts = states.reduce<Record<AppliedState, number>>(
            (acc, { state }) => ({ ...acc, [state]: (acc[state] || 0) + 1 }),
            { enabled: 0, disabled: 0, always_on: 0, reserved: 0 },
          );
          const titleText = `${counts.enabled + counts.always_on} of ${CONTROL_COUNTS.active_total} governance controls active` +
            (counts.disabled > 0 ? ` — ${counts.disabled} disabled` : '') +
            ` (${CONTROL_COUNTS.reserved} reserved slots)`;
          Modal.success({
            title: 'Agent Registered + Governance Applied',
            width: '90vw',
            centered: true,
            content: (
              <div style={{ marginTop: 12 }}>
                <Row gutter={16}>
                  <Col span={12}>
                    <Descriptions bordered size="small" column={1}>
                      <Descriptions.Item label="Agent ID"><Text code>{agentId}</Text></Descriptions.Item>
                      <Descriptions.Item label="Branch"><Tag color="purple" style={{ fontFamily: 'monospace' }}>{branch}</Tag></Descriptions.Item>
                      <Descriptions.Item label="Frameworks">
                        {(Array.isArray((scanReport || {}).frameworks_detected) && (scanReport as any).frameworks_detected.length > 0)
                          ? (scanReport as any).frameworks_detected.map((f: string) => <Tag key={f} color="blue">{f}</Tag>)
                          : <Tag color="blue">{detail?.framework}</Tag>}
                      </Descriptions.Item>
                      <Descriptions.Item label="Integration Points">
                        {Array.isArray((scanReport || {} as any).integration_points) ? (scanReport as any).integration_points.length : 0} file(s) modified
                      </Descriptions.Item>
                    </Descriptions>
                    {detail?.repo_url && (
                      <Button type="primary" icon={<GithubOutlined />} style={{ marginTop: 12 }}
                        href={`${detail.repo_url.replace('.git', '')}/tree/${branch}`} target="_blank">
                        View Branch on GitHub
                      </Button>
                    )}
                  </Col>
                  <Col span={12}>
                    <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 2 }}>{titleText}</Text>
                    <Space size={6} style={{ marginBottom: 8, fontSize: 10 }}>
                      <Tag color="green" style={{ fontSize: 10 }}>{counts.enabled} enabled</Tag>
                      <Tag color="blue" style={{ fontSize: 10 }}>{counts.always_on} always-on</Tag>
                      {counts.disabled > 0 && <Tag color="red" style={{ fontSize: 10 }}>{counts.disabled} disabled</Tag>}
                      <Tag style={{ fontSize: 10 }}>{counts.reserved} reserved</Tag>
                    </Space>
                    <div style={{ fontSize: 11, lineHeight: 1.6 }}>
                      <Row gutter={[4, 2]}>
                        {states.map(({ c, state }) => {
                          const s = STATE_STYLE[state];
                          return (
                            <Col span={12} key={c.id} style={{ opacity: s.opacity }}>
                              <Tag color={s.color} style={{ fontSize: 10 }}>{c.id}</Tag>
                              <span style={{ textDecoration: s.strike ? 'line-through' : 'none' }}>{c.name}</span>
                            </Col>
                          );
                        })}
                      </Row>
                    </div>
                  </Col>
                </Row>
              </div>
            ),
          });
        } else {
          message.success('CIO approved — agent registered');
        }
      },
    });
  };

  const handleReject = (id: string) => {
    const isCIO = detail?.status === 'BU_APPROVED' || detail?.status === 'PENDING_CIO_APPROVAL';
    const mutate = isCIO ? cioApprove : buApprove;
    mutate.mutate({ id, action: 'reject', comments: rejectComment } as any, {
      onSuccess: () => { message.success('Request rejected'); setSelectedId(null); setRejectComment(''); },
    });
  };

  const handleDownloadPdf = async (id: string) => {
    setPdfLoading(true);
    try { await downloadVulnPdf(id); } catch { message.error('Failed to download PDF'); }
    setPdfLoading(false);
  };

  const columns = [
    { title: 'Code', dataIndex: 'agent_code', key: 'code',
      render: (v: string) => <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 11 }}>{v}</Tag> },
    { title: 'Agent', dataIndex: 'agent_name', key: 'name', render: (v: string, r: OnboardingRequest) =>
      <Button type="link" style={{ padding: 0, fontWeight: 600 }} onClick={(e) => { e.stopPropagation(); setSelectedId(r.id); }}>{v}</Button> },
    { title: 'BU', dataIndex: 'bu_name', key: 'bu', render: (v: string, r: OnboardingRequest) => <Tag>{v || (r as any).bu || '—'}</Tag> },
    { title: 'Framework', dataIndex: 'framework', key: 'fw' },
    { title: 'Criticality', dataIndex: 'criticality', key: 'crit',
      render: (v: string) => <RiskBadge risk={v || 'STANDARD'} /> },
    { title: 'Status', dataIndex: 'status', key: 'status',
      render: (v: string) => <StatusBadge status={v?.toLowerCase() || 'pending'} /> },
    { title: 'Submitted', dataIndex: 'created_at', key: 'time',
      render: (v: string) => v ? new Date(v).toLocaleDateString() : '—' },
  ];

  const scanReport = detail?.scan_report_json || (detail as any)?.scan_report;
  const rawVulnSummary = (detail?.vuln_summary_json || (detail as any)?.vuln_summary) as Record<string, unknown> | null;
  const vulnScanStatus: string = (detail as any)?.vuln_scan_status || '';
  const aegisError: string = (rawVulnSummary?._aegis_error as string) || (rawVulnSummary?.error as string) || '';
  const vulnSummary = rawVulnSummary && Object.keys(rawVulnSummary).some(k => !k.startsWith('_') && k !== 'error')
    ? rawVulnSummary : null;

  /* ═══════════════════════════════════════════════════════════
     FULL-PAGE DETAIL VIEW  (replaces the narrow drawer)
     ═══════════════════════════════════════════════════════════ */
  if (selectedId && detail) {
    const sr = scanReport || {};
    const ips: any[] = Array.isArray(sr.integration_points) ? sr.integration_points : [];
    const fws: string[] = Array.isArray(sr.frameworks_detected) ? sr.frameworks_detected : [];
    const primaryFw = sr.primary_framework || detail.framework || '';
    const filesScanned = sr.python_files_scanned || sr.files_scanned || 0;
    const bu = (detail as any).bu_name || detail.bu || '';
    const budget = (detail as any).governance_config?.cost?.workflow_budget_usd || (detail as any).workflow_budget_usd || 5.0;
    const hasBranch = !!(detail as any).applied_branch;
    const isBUPending = detail.status === 'VULN_SCANNED' || detail.status === 'SCANNED' || detail.status === 'PENDING_BU_REVIEW';
    const isCIOPending = detail.status === 'BU_APPROVED' || detail.status === 'PENDING_CIO_APPROVAL';

    // Scan-quality guardrail: if the scanner reported zero govern()
    // integration points (no framework auto-detected AND no
    // `# acp:inject` sentinel comments found), block BU/CIO approval.
    // Otherwise ACP Apply would push an empty branch and the agent
    // would run ungoverned in production. Surface EVERY scan warning
    // in a banner so operators can see what the scanner found.
    const scanWarnings: string[] = Array.isArray(sr.scan_warnings) ? sr.scan_warnings : [];
    const hasNoIntegrationPoints = scanWarnings.some((w: string) => w.startsWith('NO_INTEGRATION_POINTS'));
    const approvalBlocked = hasNoIntegrationPoints;
    const blockedReason = hasNoIntegrationPoints
      ? 'The scanner found no govern() integration points. Add a `# acp:inject` comment above your agent\'s compile/build line and re-run the onboarding, or specify the integration point manually.'
      : '';

    return (
      <div style={{ overflow: 'hidden' }}>
        {/* Header bar */}
        <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, gap: 8 }}>
          <Space size="small" wrap>
            <Button icon={<ArrowLeftOutlined />} onClick={() => { setSelectedId(null); setRejectComment(''); }}>Back</Button>
            <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 13, padding: '2px 8px' }}>{detail.agent_code}</Tag>
            <Text strong style={{ fontSize: 16 }}>{detail.agent_name}</Text>
            <StatusBadge status={detail.status?.toLowerCase() || 'pending'} />
          </Space>

          {/* Approval actions — top right */}
          {isAdmin && (isBUPending || isCIOPending) && (
            <Space size="small" wrap>
              {isBUPending && (
                <Tooltip title={approvalBlocked ? blockedReason : ''}>
                  <Button type="primary" size="small" icon={<CheckCircleOutlined />}
                    loading={buApprove.isPending} disabled={approvalBlocked}
                    onClick={() => handleBUApprove(detail.id)}>BU Approve</Button>
                </Tooltip>
              )}
              {isCIOPending && (
                <Tooltip title={approvalBlocked ? blockedReason : ''}>
                  <Button type="primary" size="small" icon={<CheckCircleOutlined />}
                    loading={cioApprove.isPending} disabled={approvalBlocked}
                    onClick={() => handleCIOApprove(detail.id)}
                    style={{ background: approvalBlocked ? undefined : '#059669' }}>CIO Approve & Register</Button>
                </Tooltip>
              )}
              <Popconfirm title="Reject?" description={
                <Input.TextArea value={rejectComment} onChange={e => setRejectComment(e.target.value)}
                  placeholder="Reason" rows={2} style={{ width: 250 }} />
              } onConfirm={() => handleReject(detail.id)}>
                <Button danger size="small" icon={<CloseCircleOutlined />}>Reject</Button>
              </Popconfirm>
            </Space>
          )}
        </div>

        {/* Scan-quality warnings — red when blocking, orange otherwise */}
        {scanWarnings.length > 0 && (
          <Alert
            type={approvalBlocked ? 'error' : 'warning'}
            showIcon
            icon={<ExclamationCircleOutlined />}
            style={{ marginBottom: 12 }}
            message={
              approvalBlocked
                ? `Approval blocked — ${scanWarnings.length} scan warning(s)`
                : `${scanWarnings.length} scan warning(s)`
            }
            description={
              <div style={{ fontSize: 12 }}>
                <ul style={{ margin: '4px 0 8px 16px', paddingLeft: 0 }}>
                  {scanWarnings.map((w: string, i: number) => (
                    <li key={i}>
                      <Text code style={{ fontSize: 11 }}>{w.split(':')[0]}</Text>
                      {' — '}
                      {w.includes(':') ? w.substring(w.indexOf(':') + 1).trim() : ''}
                    </li>
                  ))}
                </ul>
                {hasNoIntegrationPoints && (
                  <div style={{ background: '#fff1f0', border: '1px solid #ffccc7', borderRadius: 4, padding: 8, marginTop: 4 }}>
                    <Text strong style={{ fontSize: 12 }}>How to fix:</Text>
                    <div style={{ fontSize: 11, marginTop: 4 }}>
                      Add a <Text code style={{ fontSize: 10 }}># acp:inject</Text> comment on the line
                      immediately above your agent's compile or build call, commit, and re-submit
                      this onboarding. Example:
                      <pre style={{ fontSize: 10, margin: '6px 0', padding: '6px 8px', background: '#fff', borderRadius: 3, border: '1px solid #ffccc7' }}>
{`# acp:inject
compiled = my_orchestrator.build(tools=[...])`}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            }
          />
        )}

        {/* ── Responsive 3-column layout ── */}
        <Row gutter={[12, 12]}>
          {/* ── LEFT: Agent Info + Audit Trail ── */}
          <Col xs={24} md={12} xl={6}>
            <Card size="small" title={<Text strong style={{ fontSize: 13 }}>Agent Details</Text>}
              style={{ marginBottom: 8 }} styles={{ body: { padding: '8px 12px' } }}>
              <Descriptions size="small" column={1} labelStyle={{ fontSize: 11, color: '#6b7280', width: 80, padding: '4px 8px' }}
                contentStyle={{ fontSize: 12, padding: '4px 8px' }}>
                <Descriptions.Item label="BU"><Tag>{bu}</Tag></Descriptions.Item>
                <Descriptions.Item label="Process">{detail.process_name || '—'}</Descriptions.Item>
                <Descriptions.Item label="Framework"><Tag color="blue">{detail.framework}</Tag></Descriptions.Item>
                <Descriptions.Item label="Criticality"><RiskBadge risk={detail.criticality || 'STANDARD'} /></Descriptions.Item>
                <Descriptions.Item label="Risk"><RiskBadge risk={detail.risk_level || 'MEDIUM'} /></Descriptions.Item>
                <Descriptions.Item label="Budget">${budget}</Descriptions.Item>
                <Descriptions.Item label="Repo">
                  <Text code style={{ fontSize: 9, wordBreak: 'break-all', lineHeight: 1.3 }}>{detail.repo_url || 'None'}</Text>
                </Descriptions.Item>
              </Descriptions>
            </Card>

            <Section icon={<AuditOutlined />} title="Audit Trail" defaultOpen={true}>
              <AuditTimeline trail={trail || []} />
            </Section>
          </Col>

          {/* ── MIDDLE: Scan Report + Vulnerability Report ── */}
          <Col xs={24} md={12} xl={9}>
            {scanReport && (
              <Section icon={<FileSearchOutlined />} title="ACP Scan Report"
                tag={<Tag color="green" style={{ fontSize: 10 }}>Completed</Tag>}>
                <Row gutter={8} style={{ marginBottom: 8 }}>
                  <Col span={8}>
                    <div style={{ background: '#f0f5ff', borderRadius: 6, padding: '6px 10px', textAlign: 'center' }}>
                      <div style={{ fontSize: 18, fontWeight: 700, color: '#2563eb' }}>{filesScanned}</div>
                      <div style={{ fontSize: 10, color: '#6b7280' }}>Files Scanned</div>
                    </div>
                  </Col>
                  <Col span={8}>
                    <div style={{ background: '#f0fdf4', borderRadius: 6, padding: '6px 10px', textAlign: 'center' }}>
                      <div style={{ fontSize: 18, fontWeight: 700, color: '#16a34a' }}>{ips.length}</div>
                      <div style={{ fontSize: 10, color: '#6b7280' }}>Integration Pts</div>
                    </div>
                  </Col>
                  <Col span={8}>
                    <div style={{ background: '#faf5ff', borderRadius: 6, padding: '6px 10px', textAlign: 'center' }}>
                      <div style={{ fontSize: 18, fontWeight: 700, color: '#7c3aed' }}>{fws.length}</div>
                      <div style={{ fontSize: 10, color: '#6b7280' }}>Frameworks</div>
                    </div>
                  </Col>
                </Row>
                {fws.length > 0 && (
                  <div style={{ marginBottom: 6 }}>
                    <Text style={{ fontSize: 11, color: '#6b7280' }}>Frameworks: </Text>
                    {fws.map(f => <Tag key={f} color="blue" style={{ fontSize: 10 }}>{f}</Tag>)}
                  </div>
                )}
                {ips.length > 0 && (
                  <Table size="small" pagination={false}
                    dataSource={ips.map((ip: any, i: number) => ({ ...ip, _key: i }))} rowKey="_key"
                    columns={[
                      { title: 'File', dataIndex: 'file', render: (v: string) => <Text code style={{ fontSize: 10 }}>{v}</Text> },
                      { title: 'Line', dataIndex: 'line_number', width: 50, render: (v: number) => v || '—' },
                      { title: 'Type', dataIndex: 'type', width: 80, render: (v: string) => <Tag color="geekblue" style={{ fontSize: 10 }}>{v || 'compile'}</Tag> },
                    ]} />
                )}
              </Section>
            )}

            <Section icon={<BugOutlined />} title="AEGIS Vulnerability Report"
              tag={
                vulnScanStatus === 'failed' ? <Tag color="red" style={{ fontSize: 10 }}>Failed</Tag> :
                vulnScanStatus === 'completed' ? <Tag color="green" style={{ fontSize: 10 }}>Completed</Tag> :
                vulnScanStatus === 'no_findings' ? <Tag color="blue" style={{ fontSize: 10 }}>No findings</Tag> :
                vulnScanStatus === 'scanning' ? <Tag color="orange" style={{ fontSize: 10 }}>Scanning…</Tag> :
                <Tag color="default" style={{ fontSize: 10 }}>N/A</Tag>
              }>
              {vulnScanStatus === 'failed' ? (
                <Text type="danger" style={{ fontSize: 12 }}>
                  Scan failed: {aegisError || 'repo may require access token, or scanner module is unavailable.'}
                </Text>
              ) : vulnSummary ? (
                <Space direction="vertical" style={{ width: '100%' }} size={8}>
                  <SeverityBoxes summary={vulnSummary} />
                  {((detail as any).vuln_pdf_path || (detail as any).vuln_pdf_data) && (
                    <Button icon={<DownloadOutlined />} type="primary" ghost size="small"
                      loading={pdfLoading} onClick={() => handleDownloadPdf(detail.id)}>
                      Download AEGIS PDF
                    </Button>
                  )}
                </Space>
              ) : vulnScanStatus === 'no_findings' ? (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  Scan completed cleanly — no vulnerabilities detected.
                </Text>
              ) : (
                <Text type="secondary" style={{ fontSize: 12 }}>No vulnerability data available.</Text>
              )}
            </Section>
          </Col>

          {/* ── RIGHT: ACP Applied + 35 Controls ── */}
          <Col xs={24} md={24} xl={9}>
            {hasBranch ? (
              <>
                <Section icon={<BranchesOutlined style={{ color: '#16a34a' }} />} title="ACP Governance Applied"
                  tag={<Tag color="green" style={{ fontSize: 10 }}>{(detail as any).applied_branch}</Tag>}>
                  <Descriptions size="small" column={1} labelStyle={{ fontSize: 11, color: '#6b7280', width: 80, padding: '3px 8px' }}
                    contentStyle={{ fontSize: 11, padding: '3px 8px' }}>
                    <Descriptions.Item label="Branch">
                      <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 10, wordBreak: 'break-all' }}>{(detail as any).applied_branch}</Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label="Framework"><Tag color="blue">{primaryFw}</Tag></Descriptions.Item>
                    <Descriptions.Item label="Scanned"><strong>{filesScanned}</strong> files</Descriptions.Item>
                    <Descriptions.Item label="Points"><strong>{ips.length}</strong> integration(s)</Descriptions.Item>
                  </Descriptions>

                  {/* Injected code */}
                  <Text strong style={{ fontSize: 11, display: 'block', marginTop: 6 }}>Injected Code:</Text>
                  <pre style={{
                    fontSize: 10, background: '#1e1e1e', color: '#d4d4d4', padding: 10, borderRadius: 6,
                    overflow: 'auto', maxHeight: 140, margin: '4px 0', whiteSpace: 'pre-wrap', wordBreak: 'break-all',
                  }}>{
ips.length > 0
  ? `# File: ${ips[0].file}${ips[0].line_number ? ` (line ${ips[0].line_number})` : ''}
from acp import govern
${ips[0].variable || 'compiled'} = govern(
    ${ips[0].variable || 'compiled'},
    name="${detail.agent_name}",
    bu="${bu}", budget=${budget},
    dashboard_url=os.environ.get("ACP_DASHBOARD_URL"),
    license_key=os.environ.get("ACP_LICENSE_KEY"),
)  # 36 active controls`
  : `from acp import govern
compiled = govern(compiled, name="${detail.agent_name}",
    bu="${bu}", budget=${budget})`
                  }</pre>

                  {/* Files modified */}
                  <Text strong style={{ fontSize: 11, display: 'block', marginTop: 4 }}>Files Modified:</Text>
                  <Space wrap size={4} style={{ marginTop: 2 }}>
                    {ips.map((ip: any, i: number) => (
                      <Tag key={i} color="green" style={{ fontSize: 10 }}>{ip.file}</Tag>
                    ))}
                    <Tag style={{ fontSize: 10 }}>.env.sample</Tag>
                    <Tag style={{ fontSize: 10 }}>requirements.txt</Tag>
                    <Tag style={{ fontSize: 10 }}>.acp_scan_report.json</Tag>
                  </Space>

                  {detail.repo_url && (
                    <div style={{ marginTop: 8 }}>
                      <Button type="primary" size="small" icon={<GithubOutlined />}
                        href={`${detail.repo_url.replace('.git', '')}/tree/${(detail as any).applied_branch}`} target="_blank">
                        View on GitHub
                      </Button>
                    </div>
                  )}
                </Section>

                {/* Governance controls — post-approval, reflecting what was actually applied */}
                <Card size="small" style={{ marginBottom: 8 }}
                  title={<Space size={6}><SafetyCertificateOutlined style={{ color: '#6366f1' }} />
                    <Text strong style={{ fontSize: 13 }}>Governance Controls Applied</Text></Space>}
                  styles={{ body: { padding: '6px 12px' } }}>
                  <ControlsGrid
                    enabled={new Set<string>(Array.isArray(((detail as any)?.governance_config)?.enabled_controls) ? ((detail as any).governance_config.enabled_controls as string[]) : [])}
                    disabled={new Set<string>(Array.isArray(((detail as any)?.governance_config)?.disabled_controls) ? ((detail as any).governance_config.disabled_controls as string[]) : [])}
                    compact={false}
                  />
                </Card>
              </>
            ) : (
              /* Before CIO approval — show what will happen */
              <Card size="small" style={{ marginBottom: 8, border: '1px dashed #d9d9d9' }}
                title={<Space size={6}><BranchesOutlined style={{ color: '#9096ab' }} />
                  <Text strong style={{ fontSize: 13, color: '#9096ab' }}>ACP Governance</Text>
                  <Tag>Pending CIO Approval</Tag></Space>}
                styles={{ body: { padding: '12px' } }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  After CIO approves, ACP will:
                </Text>
                <ul style={{ fontSize: 12, color: '#6b7280', margin: '8px 0', paddingLeft: 20 }}>
                  <li>Inject <code>govern()</code> at {ips.length || '0'} integration point(s)</li>
                  <li>Create branch <code>acp/govern-{detail.agent_code?.toLowerCase()}</code></li>
                  <li>Add <code>.env.sample</code> with ACP config</li>
                  <li>Add <code>acp-sdk</code> to requirements.txt</li>
                  <li>Enable {CONTROL_COUNTS.active_total} active governance controls ({CONTROL_COUNTS.always_on} always-on + {CONTROL_COUNTS.toggleable} toggleable)</li>
                </ul>

                {/* Preview of the submitted control selection */}
                <Collapse size="small" items={[{
                  key: 'controls-preview',
                  label: <Text style={{ fontSize: 11 }}>
                    {CONTROL_COUNTS.active_total} controls (will be applied) · {CONTROL_COUNTS.reserved} reserved
                  </Text>,
                  children: (
                    <ControlsGrid
                      enabled={new Set<string>(Array.isArray(((detail as any)?.governance_config)?.enabled_controls) ? ((detail as any).governance_config.enabled_controls as string[]) : [])}
                      disabled={new Set<string>(Array.isArray(((detail as any)?.governance_config)?.disabled_controls) ? ((detail as any).governance_config.disabled_controls as string[]) : [])}
                      compact
                    />
                  ),
                }]} />
              </Card>
            )}
          </Col>
        </Row>
      </div>
    );
  }

  /* ═══════════════════════════════════════════════════════════
     TABLE VIEW  (default — no item selected)
     ═══════════════════════════════════════════════════════════ */
  return (
    <>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center',
                    justifyContent: 'space-between', gap: 12, marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>Onboarding Approvals</Title>

        <Space size={8}>
          <Text type="secondary" style={{ fontSize: 13 }}>Filter:</Text>
          <Select
            value={filter}
            onChange={v => setFilter(v)}
            style={{ minWidth: 200 }}
            options={[
              { value: 'pending_bu', label: 'Pending BU Approval' },
              { value: 'pending_cio', label: 'Pending CIO Approval' },
              { value: 'approved', label: 'Approved' },
              { value: 'rejected', label: 'Rejected' },
            ]}
          />
          <Tag color="default" style={{ fontSize: 11 }}>
            {filtered.length} {filtered.length === 1 ? 'request' : 'requests'}
          </Tag>
        </Space>
      </div>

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
    </>
  );
}
