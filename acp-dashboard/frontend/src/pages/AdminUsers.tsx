/**
 * AdminUsers — admin-only user-management page with two tabs:
 *
 *  1. **User roles** — alembic 045 user_role_mapping. Decides what
 *     someone can DO once they're signed in.
 *  2. **Login allowlist** — alembic 047 login_allowlist (UI-managed)
 *     plus the legacy ALLOWED_EMAILS env-var snapshot. Decides who
 *     CAN sign in at all. Empty allowlist (DB + env both empty) =
 *     open SSO.
 *
 * Both layers are orthogonal — adding to one doesn't grant the other.
 * Env-var rows are read-only here; edit on the prod VM to change.
 */
import { useEffect, useState } from 'react';
import {
  Button, Form, Input, Modal, Select, Space, Switch, Table, Tabs, Tag,
  Tooltip, Typography, Popconfirm, message, Alert, Collapse,
} from 'antd';
import {
  EditOutlined, DeleteOutlined, PlusOutlined, ReloadOutlined,
  TeamOutlined, KeyOutlined, ThunderboltFilled,
} from '@ant-design/icons';
import api from '../api/client';
import type { UserRole } from '../api/hooks/useAuth';
import { useAccessDraft } from '../store/useAccessDraft';
import { useGuideStore } from '../store/useGuideStore';

const { Title, Text } = Typography;

// ── User-role tab ───────────────────────────────────────────────────────

interface UserRow {
  email: string;
  role: UserRole;
  bu_name: string | null;
  enabled: boolean;
  created_at: string | null;
  created_by: string | null;
  updated_at: string | null;
  source: 'db' | 'env';
}

const ROLE_OPTIONS: { value: UserRole; label: string }[] = [
  { value: 'developer', label: 'developer (default — submit only)' },
  { value: 'bu_head', label: 'bu_head (review own BU\'s requests)' },
  { value: 'cio', label: 'cio (org-wide final approval)' },
  { value: 'admin', label: 'admin (full access)' },
];

const ROLE_COLORS: Record<UserRole, string> = {
  developer: 'default',
  bu_head: 'gold',
  cio: 'blue',
  admin: 'purple',
};

function RolesTab() {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<UserRow | null>(null);
  const [creating, setCreating] = useState(false);
  const [form] = Form.useForm();

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get('/api/admin/users');
      setUsers((r.data?.users || []) as UserRow[]);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'failed to load users';
      message.error(msg);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const onFinish = async (values: { email: string; role: UserRole; bu_name?: string; also_allow_login?: boolean }) => {
    const isEdit = !!editing;
    const email = values.email.trim().toLowerCase();
    // The two layers are orthogonal — admins kept missing this and getting "access
    // denied" complaints from new users (role set but allowlist empty). On create
    // we also write the login_allowlist row by default; admin can uncheck to keep
    // them as a role-only grant when the email is already covered by a domain-level
    // allowlist (e.g. @bank.com).
    const alsoAllow = !isEdit && values.also_allow_login !== false;
    try {
      await api.post('/api/admin/users', {
        email,
        role: values.role,
        bu_name: values.bu_name?.trim() || null,
      });
      let allowlistFailed = false;
      if (alsoAllow) {
        try {
          await api.post('/api/admin/login-allowlist', {
            entry: email,
            description: `Auto-added with role=${values.role}`,
          });
        } catch {
          allowlistFailed = true;
        }
      }
      if (isEdit) {
        message.success('Role updated');
      } else if (alsoAllow && !allowlistFailed) {
        message.success('User added — role granted and allowed to sign in');
      } else if (alsoAllow && allowlistFailed) {
        message.warning('Role saved, but login allowlist update failed — add via Login allowlist tab');
      } else {
        message.success('Role saved (login allowlist not updated — user cannot sign in until added there)');
      }
      setEditing(null);
      setCreating(false);
      form.resetFields();
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'save failed';
      message.error(msg);
    }
  };

  const onDelete = async (email: string) => {
    try {
      await api.delete(`/api/admin/users/${encodeURIComponent(email)}`);
      message.success('Removed');
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'delete failed';
      message.error(msg);
    }
  };

  const onToggle = async (row: UserRow) => {
    if (row.source === 'env') {
      message.warning('Env-var rows are always active. Edit env on prod VM to remove.');
      return;
    }
    try {
      const r = await api.post(`/api/admin/users/${encodeURIComponent(row.email)}/toggle`);
      const newVal = r.data?.enabled;
      message.success(newVal ? `Enabled ${row.email}` : `Disabled ${row.email}`);
      load();
    } catch (e: unknown) {
      const msg =
        (e as { response?: { data?: { error?: string } } })?.response?.data?.error
        || (e instanceof Error ? e.message : 'toggle failed');
      message.error(msg);
    }
  };

  const startEdit = (row: UserRow) => {
    if (row.source === 'env') {
      message.warning(
        'Env-var rows are read-only here. Edit ACP_ADMIN_EMAILS / ' +
          'ACP_CIO_EMAILS / ACP_BU_HEAD_EMAILS on the prod VM, then add ' +
          'a DB row to take precedence.',
      );
      return;
    }
    setEditing(row);
    form.setFieldsValue({ email: row.email, role: row.role, bu_name: row.bu_name || '' });
  };

  const startCreate = () => {
    setCreating(true);
    form.resetFields();
  };

  const cancel = () => {
    setEditing(null);
    setCreating(false);
    form.resetFields();
  };

  const columns = [
    {
      title: 'Email',
      dataIndex: 'email',
      key: 'email',
      render: (em: string, row: UserRow) => (
        <Text code style={{ opacity: row.enabled ? 1 : 0.55 }}>{em}</Text>
      ),
      sorter: (a: UserRow, b: UserRow) => a.email.localeCompare(b.email),
    },
    {
      title: 'Role',
      dataIndex: 'role',
      key: 'role',
      render: (r: UserRole, row: UserRow) => (
        <Tag color={row.enabled ? (ROLE_COLORS[r] || 'default') : 'default'}>{r}</Tag>
      ),
      filters: ROLE_OPTIONS.map(o => ({ text: o.value, value: o.value })),
      onFilter: (v: unknown, row: UserRow) => row.role === v,
    },
    {
      title: 'BU pin',
      dataIndex: 'bu_name',
      key: 'bu_name',
      render: (b: string | null) => b ? <Tag>{b}</Tag> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Active',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 90,
      render: (en: boolean, row: UserRow) => {
        const sw = (
          <Switch checked={en} disabled={row.source === 'env'} onChange={() => onToggle(row)} size="small" />
        );
        if (row.source === 'env') {
          return <Tooltip title="Env-var rows are always active. Edit env on prod VM to remove.">{sw}</Tooltip>;
        }
        return <Tooltip title={en ? 'Disable this role grant (non-destructive)' : 'Re-enable this role grant'}>{sw}</Tooltip>;
      },
      filters: [{ text: 'Active', value: true }, { text: 'Disabled', value: false }],
      onFilter: (v: unknown, row: UserRow) => row.enabled === v,
    },
    {
      title: 'Source',
      dataIndex: 'source',
      key: 'source',
      render: (s: 'db' | 'env', row: UserRow) => {
        if (s === 'db' && !row.enabled) return <Tag color="red">disabled</Tag>;
        return <Tag color={s === 'db' ? 'green' : 'orange'}>{s}</Tag>;
      },
    },
    {
      title: 'Updated',
      dataIndex: 'updated_at',
      key: 'updated_at',
      render: (u: string | null) => u
        ? <Text style={{ fontSize: 11 }}>{new Date(u).toLocaleString()}</Text>
        : <Text type="secondary">—</Text>,
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 160,
      render: (_: unknown, row: UserRow) => (
        <Space size="small">
          <Button type="text" size="small" icon={<EditOutlined />} onClick={() => startEdit(row)}
            disabled={row.source === 'env'}
            title={row.source === 'env' ? 'Env-var row — edit on prod VM' : 'Edit'}>
            Edit
          </Button>
          {row.source === 'db' && (
            <Popconfirm
              title="Remove this role mapping?"
              description="The user will fall back to env-var lists or 'developer'."
              onConfirm={() => onDelete(row.email)}
              okText="Remove" cancelText="Cancel"
            >
              <Button type="text" size="small" danger icon={<DeleteOutlined />}>Remove</Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <div>
          <Title level={4} style={{ margin: 0 }}>User role management</Title>
          <Text type="secondary" style={{ fontSize: 12 }}>
            DB rows take precedence over env vars. Pin a bu_head to a BU so they only see / approve their own BU's onboarding requests.
          </Text>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>Refresh</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={startCreate}>Add user</Button>
        </Space>
      </div>

      <Table rowKey="email" loading={loading} dataSource={users} columns={columns} size="small" pagination={{ pageSize: 25 }} />

      <Modal
        title={editing ? `Edit ${editing.email}` : 'Add user'}
        open={!!editing || creating}
        onCancel={cancel}
        onOk={() => form.submit()}
        okText={editing ? 'Save' : 'Add'}
      >
        <Form form={form} layout="vertical" onFinish={onFinish}>
          <Form.Item label="Email" name="email"
            rules={[{ required: true, message: 'Email is required' },
                    { type: 'email', message: 'Must be a valid email' }]}>
            <Input disabled={!!editing} placeholder="alice@bank.com" />
          </Form.Item>
          <Form.Item label="Role" name="role" rules={[{ required: true, message: 'Role is required' }]}>
            <Select options={ROLE_OPTIONS} />
          </Form.Item>
          <Form.Item label="BU pin (required for bu_head)" name="bu_name"
            tooltip="Restricts this bu_head to a single BU's onboarding requests. Leave empty for cio / admin / developer."
            dependencies={['role']}
            rules={[({ getFieldValue }) => ({
              validator(_, value) {
                if (getFieldValue('role') === 'bu_head' && !value) {
                  return Promise.reject(new Error('bu_name required for role=bu_head'));
                }
                return Promise.resolve();
              },
            })]}>
            <Input placeholder="treasury / lending / retail / ..." />
          </Form.Item>
          {!editing && (
            <Form.Item
              label="Also add to login allowlist"
              name="also_allow_login"
              valuePropName="checked"
              initialValue={true}
              tooltip="The two layers are orthogonal — without this the user has a role but cannot sign in. Uncheck only when the email is already covered by a domain-level allowlist row (e.g. @bank.com)."
            >
              <Switch checkedChildren="Yes" unCheckedChildren="No" />
            </Form.Item>
          )}
        </Form>
      </Modal>
    </div>
  );
}

// ── Login-allowlist tab ─────────────────────────────────────────────────

interface AllowlistRow {
  entry: string;
  description: string | null;
  enabled: boolean;
  created_at: string | null;
  created_by: string | null;
  updated_at: string | null;
  source: 'db' | 'env';
}

function LoginAllowlistTab() {
  const [entries, setEntries] = useState<AllowlistRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<AllowlistRow | null>(null);
  const [creating, setCreating] = useState(false);
  const [form] = Form.useForm();

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get('/api/admin/login-allowlist');
      setEntries((r.data?.entries || []) as AllowlistRow[]);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'failed to load allowlist';
      message.error(msg);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const onFinish = async (values: { entry: string; description?: string }) => {
    try {
      await api.post('/api/admin/login-allowlist', {
        entry: values.entry.trim().toLowerCase(),
        description: values.description?.trim() || null,
      });
      message.success(editing ? 'Entry updated' : 'Entry added');
      setEditing(null);
      setCreating(false);
      form.resetFields();
      load();
    } catch (e: unknown) {
      const msg =
        (e as { response?: { data?: { error?: string } } })?.response?.data?.error
        || (e instanceof Error ? e.message : 'save failed');
      message.error(msg);
    }
  };

  const onDelete = async (entry: string) => {
    try {
      await api.delete(`/api/admin/login-allowlist/${encodeURIComponent(entry)}`);
      message.success('Removed');
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'delete failed';
      message.error(msg);
    }
  };

  const onToggle = async (row: AllowlistRow) => {
    if (row.source === 'env') {
      message.warning('Env-var entries are always active. Edit ALLOWED_EMAILS on prod VM to remove.');
      return;
    }
    try {
      const r = await api.post(`/api/admin/login-allowlist/${encodeURIComponent(row.entry)}/toggle`);
      const newVal = r.data?.enabled;
      message.success(newVal ? `Enabled ${row.entry}` : `Disabled ${row.entry}`);
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'toggle failed';
      message.error(msg);
    }
  };

  const startEdit = (row: AllowlistRow) => {
    if (row.source === 'env') {
      message.warning('Env-var entries are read-only here. Edit ALLOWED_EMAILS on the prod VM.');
      return;
    }
    setEditing(row);
    form.setFieldsValue({ entry: row.entry, description: row.description || '' });
  };

  const startCreate = () => {
    setCreating(true);
    form.resetFields();
  };

  const cancel = () => {
    setEditing(null);
    setCreating(false);
    form.resetFields();
  };

  // Detect "open SSO" — both DB and env empty.
  const dbEntries = entries.filter(e => e.source === 'db' && e.enabled);
  const envEntries = entries.filter(e => e.source === 'env');
  const openSSO = dbEntries.length === 0 && envEntries.length === 0;

  const columns = [
    {
      title: 'Entry',
      dataIndex: 'entry',
      key: 'entry',
      render: (e: string, row: AllowlistRow) => (
        <Space>
          <Text code style={{ opacity: row.enabled ? 1 : 0.55 }}>{e}</Text>
          {e.startsWith('@') && <Tag color="purple" style={{ fontSize: 10 }}>suffix</Tag>}
        </Space>
      ),
      sorter: (a: AllowlistRow, b: AllowlistRow) => a.entry.localeCompare(b.entry),
    },
    {
      title: 'Description',
      dataIndex: 'description',
      key: 'description',
      render: (d: string | null) => d ? <Text style={{ fontSize: 12 }}>{d}</Text> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Active',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 90,
      render: (en: boolean, row: AllowlistRow) => {
        const sw = (
          <Switch checked={en} disabled={row.source === 'env'} onChange={() => onToggle(row)} size="small" />
        );
        if (row.source === 'env') {
          return <Tooltip title="Env-var entries are always active. Edit ALLOWED_EMAILS on prod VM.">{sw}</Tooltip>;
        }
        return <Tooltip title={en ? 'Disable (non-destructive)' : 'Re-enable'}>{sw}</Tooltip>;
      },
    },
    {
      title: 'Source',
      dataIndex: 'source',
      key: 'source',
      render: (s: 'db' | 'env', row: AllowlistRow) => {
        if (s === 'db' && !row.enabled) return <Tag color="red">disabled</Tag>;
        return <Tag color={s === 'db' ? 'green' : 'orange'}>{s}</Tag>;
      },
    },
    {
      title: 'Updated',
      dataIndex: 'updated_at',
      key: 'updated_at',
      render: (u: string | null) => u
        ? <Text style={{ fontSize: 11 }}>{new Date(u).toLocaleString()}</Text>
        : <Text type="secondary">—</Text>,
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 160,
      render: (_: unknown, row: AllowlistRow) => (
        <Space size="small">
          <Button type="text" size="small" icon={<EditOutlined />} onClick={() => startEdit(row)}
            disabled={row.source === 'env'}
            title={row.source === 'env' ? 'Env-var row — edit on prod VM' : 'Edit'}>
            Edit
          </Button>
          {row.source === 'db' && (
            <Popconfirm
              title="Remove this allowlist entry?"
              description="The entry will fall back to env-var match (if any) or open SSO if both are empty."
              onConfirm={() => onDelete(row.entry)}
              okText="Remove" cancelText="Cancel"
            >
              <Button type="text" size="small" danger icon={<DeleteOutlined />}>Remove</Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div>
      {openSSO && (
        <Alert
          type="warning"
          showIcon
          message="Open SSO is currently active"
          description={
            <span>
              No allowlist entries (DB or env var) are configured. Anyone with a Google or Microsoft account can
              currently sign in. Add at least one entry below to restrict — they're additive (DB ∪ env). Empty
              allowlist = open SSO, which preserves day-zero deployment.
            </span>
          }
          style={{ marginBottom: 16 }}
        />
      )}

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <div>
          <Title level={4} style={{ margin: 0 }}>Login allowlist</Title>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Who's permitted to complete OAuth login. Use exact emails (alice@bank.com)
            or domain suffixes (@bank.com — matches everyone at that domain). DB ∪ env-var ALLOWED_EMAILS.
          </Text>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>Refresh</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={startCreate}>Add entry</Button>
        </Space>
      </div>

      <Table rowKey="entry" loading={loading} dataSource={entries} columns={columns} size="small" pagination={{ pageSize: 25 }} />

      <Modal
        title={editing ? `Edit ${editing.entry}` : 'Add allowlist entry'}
        open={!!editing || creating}
        onCancel={cancel}
        onOk={() => form.submit()}
        okText={editing ? 'Save' : 'Add'}
      >
        <Form form={form} layout="vertical" onFinish={onFinish}>
          <Form.Item
            label="Entry"
            name="entry"
            tooltip="Either an exact email (alice@bank.com) or a domain suffix starting with @ (@bank.com)."
            rules={[
              { required: true, message: 'Entry is required' },
              {
                validator(_, value) {
                  const v = String(value || '').trim().toLowerCase();
                  if (!v.includes('@')) {
                    return Promise.reject(new Error('Must contain @'));
                  }
                  if (v.startsWith('@') && !v.slice(1).includes('.')) {
                    return Promise.reject(new Error('Suffix must be like @example.com'));
                  }
                  return Promise.resolve();
                },
              },
            ]}
          >
            <Input disabled={!!editing} placeholder="alice@bank.com or @bank.com" />
          </Form.Item>
          <Form.Item label="Description (optional)" name="description">
            <Input placeholder="e.g. Treasury team domain" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

// ── Top-level page (Tabs) ───────────────────────────────────────────────

// ── Phase 5b: Q smart-interview draft banner ────────────────────────────
//
// Shown only when the user landed on /admin/users from the access-setup
// smart-interview (draft is non-null). One-click "Apply Q's draft" loops
// both lists into the existing /api/admin/login-allowlist + /api/admin/users
// endpoints, then clears the draft + reloads the table data.

function AccessDraftBanner({ onApplied }: { onApplied: () => void }) {
  const draft = useAccessDraft((s) => s.draft);
  const reasoning = useAccessDraft((s) => s.reasoning);
  const profile = useAccessDraft((s) => s.profile);
  const clearDraft = useAccessDraft((s) => s.clearDraft);
  const setInterviewChapter = useGuideStore((s) => s.setInterviewChapter);
  const setActiveTab = useGuideStore((s) => s.setActiveTab);
  const [applying, setApplying] = useState(false);

  if (!draft) return null;

  const allowlistCount = draft.login_allowlist_entries?.length || 0;
  const rolesCount = draft.user_role_mappings?.length || 0;

  const apply = async () => {
    setApplying(true);
    let allowlistOk = 0;
    let allowlistErr = 0;
    let rolesOk = 0;
    let rolesErr = 0;
    // Loop allowlist entries
    for (const e of draft.login_allowlist_entries || []) {
      try {
        await api.post('/api/admin/login-allowlist', {
          entry: e.entry,
          description: e.description || null,
        });
        allowlistOk += 1;
      } catch {
        allowlistErr += 1;
      }
    }
    // Loop user role mappings — skip rows with placeholder bu_name
    // ('PICK_BU') because the backend rejects bu_head without a real
    // BU. Operator must edit these manually after applying.
    for (const r of draft.user_role_mappings || []) {
      if (r.role === 'bu_head' && r.bu_name === 'PICK_BU') {
        rolesErr += 1;
        continue;
      }
      try {
        await api.post('/api/admin/users', {
          email: r.email,
          role: r.role,
          bu_name: r.bu_name || null,
        });
        rolesOk += 1;
      } catch {
        rolesErr += 1;
      }
    }
    setApplying(false);

    if (allowlistErr === 0 && rolesErr === 0) {
      message.success(
        `Applied ${allowlistOk} allowlist entr${allowlistOk === 1 ? 'y' : 'ies'} ` +
        `+ ${rolesOk} role mapping${rolesOk === 1 ? '' : 's'}.`,
      );
      clearDraft();
      onApplied();
    } else {
      message.warning(
        `Partially applied. allowlist: ${allowlistOk} ok / ${allowlistErr} err. ` +
        `roles: ${rolesOk} ok / ${rolesErr} err. Check rows with "PICK_BU" — ` +
        `bu_head needs a real BU name.`,
      );
      onApplied();
    }
  };

  const reRun = () => {
    clearDraft();
    setActiveTab('guide');
    setInterviewChapter('access-setup');
    // Open the mascot panel via the existing event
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
          <span style={{ fontWeight: 600 }}>Q drafted your access setup</span>
          {profile && (
            <Tag color="purple" style={{ margin: 0 }}>
              {profile} mode
            </Tag>
          )}
          <Tag color="blue" style={{ margin: 0 }}>
            {allowlistCount} allowlist
          </Tag>
          <Tag color="cyan" style={{ margin: 0 }}>
            {rolesCount} roles
          </Tag>
        </Space>
      }
      description={
        <div>
          <div style={{ fontSize: 12, color: '#475569', marginBottom: 6 }}>
            Apply both layers in one click — or dismiss and configure manually.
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


export default function AdminUsers() {
  // Phase 5b: bump a key when the draft is applied so RolesTab and
  // LoginAllowlistTab reload their data. Both tabs `useEffect` on mount
  // already, so re-mounting them via key prop is the simplest refresh.
  const [refreshKey, setRefreshKey] = useState(0);
  return (
    <div>
      <Title level={3} style={{ marginTop: 0 }}>Admin · users</Title>
      <Text type="secondary" style={{ fontSize: 12 }}>
        Two orthogonal layers: <b>Login allowlist</b> decides who can sign in;{' '}
        <b>User roles</b> decides what they can do once they're in.
      </Text>

      <div style={{ marginTop: 12 }}>
        <AccessDraftBanner onApplied={() => setRefreshKey((k) => k + 1)} />
      </div>

      <Tabs
        defaultActiveKey="roles"
        style={{ marginTop: 12 }}
        items={[
          {
            key: 'roles',
            label: <span><TeamOutlined /> User roles</span>,
            children: <RolesTab key={`roles-${refreshKey}`} />,
          },
          {
            key: 'allowlist',
            label: <span><KeyOutlined /> Login allowlist</span>,
            children: <LoginAllowlistTab key={`allowlist-${refreshKey}`} />,
          },
        ]}
      />
    </div>
  );
}
