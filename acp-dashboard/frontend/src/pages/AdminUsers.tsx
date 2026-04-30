/**
 * AdminUsers — admin-only user role management.
 *
 * Lists every email → role mapping (DB rows + env-var fallback flagged
 * separately) and lets the admin upsert / delete DB-managed rows. Env-
 * var rows are read-only here — to remove them, edit the env on the prod
 * VM (ACP_ADMIN_EMAILS / ACP_CIO_EMAILS / ACP_BU_HEAD_EMAILS).
 *
 * Backed by GET / POST / DELETE /api/admin/users (alembic 045 +
 * require_role('admin', human_only=True) on every endpoint).
 */
import { useEffect, useState } from 'react';
import {
  Button, Form, Input, Modal, Select, Space, Switch, Table, Tag, Tooltip,
  Typography, Popconfirm, message,
} from 'antd';
import {
  EditOutlined, DeleteOutlined, PlusOutlined, ReloadOutlined,
} from '@ant-design/icons';
import api from '../api/client';
import type { UserRole } from '../api/hooks/useAuth';

const { Title, Text } = Typography;

interface UserRow {
  email: string;
  role: UserRole;
  bu_name: string | null;
  /** alembic 046 — non-destructive disable. Env-var rows synthesize true. */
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

export default function AdminUsers() {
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

  const onFinish = async (values: { email: string; role: UserRole; bu_name?: string }) => {
    try {
      await api.post('/api/admin/users', {
        email: values.email.trim().toLowerCase(),
        role: values.role,
        bu_name: values.bu_name?.trim() || null,
      });
      message.success(editing ? 'Role updated' : 'User added');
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

  /** Flip the enabled flag on a DB row. Env-var rows can't be toggled. */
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
      // Self-disable guard returns 403 with a friendly message — surface it.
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
        <Tag color={row.enabled ? (ROLE_COLORS[r] || 'default') : 'default'}>
          {r}
        </Tag>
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
          <Switch
            checked={en}
            disabled={row.source === 'env'}
            onChange={() => onToggle(row)}
            size="small"
          />
        );
        if (row.source === 'env') {
          return (
            <Tooltip title="Env-var rows are always active. Edit env on prod VM to remove.">
              {sw}
            </Tooltip>
          );
        }
        return (
          <Tooltip title={en ? 'Disable this role grant (non-destructive)' : 'Re-enable this role grant'}>
            {sw}
          </Tooltip>
        );
      },
      filters: [
        { text: 'Active', value: true },
        { text: 'Disabled', value: false },
      ],
      onFilter: (v: unknown, row: UserRow) => row.enabled === v,
    },
    {
      title: 'Source',
      dataIndex: 'source',
      key: 'source',
      render: (s: 'db' | 'env', row: UserRow) => {
        if (s === 'db' && !row.enabled) {
          return <Tag color="red">disabled</Tag>;
        }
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
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            onClick={() => startEdit(row)}
            disabled={row.source === 'env'}
            title={row.source === 'env' ? 'Env-var row — edit on prod VM' : 'Edit'}
          >
            Edit
          </Button>
          {row.source === 'db' && (
            <Popconfirm
              title="Remove this role mapping?"
              description={`The user will fall back to env-var lists or 'developer'.`}
              onConfirm={() => onDelete(row.email)}
              okText="Remove"
              cancelText="Cancel"
            >
              <Button type="text" size="small" danger icon={<DeleteOutlined />}>
                Remove
              </Button>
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
          <Title level={3} style={{ margin: 0 }}>User role management</Title>
          <Text type="secondary" style={{ fontSize: 12 }}>
            DB rows take precedence over env vars. Pin a bu_head to a BU
            so they only see / approve their own BU's onboarding requests.
          </Text>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>
            Refresh
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={startCreate}>
            Add user
          </Button>
        </Space>
      </div>

      <Table
        rowKey="email"
        loading={loading}
        dataSource={users}
        columns={columns}
        size="small"
        pagination={{ pageSize: 25 }}
      />

      <Modal
        title={editing ? `Edit ${editing.email}` : 'Add user'}
        open={!!editing || creating}
        onCancel={cancel}
        onOk={() => form.submit()}
        okText={editing ? 'Save' : 'Add'}
      >
        <Form form={form} layout="vertical" onFinish={onFinish}>
          <Form.Item
            label="Email"
            name="email"
            rules={[
              { required: true, message: 'Email is required' },
              { type: 'email', message: 'Must be a valid email' },
            ]}
          >
            <Input disabled={!!editing} placeholder="alice@bank.com" />
          </Form.Item>
          <Form.Item
            label="Role"
            name="role"
            rules={[{ required: true, message: 'Role is required' }]}
          >
            <Select options={ROLE_OPTIONS} />
          </Form.Item>
          <Form.Item
            label="BU pin (required for bu_head)"
            name="bu_name"
            tooltip="Restricts this bu_head to a single BU's onboarding requests. Leave empty for cio / admin / developer."
            dependencies={['role']}
            rules={[
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (getFieldValue('role') === 'bu_head' && !value) {
                    return Promise.reject(new Error('bu_name required for role=bu_head'));
                  }
                  return Promise.resolve();
                },
              }),
            ]}
          >
            <Input placeholder="treasury / lending / retail / ..." />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
