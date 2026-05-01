import { useState } from 'react';
import {
  Typography, Card, Table, Tag, Button, Modal, Input, Form, Select, Space,
  message, DatePicker, Row, Col, Statistic, Spin, Checkbox, Alert, Collapse,
} from 'antd';
import {
  FileProtectOutlined, CheckCircleOutlined, DownloadOutlined,
  PlusOutlined, EditOutlined, ThunderboltFilled,
} from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';
import dayjs from 'dayjs';
import { useAiPolicyDraft } from '../store/useAiPolicyDraft';
import { useGuideStore } from '../store/useGuideStore';

interface AIPolicy {
  id: string;
  title: string;
  version: string;
  bu: string;
  status: 'draft' | 'board_approved' | 'superseded';
  body_md: string;
  jurisdictions: string[];
  approved_by: string;
  approved_role: string;
  approved_at: string | null;
  board_minutes_ref: string;
  next_review_at: string | null;
  pdf_sha256: string;
  updated_at: string;
}

// Mirrors _ALLOWED_AI_POLICY_JURISDICTIONS in app.py. The four AI-specific
// regulators that drive a board-approved policy artifact. GDPR / DPDPA /
// OWASP are tracked separately as cross-cutting controls.
const JURISDICTION_OPTIONS = [
  { value: 'rbi_free_ai',  label: 'RBI FREE-AI (India)' },
  { value: 'eu_ai_act',    label: 'EU AI Act' },
  { value: 'uk_ai',        label: 'UK AI Principles' },
  { value: 'nist_ai_rmf',  label: 'NIST AI RMF (US)' },
];

const JURISDICTION_BADGE: Record<string, { label: string; color: string }> = {
  rbi_free_ai: { label: 'RBI',  color: 'magenta' },
  eu_ai_act:   { label: 'EU',   color: 'blue' },
  uk_ai:       { label: 'UK',   color: 'geekblue' },
  nist_ai_rmf: { label: 'NIST', color: 'cyan' },
};

function usePolicies() {
  return useQuery<{ policies: AIPolicy[] }>({
    queryKey: ['ai-policy'],
    queryFn: () => api.get('/api/ai-policy').then((r) => r.data),
    refetchInterval: 30000,
    retry: false,
  });
}

const STATUS_COLOR: Record<string, string> = {
  draft: 'default',
  board_approved: 'green',
  superseded: 'orange',
};

// ── Phase 5c: Q smart-interview draft banner ───────────────────────────
//
// Renders only when the user landed on /ai-policy from the ai-policy
// smart-interview (draft is non-null). One-click "Apply Q's draft"
// POSTs to /api/ai-policy with the synthesizer's full payload. Status
// starts as 'draft' — operator clicks "Submit for board approval" on
// the table row to flip it to 'board_approved' and unblock onboarding.
function AiPolicyDraftBanner() {
  const draft = useAiPolicyDraft((s) => s.draft);
  const reasoning = useAiPolicyDraft((s) => s.reasoning);
  const profile = useAiPolicyDraft((s) => s.profile);
  const clearDraft = useAiPolicyDraft((s) => s.clearDraft);
  const setInterviewChapter = useGuideStore((s) => s.setInterviewChapter);
  const setActiveTab = useGuideStore((s) => s.setActiveTab);
  const qc = useQueryClient();
  const [applying, setApplying] = useState(false);

  if (!draft) return null;

  const apply = async () => {
    setApplying(true);
    try {
      await api.post('/api/ai-policy', {
        title: draft.title,
        version: draft.version || 'v1.0.0',
        bu: draft.bu || '',
        status: draft.status || 'draft',
        body_md: draft.body_md || '',
        jurisdictions: draft.jurisdictions || ['rbi_free_ai'],
        scope: draft.scope || {},
        risk_appetite: draft.risk_appetite || {},
        operational_safeguards: draft.operational_safeguards || {},
        consumer_protection: draft.consumer_protection || {},
        liability_framework: draft.liability_framework || {},
      });
      message.success("Policy created as draft. Click 'Submit for board approval' on the new row to satisfy R001.");
      clearDraft();
      qc.invalidateQueries({ queryKey: ['ai-policy'] });
    } catch (e) {
      const err = e as { response?: { data?: { error?: string } }; message?: string };
      message.error(`Apply failed: ${err.response?.data?.error || err.message || 'unknown error'}`);
    } finally {
      setApplying(false);
    }
  };

  const reRun = () => {
    clearDraft();
    setActiveTab('guide');
    setInterviewChapter('ai-policy');
    window.dispatchEvent(new CustomEvent('q:auto-open', { detail: { tab: 'guide' } }));
  };

  return (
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
          <span style={{ fontWeight: 600 }}>Q drafted your AI policy</span>
          {profile && (
            <Tag color="purple" style={{ margin: 0 }}>
              {profile} scope
            </Tag>
          )}
          {(draft.jurisdictions || []).map((j) => (
            <Tag key={j} color="blue" style={{ margin: 0 }}>
              {j}
            </Tag>
          ))}
        </Space>
      }
      description={
        <div>
          <div style={{ fontSize: 12, color: '#475569', marginBottom: 6 }}>
            Click <b>Apply Q's draft</b> to create the policy as a draft.
            Then on the table below, click <b>Submit for board approval</b>{' '}
            on the new row — that flips status to 'board_approved' and
            satisfies R001 NO_POLICY_EXISTS so you can onboard agents.
          </div>
          {reasoning.length > 0 && (
            <Collapse
              size="small"
              ghost
              items={[{
                key: 'why',
                label: <span style={{ fontSize: 12, color: '#6366f1' }}>Why these settings?</span>,
                children: (
                  <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, lineHeight: 1.5 }}>
                    {reasoning.map((r, i) => (
                      <li key={i} style={{ marginBottom: 4 }}>{r.why}</li>
                    ))}
                  </ul>
                ),
              }]}
            />
          )}
          {draft.body_md && (
            <Collapse
              size="small"
              ghost
              items={[{
                key: 'body',
                label: <span style={{ fontSize: 12, color: '#6366f1' }}>Preview policy body</span>,
                children: (
                  <pre style={{
                    margin: 0,
                    padding: 8,
                    fontSize: 11,
                    lineHeight: 1.5,
                    background: 'rgba(15, 23, 42, 0.04)',
                    border: '1px solid rgba(15, 23, 42, 0.08)',
                    borderRadius: 4,
                    maxHeight: 240,
                    overflowY: 'auto',
                    whiteSpace: 'pre-wrap',
                  }}>
                    {draft.body_md}
                  </pre>
                ),
              }]}
            />
          )}
          <Space style={{ marginTop: 6 }}>
            <Button type="primary" size="small" onClick={apply} loading={applying}>
              Apply Q's draft
            </Button>
            <Button size="small" type="link" onClick={reRun} style={{ padding: 0 }}>
              🪄 Re-run interview
            </Button>
            <Button
              size="small"
              type="link"
              onClick={clearDraft}
              style={{ padding: 0, color: '#94a3b8' }}
            >
              Dismiss
            </Button>
          </Space>
        </div>
      }
    />
  );
}


export default function AIPolicy() {
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [approveOpen, setApproveOpen] = useState<AIPolicy | null>(null);
  // Fix #2 (2026-04-27): Edit modal — was missing entirely. Operators
  // could not adjust jurisdictions on an existing draft, so the
  // multi-jurisdiction selector shipped in PR #3 was effectively
  // create-only. This adds a PATCH path so an Indian bank with an EU
  // branch can add eu_ai_act to a previously rbi-only draft, and the
  // board approval modal can show the jurisdictions before sign-off.
  const [editOpen, setEditOpen] = useState<AIPolicy | null>(null);
  const [createForm] = Form.useForm();
  const [approveForm] = Form.useForm();
  const [editForm] = Form.useForm();

  const { data, isLoading } = usePolicies();
  const policies = data?.policies ?? [];

  const createMut = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.post('/api/ai-policy', body).then((r) => r.data),
    onSuccess: () => {
      message.success('Policy created');
      qc.invalidateQueries({ queryKey: ['ai-policy'] });
      setCreateOpen(false);
      createForm.resetFields();
    },
    onError: (err: Error) => message.error(`Create failed: ${err.message}`),
  });

  const approveMut = useMutation({
    mutationFn: (args: { id: string; body: Record<string, unknown> }) =>
      api.post(`/api/ai-policy/${args.id}/approve`, args.body).then((r) => r.data),
    onSuccess: () => {
      message.success('Policy board-approved');
      qc.invalidateQueries({ queryKey: ['ai-policy'] });
      setApproveOpen(null);
      approveForm.resetFields();
    },
    onError: (err: Error) => message.error(`Approve failed: ${err.message}`),
  });

  const editMut = useMutation({
    mutationFn: (args: { id: string; body: Record<string, unknown> }) =>
      api.patch(`/api/ai-policy/${args.id}`, args.body).then((r) => r.data),
    onSuccess: () => {
      message.success('Policy updated (reverted to draft for re-approval)');
      qc.invalidateQueries({ queryKey: ['ai-policy'] });
      setEditOpen(null);
      editForm.resetFields();
    },
    onError: (err: Error) => message.error(`Update failed: ${err.message}`),
  });

  const exportPdf = async (id: string) => {
    // H2 fix (2026-04-27): Safari/Firefox sometimes save a 0-byte file
    // when revokeObjectURL fires before the download stream finishes
    // reading the blob. Also some browsers require the anchor to be in
    // the DOM before .click() will trigger the download. Pattern:
    // (1) appendChild before click, (2) removeChild + revoke on a
    // setTimeout so the browser has a tick to start the download.
    try {
      const resp = await api.post(`/api/ai-policy/${id}/export`, {}, {
        responseType: 'blob',
      });
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `AIPolicy_${id}.pdf`;
      a.style.display = 'none';
      document.body.appendChild(a);
      a.click();
      setTimeout(() => {
        try { document.body.removeChild(a); } catch { /* already removed */ }
        URL.revokeObjectURL(url);
      }, 1500);
      message.success('PDF downloaded');
    } catch (e) {
      message.error('Export failed');
    }
  };

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const counts = {
    total: policies.length,
    approved: policies.filter((p) => p.status === 'board_approved').length,
    draft: policies.filter((p) => p.status === 'draft').length,
    due_review: policies.filter(
      (p) => p.next_review_at && new Date(p.next_review_at) < new Date(),
    ).length,
  };

  const columns = [
    {
      title: 'Title',
      dataIndex: 'title',
      key: 'title',
      render: (v: string, row: AIPolicy) => (
        <span>
          <strong>{v}</strong>
          <br />
          <code style={{ fontSize: 11, color: '#64748b' }}>
            {row.version} · {row.bu || 'All BUs'}
          </code>
        </span>
      ),
    },
    {
      title: 'Jurisdictions',
      dataIndex: 'jurisdictions',
      key: 'jurisdictions',
      width: 180,
      render: (js: string[] | undefined) => (
        <Space size={4} wrap>
          {(js && js.length ? js : ['rbi_free_ai']).map((j) => {
            const meta = JURISDICTION_BADGE[j] || { label: j.toUpperCase(), color: 'default' };
            return <Tag key={j} color={meta.color}>{meta.label}</Tag>;
          })}
        </Space>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 150,
      render: (v: string) => <Tag color={STATUS_COLOR[v] || 'default'}>{v.replace('_', ' ').toUpperCase()}</Tag>,
    },
    {
      title: 'Approved By',
      dataIndex: 'approved_by',
      key: 'approved_by',
      render: (v: string, row: AIPolicy) =>
        v ? (
          <span>
            {v}
            <br />
            <code style={{ fontSize: 11 }}>{row.approved_role}</code>
          </span>
        ) : (
          <span style={{ color: '#94a3b8' }}>—</span>
        ),
    },
    {
      title: 'Next Review',
      dataIndex: 'next_review_at',
      key: 'next_review_at',
      render: (t: string | null) => (t ? dayjs(t).format('YYYY-MM-DD') : '—'),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 380,
      render: (_: unknown, row: AIPolicy) => (
        <Space>
          <Button
            size="small"
            icon={<EditOutlined />}
            onClick={() => {
              // Pre-populate the edit form with current values, including
              // jurisdictions so the multi-select round-trips correctly.
              editForm.setFieldsValue({
                title: row.title,
                version: row.version,
                bu: row.bu,
                body_md: row.body_md,
                jurisdictions: row.jurisdictions && row.jurisdictions.length
                  ? row.jurisdictions
                  : ['rbi_free_ai'],
              });
              setEditOpen(row);
            }}
          >
            Edit
          </Button>
          {row.status !== 'board_approved' && (
            <Button
              size="small"
              type="primary"
              icon={<CheckCircleOutlined />}
              onClick={() => setApproveOpen(row)}
            >
              Board Approve
            </Button>
          )}
          <Button size="small" icon={<DownloadOutlined />} onClick={() => exportPdf(row.id)}>
            Export PDF
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <>
      <Typography.Title level={3}>
        <FileProtectOutlined /> Board-Approved AI Policy
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Most AI regulators (RBI FREE-AI Rec 14, EU AI Act Art. 9 + 17, UK AI principles, NIST AI
        RMF) require every regulated entity to maintain a board-approved AI policy covering
        governance, accountability, risk appetite, operational safeguards, auditability, consumer
        protection, and liability framework. Pick the jurisdiction(s) that apply to your
        organisation when you create the policy — the exported PDF stamps each one and the
        regulator-references appendix lists them in full. Approval requires an approver name,
        role, and reference to board meeting minutes.
      </Typography.Paragraph>

      <AiPolicyDraftBanner />


      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Policies" value={counts.total} /></Card></Col>
        <Col span={6}>
          <Card>
            <Statistic title="Board-Approved" value={counts.approved} valueStyle={{ color: '#16a34a' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic title="Draft" value={counts.draft} valueStyle={{ color: '#64748b' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card>
            <Statistic
              title="Due Review"
              value={counts.due_review}
              valueStyle={{ color: counts.due_review > 0 ? '#dc2626' : '#16a34a' }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="AI Policies"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            New Policy
          </Button>
        }
      >
        <Table
          dataSource={policies}
          columns={columns}
          rowKey="id"
          size="small"
          pagination={{ pageSize: 20 }}
          locale={{ emptyText: 'No AI policies yet. Create one to satisfy your jurisdiction\u2019s board-approved AI policy requirement.' }}
        />
      </Card>

      {/* Create modal */}
      <Modal
        title="New AI Policy"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        confirmLoading={createMut.isPending}
        width={720}
      >
        <Form
          form={createForm}
          layout="vertical"
          onFinish={(values) => createMut.mutate(values)}
          initialValues={{
            version: 'v1.0.0',
            status: 'draft',
            jurisdictions: ['rbi_free_ai'],
          }}
        >
          <Form.Item name="title" label="Title" rules={[{ required: true }]}>
            <Input placeholder="e.g. ACME Bank Board-Approved AI Policy" />
          </Form.Item>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="version" label="Version">
                <Input placeholder="v1.0.0" />
              </Form.Item>
            </Col>
            <Col span={16}>
              <Form.Item name="bu" label="Business Unit">
                <Input placeholder="Leave empty for all BUs" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item
            name="jurisdictions"
            label="Applicable Jurisdictions"
            tooltip="Pick every regulator the policy is aligned to. The exported PDF cover page + appendix adapt to your selection. Multinationals legitimately pick more than one (e.g. Indian bank with EU branch)."
            rules={[{ required: true, message: 'Pick at least one jurisdiction' }]}
          >
            <Checkbox.Group options={JURISDICTION_OPTIONS} />
          </Form.Item>
          <Form.Item name="body_md" label="Policy Statement (markdown)">
            <Input.TextArea
              rows={6}
              placeholder="Policy narrative — covered areas per the regulator(s) you picked above (governance, accountability, risk appetite, operational safeguards, auditability, consumer protection, AI disclosures, model lifecycle, liability framework)..."
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* Edit modal */}
      <Modal
        title={`Edit Policy — ${editOpen?.title || ''}`}
        open={!!editOpen}
        onCancel={() => {
          setEditOpen(null);
          editForm.resetFields();
        }}
        onOk={() => editForm.submit()}
        confirmLoading={editMut.isPending}
        width={720}
      >
        {editOpen?.status === 'board_approved' && (
          <Typography.Paragraph type="warning">
            <strong>Note:</strong> editing a board-approved policy reverts its status to
            draft. The board will need to re-approve before this version is regulator-
            defensible. The policy fingerprint (pdf_sha256) will also be stale until
            the next signed PDF export.
          </Typography.Paragraph>
        )}
        <Form
          form={editForm}
          layout="vertical"
          onFinish={(values) => {
            if (!editOpen) return;
            editMut.mutate({ id: editOpen.id, body: values });
          }}
        >
          <Form.Item name="title" label="Title" rules={[{ required: true }]}>
            <Input placeholder="e.g. ACME Bank Board-Approved AI Policy" />
          </Form.Item>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="version" label="Version">
                <Input placeholder="v1.0.0" />
              </Form.Item>
            </Col>
            <Col span={16}>
              <Form.Item name="bu" label="Business Unit">
                <Input placeholder="Leave empty for all BUs" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item
            name="jurisdictions"
            label="Applicable Jurisdictions"
            tooltip="Pick every regulator the policy is aligned to. Multinationals legitimately pick more than one (e.g. Indian bank with EU branch)."
            rules={[{ required: true, message: 'Pick at least one jurisdiction' }]}
          >
            <Checkbox.Group options={JURISDICTION_OPTIONS} />
          </Form.Item>
          <Form.Item name="body_md" label="Policy Statement (markdown)">
            <Input.TextArea rows={6} />
          </Form.Item>
        </Form>
      </Modal>

      {/* Approve modal */}
      <Modal
        title="Board Approval"
        open={!!approveOpen}
        onCancel={() => setApproveOpen(null)}
        onOk={() => approveForm.submit()}
        confirmLoading={approveMut.isPending}
      >
        <Typography.Paragraph type="secondary">
          Record the board approval for <strong>{approveOpen?.title}</strong>. All fields are
          required and will be included in the exportable PDF artifact.
        </Typography.Paragraph>
        {approveOpen?.jurisdictions && approveOpen.jurisdictions.length > 0 && (
          <Typography.Paragraph type="secondary">
            <strong>Aligned to:</strong>{' '}
            <Space size={4} wrap>
              {approveOpen.jurisdictions.map((j) => {
                const meta = JURISDICTION_BADGE[j] || { label: j.toUpperCase(), color: 'default' };
                return <Tag key={j} color={meta.color}>{meta.label}</Tag>;
              })}
            </Space>
          </Typography.Paragraph>
        )}
        <Form
          form={approveForm}
          layout="vertical"
          onFinish={(values) => {
            if (!approveOpen) return;
            approveMut.mutate({
              id: approveOpen.id,
              body: {
                ...values,
                next_review_at: values.next_review_at
                  ? dayjs(values.next_review_at).toISOString()
                  : undefined,
              },
            });
          }}
        >
          <Form.Item name="approved_by" label="Approver Name" rules={[{ required: true }]}>
            <Input placeholder="e.g. Shri Example Chairperson" />
          </Form.Item>
          <Form.Item name="approved_role" label="Role" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'board_chair', label: 'Board Chair' },
                { value: 'audit_committee', label: 'Audit Committee' },
                { value: 'ceo_delegated', label: 'CEO (board-delegated)' },
              ]}
            />
          </Form.Item>
          <Form.Item name="board_minutes_ref" label="Board Minutes Reference">
            <Input placeholder="e.g. Board-Mins/2026-04/AGM-42" />
          </Form.Item>
          <Form.Item name="next_review_at" label="Next Review Due">
            <DatePicker style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
