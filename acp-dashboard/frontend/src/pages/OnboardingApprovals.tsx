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
  useAuditTrail, downloadVulnPdf, usePipelineStatus, useRetryPR,
  useMarkApplied, downloadPatchBundle,
} from '../api/hooks/useOnboarding';
import { useAuth, roleSatisfies } from '../api/hooks/useAuth';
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
  // Sandbox-verify-then-PR pipeline (v60) audit actions
  PIPELINE_DISPATCHED: { color: '#0891b2', order: 5 },
  PR_RETRY_ATTEMPTED: { color: '#0891b2', order: 6 },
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

/* ─── Sandbox-verify-then-PR pipeline status card (v60 + v60.1 zip) ─── */
function PipelineStatusCard({
  detail, pipelineStatus, isAdmin, retryPending, onRetry,
  markAppliedPending, onMarkApplied, onDownloadBundle, downloadPending,
}: {
  detail: any;
  pipelineStatus: any;
  isAdmin: boolean;
  retryPending: boolean;
  onRetry: () => void;
  markAppliedPending: boolean;
  onMarkApplied: () => void;
  onDownloadBundle: () => void;
  downloadPending: boolean;
}) {
  const status: string = detail.status;
  const sourceType: string = detail.source_type || 'github';
  const isZip = sourceType === 'zip';
  const sb = pipelineStatus?.sandbox_run;
  const lastError: string = pipelineStatus?.last_error || detail.last_error || '';

  // Style + headline per state. Headline copy differs for zip vs github
  // because the success/failure semantics differ — zip never pushes, never
  // opens a PR, just produces a downloadable bundle.
  const headline =
    status === 'SANDBOX_VERIFYING' ? 'Sandbox verification in progress'
    : status === 'PR_OPEN' ? 'Pull request opened on customer repo'
    : status === 'PATCH_READY' ? 'Patch bundle ready for download'
    : status === 'SANDBOX_FAILED' ? (isZip
        ? 'Sandbox failed — no patch bundle generated'
        : 'Sandbox failed — no code pushed to your repo')
    : status === 'PR_CREATE_FAILED' ? 'Sandbox passed, but PR creation failed'
    : status === 'APPLY_FAILED' ? 'Apply failed — pipeline could not start'
    : status;

  const alertType: 'info' | 'success' | 'error' | 'warning' =
    status === 'SANDBOX_VERIFYING' ? 'info'
    : status === 'PR_OPEN' || status === 'PATCH_READY' ? 'success'
    : status === 'PR_CREATE_FAILED' ? 'warning'
    : 'error';

  return (
    <Alert
      type={alertType}
      showIcon
      style={{ marginBottom: 12 }}
      message={
        <Space>
          {status === 'SANDBOX_VERIFYING' && <Spin size="small" />}
          <Text strong>{headline}</Text>
        </Space>
      }
      description={
        <div style={{ fontSize: 12 }}>
          {sb && (
            <div style={{ marginTop: 6 }}>
              <Text strong style={{ fontSize: 11 }}>ACP probes:</Text>{' '}
              <Tag color="green">{sb.passed} pass</Tag>
              <Tag color="red">{sb.failed} fail</Tag>
              <Tag>{sb.skipped} skip</Tag>
              <Text type="secondary" style={{ fontSize: 11 }}>of {sb.total}</Text>
              {sb.customer_pytest_total > 0 && (
                <span style={{ marginLeft: 12 }}>
                  <Text strong style={{ fontSize: 11 }}>Your pytest:</Text>{' '}
                  <Tag color="green">{sb.customer_pytest_passed} pass</Tag>
                  <Tag color="red">{sb.customer_pytest_failed} fail</Tag>
                  <Text type="secondary" style={{ fontSize: 11 }}>of {sb.customer_pytest_total}</Text>
                </span>
              )}
            </div>
          )}
          {pipelineStatus?.pr_url && (
            <div style={{ marginTop: 6 }}>
              <Button type="link" href={pipelineStatus.pr_url} target="_blank" icon={<GithubOutlined />}
                style={{ padding: 0 }}>
                Open PR on GitHub
              </Button>
            </div>
          )}
          {status === 'PATCH_READY' && (
            <div style={{ marginTop: 8 }}>
              <Space wrap>
                <Button size="small" type="primary" icon={<DownloadOutlined />}
                  loading={downloadPending} onClick={onDownloadBundle}>
                  Download patch bundle
                </Button>
                <Button size="small" icon={<CheckCircleOutlined />}
                  loading={markAppliedPending} onClick={onMarkApplied}>
                  I've applied this — flip to ACTIVE
                </Button>
              </Space>
              <div style={{ marginTop: 6, fontSize: 11, color: '#6b7280' }}>
                The bundle contains a unified diff (<code>.acp_patch.diff</code>), the modified
                files at their original repo paths, and an <code>APPLY.md</code> with two
                apply paths (<code>git apply</code> or manual copy). Status stays in
                PATCH_READY until you confirm — that's how the operator knows the rollout
                isn't complete yet.
              </div>
            </div>
          )}
          {pipelineStatus?.applied_branch && status !== 'PR_OPEN' && (
            <div style={{ marginTop: 4, fontSize: 11 }}>
              <Text type="secondary">Apply branch pushed: </Text>
              <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 10 }}>
                {pipelineStatus.applied_branch}
              </Tag>
            </div>
          )}
          {lastError && (
            <div style={{ marginTop: 6, padding: 8, background: '#fff1f0', borderRadius: 4,
                          border: '1px solid #ffccc7', fontSize: 11, fontFamily: 'monospace',
                          whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
              {lastError}
            </div>
          )}
          {status === 'PR_CREATE_FAILED' && isAdmin && (
            <div style={{ marginTop: 8 }}>
              <Button size="small" type="primary" loading={retryPending} onClick={onRetry}
                icon={<GithubOutlined />}>
                Retry PR creation
              </Button>
              <Text type="secondary" style={{ marginLeft: 8, fontSize: 11 }}>
                {lastError.startsWith('INSUFFICIENT_TOKEN_SCOPE')
                  ? 'Customer must regenerate the token with `repo` scope, then click Retry.'
                  : 'Branch is already on the customer\'s repo — only the PR call needs to retry.'}
              </Text>
            </div>
          )}
          {status === 'SANDBOX_FAILED' && (
            <div style={{ marginTop: 6, fontSize: 11, color: '#6b7280' }}>
              Nothing was pushed to the customer's repository. Address the failure above
              and re-submit onboarding (or contact ACP support if the failure looks
              environmental).
            </div>
          )}
        </div>
      }
    />
  );
}

interface Props {
  /** Pre-select a filter tab; used by role-specific wrappers
   *  (BUQueue, CIOQueue, MySubmissions). Defaults to 'pending_bu'. */
  defaultFilter?: 'pending_bu' | 'pending_cio' | 'approved' | 'pipeline_failed' | 'rejected' | 'my-submissions';
  /** Hide the filter-tabs row (lock the page to the default filter).
   *  Used by role-specific wrappers so each landing page is single-purpose. */
  hideTabs?: boolean;
  /** Override the page heading; defaults to "Onboarding Approvals". */
  title?: string;
}

export default function OnboardingApprovals({
  defaultFilter = 'pending_bu',
  hideTabs = false,
  title,
}: Props = {}) {
  // v34: default to 'pending_bu'. "All" was removed because no single role
  // holds both BU Head AND CIO approval rights — a BU Head sees Pending BU
  // items, a CIO sees Pending CIO items. Mixing them on one tab blurred
  // the separation-of-duties boundary.
  // PR B (v60.15): role-specific wrappers may pre-select a filter and lock
  // the tabs row, so each role lands on a single-purpose page.
  const [filter, setFilter] = useState<string>(defaultFilter);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rejectComment, setRejectComment] = useState('');
  const [pdfLoading, setPdfLoading] = useState(false);

  const { data: requests, isLoading } = useOnboardingRequests();
  const { data: detail } = useOnboardingRequest(selectedId);
  const { data: trail } = useAuditTrail(selectedId);
  const { data: auth } = useAuth();
  const buApprove = useBUApprove();
  const cioApprove = useCIOApprove();
  // Sandbox-verify-then-PR pipeline state — polls every 3s while transient.
  const { data: pipelineStatus } = usePipelineStatus(selectedId, detail?.status);
  const retryPR = useRetryPR();
  const markApplied = useMarkApplied();
  const [bundleDownloadPending, setBundleDownloadPending] = useState(false);

  const userEmail = auth?.user?.email || '';
  // PR B (v60.15): replaced the legacy hardcoded 'kmsb80@gmail.com' check
  // with a role-driven gate. cio + admin can approve anything; bu_head
  // can approve only their pinned BU's items (backend enforces too — see
  // /api/onboarding/{id}/bu-approve).
  const isAdmin = roleSatisfies(auth?.user?.role, 'cio');

  const filtered = (Array.isArray(requests) ? requests : []).filter(r => {
    if (filter === 'pending_bu') return r.status === 'VULN_SCANNED' || r.status === 'SCANNED' || r.status === 'PENDING_BU_REVIEW';
    if (filter === 'pending_cio') return r.status === 'BU_APPROVED' || r.status === 'PENDING_CIO_REVIEW' || r.status === 'PENDING_CIO_APPROVAL';
    if (filter === 'approved') return r.status === 'CIO_APPROVED' || r.status === 'REGISTERED' || r.status === 'ACTIVE'
      || r.status === 'SANDBOX_VERIFYING' || r.status === 'PR_OPEN' || r.status === 'PATCH_READY' || r.status === 'AWAITING_SETUP';
    if (filter === 'pipeline_failed') return r.status === 'SANDBOX_FAILED' || r.status === 'PR_CREATE_FAILED' || r.status === 'APPLY_FAILED';
    if (filter === 'rejected') return r.status === 'REJECTED';
    if (filter === 'my-submissions') return userEmail && r.submitted_by === userEmail;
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
            {/* v60.1 — surface the source so operators know whether to expect a PR or a patch bundle */}
            {(detail as any).source_type === 'zip' ? (
              <Tag color="cyan" icon={<FileSearchOutlined />} style={{ fontSize: 11 }}>Zip Upload</Tag>
            ) : (
              <Tag color="default" icon={<GithubOutlined />} style={{ fontSize: 11 }}>Git</Tag>
            )}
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

        {/* Sandbox-verify-then-PR pipeline status (v60) — only visible
            once the request reaches a pipeline state. Polls every 3s
            while the pipeline is running; quietens once terminal. */}
        {(detail.status === 'SANDBOX_VERIFYING' || detail.status === 'PR_OPEN'
          || detail.status === 'PATCH_READY'
          || detail.status === 'SANDBOX_FAILED' || detail.status === 'PR_CREATE_FAILED'
          || detail.status === 'APPLY_FAILED') && (
          <PipelineStatusCard
            detail={detail}
            pipelineStatus={pipelineStatus}
            isAdmin={isAdmin}
            retryPending={retryPR.isPending}
            onRetry={() => {
              retryPR.mutate(detail.id, {
                onSuccess: (d: any) => {
                  if (d?.pr_url) message.success(`PR opened: ${d.pr_url}`);
                  else message.info('Retry attempted');
                },
                onError: (e: any) => {
                  message.error(e?.response?.data?.error || 'Retry failed');
                },
              });
            }}
            markAppliedPending={markApplied.isPending}
            onMarkApplied={() => {
              markApplied.mutate(detail.id, {
                onSuccess: () => message.success('Marked as applied — agent now ACTIVE'),
                onError: (e: any) => message.error(e?.response?.data?.error || 'Mark-applied failed'),
              });
            }}
            downloadPending={bundleDownloadPending}
            onDownloadBundle={() => {
              setBundleDownloadPending(true);
              downloadPatchBundle(detail.id, detail.patched_bundle_filename || undefined)
                .catch((e: any) => message.error(e?.response?.data?.error || 'Download failed'))
                .finally(() => setBundleDownloadPending(false));
            }}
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
        <Title level={3} style={{ margin: 0 }}>{title || 'Onboarding Approvals'}</Title>

        <Space size={8}>
          {!hideTabs && <Text type="secondary" style={{ fontSize: 13 }}>Filter:</Text>}
          {!hideTabs && (
            <Select
              value={filter}
              onChange={v => setFilter(v)}
              style={{ minWidth: 200 }}
              options={[
                { value: 'pending_bu', label: 'Pending BU Approval' },
                { value: 'pending_cio', label: 'Pending CIO Approval' },
                { value: 'approved', label: 'Approved / Verifying / PR Open' },
                { value: 'pipeline_failed', label: 'Pipeline Failed' },
                { value: 'rejected', label: 'Rejected' },
                { value: 'my-submissions', label: 'My submissions' },
              ]}
            />
          )}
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
