import { useState, useEffect } from 'react';
import { Layout, Menu, Badge, Typography, Tag, Avatar, Space, Button } from 'antd';
import {
  DashboardOutlined, TeamOutlined, ApartmentOutlined,
  CheckCircleOutlined, MessageOutlined, SafetyCertificateOutlined,
  AuditOutlined, DollarOutlined, LineChartOutlined, FileProtectOutlined,
  BugOutlined, HistoryOutlined, ExperimentOutlined, DatabaseOutlined,
  SettingOutlined, BellOutlined, KeyOutlined, EyeOutlined, CodeOutlined,
  FormOutlined, SolutionOutlined, UserOutlined, LogoutOutlined,
  LockOutlined, AlertOutlined, BookOutlined, FileTextOutlined, SecurityScanOutlined,
} from '@ant-design/icons';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';
import { useWSInvalidation } from '../hooks/useWSInvalidation';
import { useAuth } from '../api/hooks/useAuth';

const { Sider, Content } = Layout;
const { Text } = Typography;

const menuItems = [
  { type: 'group' as const, label: 'OVERVIEW', children: [
    { key: '/', icon: <DashboardOutlined />, label: 'Overview' },
  ]},
  { type: 'group' as const, label: 'AGENT MANAGEMENT', children: [
    { key: '/agents', icon: <TeamOutlined />, label: 'All Agents' },
    { key: '/processes', icon: <ApartmentOutlined />, label: 'Processes' },
  ]},
  { type: 'group' as const, label: 'GOVERNANCE', children: [
    { key: '/approvals', icon: <CheckCircleOutlined />, label: 'Approvals' },
    { key: '/review', icon: <MessageOutlined />, label: 'Review Queue' },
  ]},
  { type: 'group' as const, label: 'ONBOARDING', children: [
    { key: '/onboard', icon: <FormOutlined />, label: 'Onboard Agent' },
    { key: '/onboarding', icon: <SolutionOutlined />, label: 'Onboarding Approvals' },
  ]},
  { type: 'group' as const, label: 'MONITORING', children: [
    { key: '/controls', icon: <SafetyCertificateOutlined />, label: '24 Controls' },
    { key: '/audit', icon: <AuditOutlined />, label: 'Audit Log' },
    { key: '/traces', icon: <CodeOutlined />, label: 'Traces' },
    { key: '/cost', icon: <DollarOutlined />, label: 'Cost Center' },
    { key: '/drift', icon: <LineChartOutlined />, label: 'Drift Monitor' },
    { key: '/compliance', icon: <FileProtectOutlined />, label: 'Compliance' },
    { key: '/redteam', icon: <BugOutlined />, label: 'Red Team' },
  ]},
  { type: 'group' as const, label: 'SECURITY', children: [
    { key: '/dlp', icon: <LockOutlined />, label: 'DLP / PII Scanner' },
    { key: '/incidents', icon: <AlertOutlined />, label: 'Incidents' },
    { key: '/ai-registry', icon: <BookOutlined />, label: 'AI Registry' },
  ]},
  { type: 'group' as const, label: 'REGULATORY', children: [
    { key: '/reports', icon: <FileTextOutlined />, label: 'Reports' },
    { key: '/dpia', icon: <SecurityScanOutlined />, label: 'DPIA' },
  ]},
  { type: 'group' as const, label: 'ANALYTICS', children: [
    { key: '/sessions', icon: <HistoryOutlined />, label: 'Sessions' },
    { key: '/evaluations', icon: <ExperimentOutlined />, label: 'Evaluations' },
    { key: '/memory', icon: <DatabaseOutlined />, label: 'Memory' },
  ]},
  { type: 'group' as const, label: 'ADMINISTRATION', children: [
    { key: '/policies', icon: <SettingOutlined />, label: 'Global Policies' },
    { key: '/notifications', icon: <BellOutlined />, label: 'Notifications' },
    { key: '/license', icon: <KeyOutlined />, label: 'License' },
    { key: '/client-view', icon: <EyeOutlined />, label: 'Client View' },
  ]},
];

export default function DashboardLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { connected, pendingApprovals } = useWebSocketStore();
  const { data: auth, isLoading: authLoading } = useAuth();
  const wsUrl = `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}/ws`;

  useEffect(() => {
    useWebSocketStore.getState().connect(wsUrl);
    return () => useWebSocketStore.getState().disconnect();
  }, [wsUrl]);

  useWSInvalidation();

  // Auth gate: redirect to login if auth is enabled but user is not authenticated
  useEffect(() => {
    if (!authLoading && auth && auth.auth_enabled && !auth.authenticated) {
      navigate('/login');
    }
  }, [auth, authLoading, navigate]);

  const user = auth?.user;

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        width={240}
        style={{ background: '#fff', borderRight: '1px solid #f0f0f0' }}
      >
        <div style={{ padding: '16px 20px', borderBottom: '1px solid #f0f0f0' }}>
          <Text strong style={{ fontSize: collapsed ? 14 : 20, color: '#6366f1' }}>
            {collapsed ? 'ACP' : 'ACP Governance'}
          </Text>
        </div>
        <Menu
          mode="inline"
          selectedKeys={[location.pathname]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
          style={{ border: 'none' }}
        />
        <div style={{ position: 'absolute', bottom: 48, left: 0, right: 0, padding: '8px 16px', textAlign: 'center' }}>
          <Tag color={connected ? 'success' : 'error'}>
            {connected ? 'Live' : 'Offline'}
          </Tag>
          {pendingApprovals > 0 && (
            <Badge count={pendingApprovals} style={{ marginLeft: 8 }} />
          )}
        </div>
      </Sider>
      <Layout>
        {user && (
          <div style={{ padding: '8px 24px', background: '#fff', borderBottom: '1px solid #f0f0f0', display: 'flex', justifyContent: 'flex-end', alignItems: 'center' }}>
            <Space size="small">
              <Avatar src={user.picture} icon={<UserOutlined />} size="small" />
              <Text style={{ fontSize: 13 }}>{user.name || user.email}</Text>
              <Button type="text" icon={<LogoutOutlined />} size="small"
                onClick={() => { window.location.href = '/logout'; }}
                style={{ color: '#9096ab', marginLeft: 4 }} />
            </Space>
          </div>
        )}
        <Content style={{ padding: 24, background: '#f5f6fa', overflow: 'auto' }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
