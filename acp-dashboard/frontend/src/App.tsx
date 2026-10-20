import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ConfigProvider } from 'antd';
import DashboardLayout from './layouts/DashboardLayout';
import Overview from './pages/Overview';
import AgentManagement from './pages/AgentManagement';
import AuditLog from './pages/AuditLog';
import Controls from './pages/Controls';
import Login from './pages/Login';
import LicenseGate from './components/LicenseGate';
import { lazy, Suspense } from 'react';
import { Spin } from 'antd';

// Lazy load non-critical pages
const Approvals = lazy(() => import('./pages/Approvals'));
const GlobalPolicies = lazy(() => import('./pages/GlobalPolicies'));
const Sessions = lazy(() => import('./pages/Sessions'));
const AddAgent = lazy(() => import('./pages/AddAgent'));
const Processes = lazy(() => import('./pages/Processes'));
const ReviewQueue = lazy(() => import('./pages/ReviewQueue'));
const CostCenter = lazy(() => import('./pages/CostCenter'));
const DriftMonitor = lazy(() => import('./pages/DriftMonitor'));
const Compliance = lazy(() => import('./pages/Compliance'));
const RedTeam = lazy(() => import('./pages/RedTeam'));
const Evaluations = lazy(() => import('./pages/Evaluations'));
const Memory = lazy(() => import('./pages/Memory'));
const Notifications = lazy(() => import('./pages/Notifications'));
const License = lazy(() => import('./pages/License'));
const ClientView = lazy(() => import('./pages/ClientView'));
const Traces = lazy(() => import('./pages/Traces'));
const OnboardAgent = lazy(() => import('./pages/OnboardAgent'));
const OnboardingApprovals = lazy(() => import('./pages/OnboardingApprovals'));
const DLPDashboard = lazy(() => import('./pages/DLPDashboard'));
const IncidentDashboard = lazy(() => import('./pages/IncidentDashboard'));
const AIRegistry = lazy(() => import('./pages/AIRegistry'));
const RegulatoryReports = lazy(() => import('./pages/RegulatoryReports'));
const DPIAWizard = lazy(() => import('./pages/DPIA'));
const ActivityLogPage = lazy(() => import('./pages/ActivityLog'));
const VulnOps = lazy(() => import('./pages/VulnOps'));
const RegisterOrganization = lazy(() => import('./pages/RegisterOrganization'));
const AgentRuntimeMonitor = lazy(() => import('./pages/AgentRuntimeMonitor'));
const GovernanceMap = lazy(() => import('./pages/GovernanceMap'));
const Simulation3D = lazy(() => import('./pages/Simulation3D'));
const FrameworkConformance = lazy(() => import('./pages/FrameworkConformance'));
const SandboxRuns = lazy(() => import('./pages/SandboxRuns'));
const MCPTrust = lazy(() => import('./pages/MCPTrust'));
const AIPolicy = lazy(() => import('./pages/AIPolicy'));
const Grievances = lazy(() => import('./pages/Grievances'));
const BCPDrills = lazy(() => import('./pages/BCPDrills'));
const EuAiAct = lazy(() => import('./pages/EuAiAct'));
const Guide3D = lazy(() => import('./pages/Guide3D'));
// Role-scoped onboarding views (PR B v60.15) — each is a thin wrapper
// around OnboardingApprovals with a pre-locked filter so the right role
// lands on a single-purpose page.
const MySubmissions = lazy(() => import('./pages/MySubmissions'));
const BUQueue = lazy(() => import('./pages/BUQueue'));
const CIOQueue = lazy(() => import('./pages/CIOQueue'));
const AdminUsers = lazy(() => import('./pages/AdminUsers'));
import RequireRole from './components/RequireRole';

// Phase 1 of the Cyber Risk dashboard section. The other five tabs
// (AttackSurface / ThreatDetections / IRPlaybooks / AIThreatIntel /
// RiskQuantification) are scheduled for Phases 2-6 — registered now as
// placeholders so the sidebar surface ships intact.
const RiskDashboard = lazy(() => import('./pages/cyber-risk/RiskDashboard'));
const AttackSurface = lazy(() => import('./pages/cyber-risk/AttackSurface'));
const ThreatDetections = lazy(() => import('./pages/cyber-risk/ThreatDetections'));
const IRPlaybooks = lazy(() => import('./pages/cyber-risk/IRPlaybooks'));
const AIThreatIntel = lazy(() => import('./pages/cyber-risk/AIThreatIntel'));
const RiskQuantification = lazy(() => import('./pages/cyber-risk/RiskQuantification'));
const CyberRiskByVendor = lazy(() => import('./pages/cyber-risk/ByVendor'));
const CyberRiskComingSoon = lazy(() => import('./pages/cyber-risk/ComingSoon'));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

const Loading = () => (
  <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
    <Spin size="large" />
  </div>
);

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider
        theme={{
          token: {
            colorPrimary: '#6366f1',
            colorSuccess: '#16a34a',
            colorError: '#dc2626',
            colorWarning: '#ea580c',
            borderRadius: 10,
            fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif",
          },
        }}
      >
        {/* v60.0 — license enforcement gate. Mounted outside the router
            so it covers every route (including /login). Renders nothing
            when the gate is in `allow` or `warn`; renders a full-screen
            blocking modal otherwise. Polls /api/license/gate-state every 10s. */}
        <LicenseGate />
        <BrowserRouter>
          <Routes>
            {/* Login — outside DashboardLayout (no sidebar) */}
            <Route path="login" element={<Login />} />

            {/* Dashboard — all pages with sidebar */}
            <Route element={<DashboardLayout />}>
              <Route index element={<Overview />} />
              <Route path="agents" element={<AgentManagement />} />
              <Route path="agents/add" element={<Suspense fallback={<Loading />}><AddAgent /></Suspense>} />
              <Route path="agents/:agentId/monitor/:subAgentName?" element={<Suspense fallback={<Loading />}><AgentRuntimeMonitor /></Suspense>} />
              <Route path="processes" element={<Suspense fallback={<Loading />}><Processes /></Suspense>} />
              <Route path="approvals" element={<Suspense fallback={<Loading />}><Approvals /></Suspense>} />
              <Route path="review" element={<Suspense fallback={<Loading />}><ReviewQueue /></Suspense>} />
              <Route path="governance-map" element={<Suspense fallback={<Loading />}><GovernanceMap /></Suspense>} />
              <Route path="controls" element={<Controls />} />
              <Route path="audit" element={<AuditLog />} />
              <Route path="traces" element={<Suspense fallback={<Loading />}><Traces /></Suspense>} />
              <Route path="cost" element={<Suspense fallback={<Loading />}><CostCenter /></Suspense>} />
              <Route path="drift" element={<Suspense fallback={<Loading />}><DriftMonitor /></Suspense>} />
              <Route path="compliance" element={<Suspense fallback={<Loading />}><Compliance /></Suspense>} />
              <Route path="redteam" element={<Suspense fallback={<Loading />}><RedTeam /></Suspense>} />
              <Route path="sessions" element={<Suspense fallback={<Loading />}><Sessions /></Suspense>} />
              <Route path="evaluations" element={<Suspense fallback={<Loading />}><Evaluations /></Suspense>} />
              <Route path="memory" element={<Suspense fallback={<Loading />}><Memory /></Suspense>} />
              <Route path="policies" element={<Suspense fallback={<Loading />}><GlobalPolicies /></Suspense>} />
              <Route path="notifications" element={<Suspense fallback={<Loading />}><Notifications /></Suspense>} />
              <Route path="license" element={<Suspense fallback={<Loading />}><License /></Suspense>} />
              <Route path="client-view" element={<Suspense fallback={<Loading />}><ClientView /></Suspense>} />
              <Route path="onboard" element={<Suspense fallback={<Loading />}><OnboardAgent /></Suspense>} />
              <Route path="onboarding" element={<Suspense fallback={<Loading />}><OnboardingApprovals /></Suspense>} />
              <Route path="dlp" element={<Suspense fallback={<Loading />}><DLPDashboard /></Suspense>} />
              <Route path="incidents" element={<Suspense fallback={<Loading />}><IncidentDashboard /></Suspense>} />
              <Route path="ai-registry" element={<Suspense fallback={<Loading />}><AIRegistry /></Suspense>} />
              <Route path="reports" element={<Suspense fallback={<Loading />}><RegulatoryReports /></Suspense>} />
              <Route path="dpia" element={<Suspense fallback={<Loading />}><DPIAWizard /></Suspense>} />
              <Route path="activity-log" element={<Suspense fallback={<Loading />}><ActivityLogPage /></Suspense>} />
              <Route path="vulnops" element={<Suspense fallback={<Loading />}><VulnOps /></Suspense>} />
              <Route path="organization" element={<Suspense fallback={<Loading />}><RegisterOrganization /></Suspense>} />
              <Route path="simulation" element={<Suspense fallback={<Loading />}><Simulation3D /></Suspense>} />
              <Route path="framework-conformance" element={<Suspense fallback={<Loading />}><FrameworkConformance /></Suspense>} />
              <Route path="integration-tests" element={<Suspense fallback={<Loading />}><SandboxRuns /></Suspense>} />
              <Route path="mcp-trust" element={<Suspense fallback={<Loading />}><MCPTrust /></Suspense>} />
              <Route path="ai-policy" element={<Suspense fallback={<Loading />}><AIPolicy /></Suspense>} />
              <Route path="grievances" element={<Suspense fallback={<Loading />}><Grievances /></Suspense>} />
              <Route path="bcp-drills" element={<Suspense fallback={<Loading />}><BCPDrills /></Suspense>} />
              <Route path="eu-ai-act" element={<Suspense fallback={<Loading />}><EuAiAct /></Suspense>} />
              <Route path="guide" element={<Suspense fallback={<Loading />}><Guide3D /></Suspense>} />
              <Route path="cyber-risk" element={<Suspense fallback={<Loading />}><RiskDashboard /></Suspense>} />
              <Route path="cyber-risk/attack-surface" element={<Suspense fallback={<Loading />}><AttackSurface /></Suspense>} />
              <Route path="cyber-risk/threat-detections" element={<Suspense fallback={<Loading />}><ThreatDetections /></Suspense>} />
              <Route path="cyber-risk/playbooks" element={<Suspense fallback={<Loading />}><IRPlaybooks /></Suspense>} />
              <Route path="cyber-risk/threat-intel" element={<Suspense fallback={<Loading />}><AIThreatIntel /></Suspense>} />
              <Route path="cyber-risk/quantification" element={<Suspense fallback={<Loading />}><RiskQuantification /></Suspense>} />
              <Route path="cyber-risk/by-vendor" element={<Suspense fallback={<Loading />}><CyberRiskByVendor /></Suspense>} />

              {/* Role-scoped onboarding views (PR B v60.15) */}
              <Route path="my-submissions" element={
                <Suspense fallback={<Loading />}>
                  <RequireRole role="developer"><MySubmissions /></RequireRole>
                </Suspense>
              } />
              <Route path="onboarding/bu-queue" element={
                <Suspense fallback={<Loading />}>
                  <RequireRole role="bu_head"><BUQueue /></RequireRole>
                </Suspense>
              } />
              <Route path="onboarding/cio-queue" element={
                <Suspense fallback={<Loading />}>
                  <RequireRole role="cio"><CIOQueue /></RequireRole>
                </Suspense>
              } />
              <Route path="admin/users" element={
                <Suspense fallback={<Loading />}>
                  <RequireRole role="admin"><AdminUsers /></RequireRole>
                </Suspense>
              } />
            </Route>
          </Routes>
        </BrowserRouter>
      </ConfigProvider>
    </QueryClientProvider>
  );
}
