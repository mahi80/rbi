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
  ReadOutlined, ThunderboltOutlined,
  RadarChartOutlined, NodeIndexOutlined, FireOutlined, MedicineBoxOutlined,
  SignalFilled, FundOutlined,
} from '@ant-design/icons';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';
import { useWSInvalidation } from '../hooks/useWSInvalidation';
import { useAuth } from '../api/hooks/useAuth';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';
import FloatingMascot from '../components/FloatingMascot';
import GuideCompanion from '../components/guide/GuideCompanion';

const { Sider, Content } = Layout;
const { Text } = Typography;

// AEGIS sidebar logo — shield + wordmark. Lifted from Login.tsx so the
// sidebar brand matches the sign-in page. Coloured indigo (#6366f1) to
// match the rest of the dashboard palette.
const AegisSidebarLogo = () => (
  <svg viewBox="0 0 380 105" style={{ width: 172, height: 'auto', color: '#6366f1' }}>
    <g transform="translate(5, 3)">
      <line x1="10" y1="5" x2="95" y2="5" stroke="currentColor" strokeWidth="4" strokeLinecap="square"/>
      <path d="M18 5 L18 55 C18 70, 30 82, 52 95 C74 82, 86 70, 86 55 L86 5"
            fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round"/>
      <polygon points="52,22 70,33 70,55 52,66 34,55 34,33"
               fill="none" stroke="currentColor" strokeWidth="1.2" opacity="0.45"/>
      <circle cx="52" cy="44" r="4.5" fill="currentColor"/>
      {[[52,22],[70,33],[70,55],[52,66],[34,55],[34,33]].map(([cx,cy],i) => (
        <g key={i}>
          <circle cx={cx} cy={cy} r="3" fill="currentColor"/>
          <line x1="52" y1="44" x2={cx} y2={cy} stroke="currentColor" strokeWidth="1.3"/>
        </g>
      ))}
    </g>
    <text x="120" y="55" fontFamily="system-ui" fontSize="46" fontWeight="900" letterSpacing="16" fill="currentColor">AEGIS</text>
    <line x1="120" y1="66" x2="365" y2="66" stroke="currentColor" strokeWidth="2"/>
    <text x="122" y="84" fontFamily="system-ui" fontSize="11" letterSpacing="5" fill="currentColor" opacity="0.45">AI GOVERNANCE · RUNTIME ENFORCEMENT</text>
  </svg>
);

// Just the shield — for the collapsed-sidebar state where we have 48px.
const AegisShieldIcon = () => (
  <svg viewBox="0 0 100 100" style={{ width: 30, height: 30, color: '#6366f1' }}>
    <line x1="10" y1="8" x2="94" y2="8" stroke="currentColor" strokeWidth="4" strokeLinecap="square"/>
    <path d="M18 8 L18 58 C18 72, 30 84, 52 96 C74 84, 86 72, 86 58 L86 8"
          fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round"/>
    <polygon points="52,25 70,36 70,58 52,69 34,58 34,36"
             fill="none" stroke="currentColor" strokeWidth="1.2" opacity="0.55"/>
    <circle cx="52" cy="47" r="4.5" fill="currentColor"/>
  </svg>
);

// v28: groups converted to collapsible submenus (click to expand). An
// accordion behaviour is driven by openKeys state below — only the group
// containing the current route is open on load; clicking a header toggles.
const menuItems = [
  { key: 'grp-overview', icon: <DashboardOutlined />, label: 'OVERVIEW', children: [
    { key: '/', icon: <DashboardOutlined />, label: 'Overview' },
    { key: '/guide', icon: <ReadOutlined />, label: 'Help / Guide \u2197' },
  ]},
  { key: 'grp-admin', icon: <SettingOutlined />, label: 'ADMINISTRATION', children: [
    { key: '/organization', icon: <BankOutlined />, label: 'Organization' },
    { key: '/policies', icon: <SettingOutlined />, label: 'Global Policies' },
    { key: '/notifications', icon: <BellOutlined />, label: 'Notifications' },
    { key: '/license', icon: <KeyOutlined />, label: 'License' },
    { key: '/client-view', icon: <EyeOutlined />, label: 'Client View' },
  ]},
  { key: 'grp-onboarding', icon: <FormOutlined />, label: 'ONBOARDING', children: [
    { key: '/onboard', icon: <FormOutlined />, label: 'Onboard Agent' },
    { key: '/onboarding', icon: <SolutionOutlined />, label: 'Onboarding Approvals' },
  ]},
  { key: 'grp-agent-mgmt', icon: <TeamOutlined />, label: 'AGENT MANAGEMENT', children: [
    { key: '/agents', icon: <TeamOutlined />, label: 'All Agents' },
    // Processes page hidden from sidebar — process rows are now auto-created
    // on agent register (see app.py:3049 auto-create block), so operators never
    // need to pre-populate the taxonomy. The route at /processes still works
    // for any legacy bookmarks / deep links.
  ]},
  { key: 'grp-governance', icon: <ApartmentOutlined />, label: 'GOVERNANCE', children: [
    { key: '/approvals', icon: <CheckCircleOutlined />, label: 'Approvals' },
    { key: '/review', icon: <MessageOutlined />, label: 'Review Queue' },
    { key: '/governance-map', icon: <ApartmentOutlined />, label: 'Governance Map' },
    { key: '/simulation', icon: <ExperimentOutlined />, label: 'Simulation' },
    { key: '/integration-tests', icon: <ExperimentOutlined />, label: 'Integration Tests' },
    { key: '/framework-conformance', icon: <SafetyCertificateOutlined />, label: 'Framework Conformance' },
  ]},
  { key: 'grp-monitoring', icon: <LineChartOutlined />, label: 'MONITORING', children: [
    { key: '/controls', icon: <SafetyCertificateOutlined />, label: '32 Controls' },
    { key: '/audit', icon: <AuditOutlined />, label: 'Audit Log' },
    { key: '/traces', icon: <CodeOutlined />, label: 'Traces' },
    { key: '/cost', icon: <DollarOutlined />, label: 'Cost Center' },
    { key: '/drift', icon: <LineChartOutlined />, label: 'Drift Monitor' },
    { key: '/compliance', icon: <FileProtectOutlined />, label: 'Compliance' },
    { key: '/redteam', icon: <BugOutlined />, label: 'Red Team' },
    { key: '/activity-log', icon: <AuditOutlined />, label: 'Activity Log' },
  ]},
  { key: 'grp-security', icon: <LockOutlined />, label: 'SECURITY', children: [
    { key: '/dlp', icon: <LockOutlined />, label: 'DLP / PII Scanner' },
    { key: '/incidents', icon: <AlertOutlined />, label: 'Incidents' },
    { key: '/ai-registry', icon: <BookOutlined />, label: 'AI Registry' },
    { key: '/vulnops', icon: <LockOutlined />, label: 'VulnOps' },
    { key: '/mcp-trust', icon: <SafetyCertificateOutlined />, label: 'MCP Server Trust' },
  ]},
  { key: 'grp-cyber-risk', icon: <RadarChartOutlined />, label: 'CYBER RISK', children: [
    { key: '/cyber-risk', icon: <SignalFilled />, label: 'Risk Dashboard' },
    { key: '/cyber-risk/attack-surface', icon: <NodeIndexOutlined />, label: 'Attack Surface' },
    { key: '/cyber-risk/threat-detections', icon: <FireOutlined />, label: 'Threat Detections' },
    { key: '/cyber-risk/playbooks', icon: <MedicineBoxOutlined />, label: 'IR Playbooks' },
    { key: '/cyber-risk/threat-intel', icon: <BookOutlined />, label: 'AI Threat Intel' },
    { key: '/cyber-risk/quantification', icon: <FundOutlined />, label: 'Risk Quantification' },
  ]},
  { key: 'grp-regulatory', icon: <FileTextOutlined />, label: 'REGULATORY', children: [
    { key: '/reports', icon: <FileTextOutlined />, label: 'Reports' },
    { key: '/dpia', icon: <SecurityScanOutlined />, label: 'DPIA' },
    { key: '/ai-policy', icon: <FileProtectOutlined />, label: 'AI Policy (Board)' },
    { key: '/grievances', icon: <MessageOutlined />, label: 'Grievances' },
    { key: '/bcp-drills', icon: <ThunderboltOutlined />, label: 'BCP Drills' },
    { key: '/eu-ai-act', icon: <SafetyCertificateOutlined />, label: 'EU AI Act' },
  ]},
  { key: 'grp-analytics', icon: <HistoryOutlined />, label: 'ANALYTICS', children: [
    { key: '/sessions', icon: <HistoryOutlined />, label: 'Sessions' },
    { key: '/evaluations', icon: <ExperimentOutlined />, label: 'Evaluations' },
    { key: '/memory', icon: <DatabaseOutlined />, label: 'Memory' },
  ]},
];

// Path → submenu-key lookup so we can auto-open the group containing the
// current route on mount and when navigation happens via <Link> / programmatic.
const GROUP_BY_PATH: Record<string, string> = {
  '/': 'grp-overview', '/guide': 'grp-overview',
  '/organization': 'grp-admin', '/policies': 'grp-admin',
  '/notifications': 'grp-admin', '/license': 'grp-admin', '/client-view': 'grp-admin',
  '/onboard': 'grp-onboarding', '/onboarding': 'grp-onboarding',
  '/agents': 'grp-agent-mgmt',
  '/approvals': 'grp-governance', '/review': 'grp-governance',
  '/governance-map': 'grp-governance', '/simulation': 'grp-governance',
  '/integration-tests': 'grp-governance',
  '/framework-conformance': 'grp-governance',
  '/controls': 'grp-monitoring', '/audit': 'grp-monitoring',
  '/traces': 'grp-monitoring', '/cost': 'grp-monitoring',
  '/drift': 'grp-monitoring', '/compliance': 'grp-monitoring',
  '/redteam': 'grp-monitoring', '/activity-log': 'grp-monitoring',
  '/dlp': 'grp-security', '/incidents': 'grp-security',
  '/ai-registry': 'grp-security', '/vulnops': 'grp-security',
  '/mcp-trust': 'grp-security',
  '/cyber-risk': 'grp-cyber-risk',
  '/cyber-risk/attack-surface': 'grp-cyber-risk',
  '/cyber-risk/threat-detections': 'grp-cyber-risk',
  '/cyber-risk/playbooks': 'grp-cyber-risk',
  '/cyber-risk/threat-intel': 'grp-cyber-risk',
  '/cyber-risk/quantification': 'grp-cyber-risk',
  '/reports': 'grp-regulatory', '/dpia': 'grp-regulatory',
  '/ai-policy': 'grp-regulatory', '/grievances': 'grp-regulatory',
  '/bcp-drills': 'grp-regulatory', '/eu-ai-act': 'grp-regulatory',
  '/sessions': 'grp-analytics', '/evaluations': 'grp-analytics',
  '/memory': 'grp-analytics',
};

export default function DashboardLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  // Accordion-style sidebar: only the group containing the current route is
  // open on load. Click a header to toggle; navigating to a page in a
  // different group auto-switches which group is expanded.
  const [openKeys, setOpenKeys] = useState<string[]>(() => {
    const grp = GROUP_BY_PATH[location.pathname];
    return grp ? [grp] : ['grp-overview'];
  });
  useEffect(() => {
    const grp = GROUP_BY_PATH[location.pathname];
    if (grp && !openKeys.includes(grp)) setOpenKeys([grp]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);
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
              {orgLogo ? (
                <img src={orgLogo} alt="" style={{ width: 28, height: 28, borderRadius: 6, objectFit: 'contain' }} />
              ) : (
                <AegisShieldIcon />
              )}
            </Button>
          ) : (
            <>
              {orgLogo || orgName ? (
                /* Enterprise override: keep the custom-logo / custom-name path */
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
              ) : (
                /* Default: the AEGIS SVG wordmark from the login page */
                <AegisSidebarLogo />
              )}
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
            openKeys={openKeys}
            onOpenChange={(keys) => setOpenKeys(keys as string[])}
            items={menuItems}
            onClick={({ key }) => {
              if (key === '/guide') {
                window.open('/guide', '_blank', 'noopener,noreferrer');
              } else if (!key.startsWith('grp-')) {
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

      {/* Floating guide companion — renders only when useGuideStore.pinned;
          survives route changes so the user can read about a chapter while
          exploring its destination page. */}
      <GuideCompanion />
    </Layout>
  );
}
