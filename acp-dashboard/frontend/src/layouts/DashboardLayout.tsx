import { useState, useEffect } from 'react';
import { Layout, Menu, Badge, Typography, Tag, Avatar, Space, Button } from 'antd';
import {
  DashboardOutlined, TeamOutlined, ApartmentOutlined, BankOutlined,
  CheckCircleOutlined, MessageOutlined, SafetyCertificateOutlined,
  AuditOutlined, DollarOutlined, LineChartOutlined, FileProtectOutlined,
  BugOutlined, HistoryOutlined, ExperimentOutlined, DatabaseOutlined,
  SettingOutlined, BellOutlined, KeyOutlined, EyeOutlined, CodeOutlined,
  FormOutlined, SolutionOutlined, UserOutlined, LogoutOutlined,
  LockOutlined, AlertOutlined, BookOutlined, FileTextOutlined, SecurityScanOutlined,
  ReadOutlined,
} from '@ant-design/icons';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';
import { useWSInvalidation } from '../hooks/useWSInvalidation';
import { useAuth } from '../api/hooks/useAuth';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';
import FloatingMascot from '../components/FloatingMascot';

const { Sider, Content } = Layout;
const { Text } = Typography;

const menuItems = [
  { type: 'group' as const, label: 'OVERVIEW', children: [
    { key: '/', icon: <DashboardOutlined />, label: 'Overview' },
    { key: '/guide', icon: <ReadOutlined />, label: 'Help / Guide \u2197' },
  ]},
  { type: 'group' as const, label: 'ADMINISTRATION', children: [
    { key: '/organization', icon: <BankOutlined />, label: 'Organization' },
    { key: '/policies', icon: <SettingOutlined />, label: 'Global Policies' },
    { key: '/notifications', icon: <BellOutlined />, label: 'Notifications' },
    { key: '/license', icon: <KeyOutlined />, label: 'License' },
    { key: '/client-view', icon: <EyeOutlined />, label: 'Client View' },
  ]},
  { type: 'group' as const, label: 'ONBOARDING', children: [
    { key: '/onboard', icon: <FormOutlined />, label: 'Onboard Agent' },
    { key: '/onboarding', icon: <SolutionOutlined />, label: 'Onboarding Approvals' },
  ]},
  { type: 'group' as const, label: 'AGENT MANAGEMENT', children: [
    { key: '/agents', icon: <TeamOutlined />, label: 'All Agents' },
    // Processes page hidden from sidebar — process rows are now auto-created
    // on agent register (see app.py:3049 auto-create block), so operators never
    // need to pre-populate the taxonomy. The route at /processes still works
    // for any legacy bookmarks / deep links.
  ]},
  { type: 'group' as const, label: 'GOVERNANCE', children: [
    { key: '/approvals', icon: <CheckCircleOutlined />, label: 'Approvals' },
    { key: '/review', icon: <MessageOutlined />, label: 'Review Queue' },
    { key: '/governance-map', icon: <ApartmentOutlined />, label: 'Governance Map' },
    { key: '/simulation', icon: <ExperimentOutlined />, label: 'Simulation' },
    { key: '/framework-conformance', icon: <SafetyCertificateOutlined />, label: 'Framework Conformance' },
  ]},
  { type: 'group' as const, label: 'MONITORING', children: [
    { key: '/controls', icon: <SafetyCertificateOutlined />, label: '32 Controls' },
    { key: '/audit', icon: <AuditOutlined />, label: 'Audit Log' },
    { key: '/traces', icon: <CodeOutlined />, label: 'Traces' },
    { key: '/cost', icon: <DollarOutlined />, label: 'Cost Center' },
    { key: '/drift', icon: <LineChartOutlined />, label: 'Drift Monitor' },
    { key: '/compliance', icon: <FileProtectOutlined />, label: 'Compliance' },
    { key: '/redteam', icon: <BugOutlined />, label: 'Red Team' },
    { key: '/activity-log', icon: <AuditOutlined />, label: 'Activity Log' },
  ]},
  { type: 'group' as const, label: 'SECURITY', children: [
    { key: '/dlp', icon: <LockOutlined />, label: 'DLP / PII Scanner' },
    { key: '/incidents', icon: <AlertOutlined />, label: 'Incidents' },
    { key: '/ai-registry', icon: <BookOutlined />, label: 'AI Registry' },
    { key: '/vulnops', icon: <LockOutlined />, label: 'VulnOps' },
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

  useEffect(() => {
    if (!authLoading && auth && auth.auth_enabled && !auth.authenticated) {
      navigate('/login');
    }
  }, [auth, authLoading, navigate]);

  const user = auth?.user;
  const { data: entConfig } = useQuery<any>({
    queryKey: ['enterprise-config'],
    queryFn: () => api.get('/api/enterprise/config').then(r => r.data).catch(() => null),
    retry: false, staleTime: 60000,
  });
  const orgLogo = entConfig?.logo_url;
  const orgName = entConfig?.organization_name;

  return (
    <Layout style={{ height: '100vh', overflow: 'hidden' }}>
      {/* ── Sidebar: fixed height, independent scroll ── */}
      <Sider
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        trigger={null}
        width={240}
        collapsedWidth={64}
        style={{
          background: '#fff',
          borderRight: '1px solid #e8e8ec',
          height: '100vh',
          position: 'fixed',
          left: 0,
          top: 0,
          bottom: 0,
          zIndex: 10,
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {/* Brand header + collapse toggle — fixed at top */}
        <div style={{
          padding: collapsed ? '12px 8px' : '14px 20px',
          borderBottom: '1px solid #e8e8ec',
          background: '#fff',
          flexShrink: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: collapsed ? 'center' : 'space-between',
          minHeight: 52,
        }}>
          {collapsed ? (
            <Button type="text" size="small" onClick={() => setCollapsed(false)}
              style={{ padding: 0 }}>
              {orgLogo ? <img src={orgLogo} alt="" style={{ width: 28, height: 28, borderRadius: 6, objectFit: 'contain' }} /> :
                <span style={{ color: '#6366f1', fontSize: 18, fontWeight: 800 }}>A</span>}
            </Button>
          ) : (
            <>
              <Space size={10} align="center">
                {orgLogo && <img src={orgLogo} alt="" style={{ width: 32, height: 32, borderRadius: 8, objectFit: 'contain' }} />}
                <div>
                  <Text strong style={{ fontSize: 16, color: '#6366f1', letterSpacing: 1 }}>
                    {orgName || 'AEGIS'}
                  </Text>
                  <br />
                  <Text style={{ fontSize: 10, color: '#9096ab', letterSpacing: 0.5 }}>AI Governance Platform</Text>
                </div>
              </Space>
              <Button type="text" size="small" onClick={() => setCollapsed(true)}
                style={{ color: '#9096ab', marginRight: -8 }}>&lsaquo;</Button>
            </>
          )}
        </div>

        {/* Menu — scrollable independently */}
        <div className="sidebar-menu-scroll">
          <Menu
            mode="inline"
            selectedKeys={[location.pathname]}
            items={menuItems}
            onClick={({ key }) => {
              if (key === '/guide') {
                window.open('/guide', '_blank', 'noopener,noreferrer');
              } else {
                navigate(key);
              }
            }}
            style={{ border: 'none', paddingBottom: 16 }}
          />
        </div>

        {/* Status bar — fixed at bottom */}
        <div style={{
          padding: '10px 16px',
          borderTop: '1px solid #e8e8ec',
          background: '#fafafa',
          flexShrink: 0,
          textAlign: 'center',
        }}>
          <Tag color={connected ? 'success' : 'error'} style={{ fontSize: 11 }}>
            {connected ? 'Live' : 'Offline'}
          </Tag>
          {pendingApprovals > 0 && (
            <Badge count={pendingApprovals} size="small" style={{ marginLeft: 6 }} />
          )}
        </div>
      </Sider>

      {/* ── Main content area ── */}
      <Layout style={{ marginLeft: collapsed ? 64 : 240, transition: 'margin-left 0.2s' }}>
        {/* Top bar — user info + logout */}
        <div style={{
          padding: '0 24px',
          height: 48,
          background: '#fff',
          borderBottom: '1px solid #e8e8ec',
          display: 'flex',
          justifyContent: 'flex-end',
          alignItems: 'center',
          flexShrink: 0,
        }}>
          {user && (
            <Space size="small">
              <Tag color="blue" style={{ fontSize: 11 }}>
                {pendingApprovals > 0 ? `${pendingApprovals} pending` : 'No pending'}
              </Tag>
              <Avatar src={user.picture} icon={<UserOutlined />} size="small" />
              <Text style={{ fontSize: 13, fontWeight: 500 }}>{user.name || user.email}</Text>
              <Button type="text" icon={<LogoutOutlined />} size="small"
                onClick={() => { window.location.href = '/logout'; }}
                title="Sign out"
                style={{ color: '#9096ab' }} />
            </Space>
          )}
        </div>

        {/* Page content — scrolls independently */}
        <Content style={{
          padding: 24,
          background: '#f5f6fa',
          overflowY: 'auto',
          height: 'calc(100vh - 48px)',
        }}>
          <Outlet />
        </Content>
      </Layout>

      {/* Floating mascot — reacts to WebSocket events, navigates on click */}
      <FloatingMascot />
    </Layout>
  );
}
