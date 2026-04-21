import { useState, useCallback, useEffect } from 'react';
import { Select, Input, Space, Spin, Empty, Tag, message } from 'antd';
import { SearchOutlined, ApartmentOutlined, WifiOutlined, DisconnectOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useAgents, useAgentAction, useKillAgent } from '../api/hooks/useAgents';
import { useProcesses } from '../api/hooks/useProcesses';
import { useControls } from '../api/hooks/useControls';
import { useAgentWebSocket } from '../api/hooks/useAgentWebSocket';
import GovernanceCanvas from '../components/governance-map/GovernanceCanvas';
import GovernanceDetailPanel from '../components/governance-map/GovernanceDetailPanel';
import SubAgentPopup from '../components/governance-map/SubAgentPopup';
import KillConfirmModal from '../components/KillConfirmModal';
import AgentActionsDrawer from '../components/governance-map/AgentActionsDrawer';
import { useGovernanceGraph, type FilterState } from '../hooks/useGovernanceGraph';
import type { Agent } from '../api/types';

export default function GovernanceMap() {
  const navigate = useNavigate();
  const [bu, setBU] = useState('all');
  const { data: agentData, isLoading: agentsLoading } = useAgents(bu);
  const { data: processData } = useProcesses(bu);
  const { data: controlsData } = useControls();

  const agents = agentData?.agents || [];
  const processes = processData?.processes || [];
  const controls = controlsData || [];
  const bus = agentData?.global?.bus || [];

  // Live updates: subscribe to /ws. Heartbeat/alert/registered events
  // invalidate the ['agents'] query so the map refreshes within ~1s instead
  // of waiting for the 30s poll interval. pipelineProgress is available for
  // future wiring into AgentNode progress bars.
  const { connected: wsConnected, pipelineProgress: _pipelineProgress } = useAgentWebSocket();
  void _pipelineProgress;

  // Filters
  const [filters, setFilters] = useState<FilterState>({ bu: 'all', framework: 'all', tier: 'all', status: 'all' });
  const [searchText, setSearchText] = useState('');
  const [searchHighlight, setSearchHighlight] = useState('');

  // Expand/collapse
  const [expandedWorkflows, setExpandedWorkflows] = useState<Set<string>>(new Set());

  // Selection state
  const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [popupOpen, setPopupOpen] = useState(false);
  const [popupData, setPopupData] = useState({ parentAgentId: '', subAgentName: '', parentAgentName: '' });

  // Kill confirm
  const [killTarget, setKillTarget] = useState<Agent | null>(null);

  // Agent Actions drawer (reason + confirmation + recent history)
  const [actionsAgent, setActionsAgent] = useState<Agent | null>(null);
  const [actionsDrawerOpen, setActionsDrawerOpen] = useState(false);

  // Action mutations
  const agentAction = useAgentAction();
  const killAgent = useKillAgent();

  // Listen for workflow toggle events from AgentNode
  useEffect(() => {
    const handler = (e: Event) => {
      const { agentId } = (e as CustomEvent).detail;
      setExpandedWorkflows(prev => {
        const next = new Set(prev);
        if (next.has(agentId)) next.delete(agentId);
        else next.add(agentId);
        return next;
      });
    };
    window.addEventListener('toggle-workflow', handler);
    return () => window.removeEventListener('toggle-workflow', handler);
  }, []);

  // Listen for navigation events from AgentNode (e.g. PENDING badge → Approvals)
  useEffect(() => {
    const handler = (e: Event) => {
      const { path } = (e as CustomEvent).detail;
      if (path) navigate(path);
    };
    window.addEventListener('navigate-to', handler);
    return () => window.removeEventListener('navigate-to', handler);
  }, [navigate]);

  // Listen for agent-action events from AgentNode buttons
  useEffect(() => {
    const handler = (e: Event) => {
      const { agentId, action } = (e as CustomEvent).detail;
      if (action === 'kill') {
        const agent = agents.find(a => a.id === agentId);
        if (agent) setKillTarget(agent);
      } else {
        agentAction.mutate({ agentId, action }, {
          onSuccess: () => message.success(`Agent ${action}ed`),
          onError: () => message.error(`Failed to ${action} agent`),
        });
      }
    };
    window.addEventListener('agent-action', handler);
    return () => window.removeEventListener('agent-action', handler);
  }, [agents, agentAction]);

  // Listen for open-actions-drawer events (from the lightning-bolt icon on
  // each agent card). Opens the full drawer with reason field + history.
  useEffect(() => {
    const handler = (e: Event) => {
      const { agentId } = (e as CustomEvent).detail;
      const agent = agents.find(a => a.id === agentId);
      if (agent) {
        setActionsAgent(agent);
        setActionsDrawerOpen(true);
      }
    };
    window.addEventListener('open-actions-drawer', handler);
    return () => window.removeEventListener('open-actions-drawer', handler);
  }, [agents]);

  const handleKill = () => {
    if (!killTarget) return;
    killAgent.mutate(killTarget.id, {
      onSuccess: () => { message.success(`Agent ${killTarget.name} killed`); setKillTarget(null); },
      onError: () => message.error('Failed to kill agent'),
    });
  };

  // Sync BU filter
  useEffect(() => {
    setFilters(f => ({ ...f, bu }));
  }, [bu]);

  // Build graph
  const { nodes, edges } = useGovernanceGraph(agents, processes, controls, filters, 'none', 'LR', expandedWorkflows);

  // Unique values for filters
  const statuses = [...new Set(agents.map(a => a.status).filter(Boolean))];

  // Node click handler
  const handleNodeClick = useCallback((nodeId: string, nodeType: string) => {
    if (nodeType === 'agentNode') {
      const agent = agents.find(a => a.id === nodeId);
      if (agent) {
        setSelectedAgent(agent);
        setDrawerOpen(true);
      }
    } else if (nodeType === 'subAgentNode') {
      const parts = nodeId.split('__sub__');
      if (parts.length === 2) {
        const parentAgent = agents.find(a => a.id === parts[0]);
        setPopupData({
          parentAgentId: parts[0],
          subAgentName: parts[1],
          parentAgentName: parentAgent?.name || '',
        });
        setPopupOpen(true);
      }
    }
  }, [agents]);

  // Search debounce
  useEffect(() => {
    const t = setTimeout(() => setSearchHighlight(searchText), 300);
    return () => clearTimeout(t);
  }, [searchText]);

  if (agentsLoading) {
    return <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}><Spin size="large" /></div>;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* Header */}
      <div style={{ padding: '12px 24px', flexShrink: 0, borderBottom: '1px solid #e2e5ed' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <Space align="center" size={12}>
            <ApartmentOutlined style={{ fontSize: 18, color: '#6366f1' }} />
            <span style={{ fontSize: 16, fontWeight: 600, whiteSpace: 'nowrap' }}>Governance Map</span>
            <Tag color="blue">{agents.length} agent{agents.length !== 1 ? 's' : ''}</Tag>
            <Tag
              color={wsConnected ? 'green' : 'default'}
              icon={wsConnected ? <WifiOutlined /> : <DisconnectOutlined />}
              title={wsConnected ? 'Live updates via WebSocket' : 'Polling — reconnecting to WebSocket'}
            >
              {wsConnected ? 'Live' : 'Polling'}
            </Tag>
            <div style={{ width: 1, height: 20, background: '#e2e5ed' }} />
            <Select
              value={bu}
              onChange={setBU}
              style={{ width: 160 }}
              size="small"
              options={[
                { value: 'all', label: 'All Business Units' },
                ...bus.map((b: string) => ({ value: b, label: b.charAt(0).toUpperCase() + b.slice(1) })),
              ]}
            />
            <Select
              value={filters.tier}
              onChange={v => setFilters(f => ({ ...f, tier: v }))}
              style={{ width: 120 }}
              size="small"
              options={[
                { value: 'all', label: 'All Tiers' },
                { value: 'TIER_1', label: 'Tier 1 (Read)' },
                { value: 'TIER_2', label: 'Tier 2 (Supervised)' },
                { value: 'TIER_3', label: 'Tier 3 (Auto)' },
              ]}
            />
            <Select
              value={filters.status}
              onChange={v => setFilters(f => ({ ...f, status: v }))}
              style={{ width: 130 }}
              size="small"
              options={[
                { value: 'all', label: 'All Statuses' },
                ...statuses.map(s => ({ value: s, label: s.charAt(0).toUpperCase() + s.slice(1) })),
              ]}
            />
          </Space>
          <Input
            placeholder="Search agents..."
            prefix={<SearchOutlined />}
            value={searchText}
            onChange={e => setSearchText(e.target.value)}
            style={{ width: 200 }}
            size="small"
            allowClear
          />
        </div>
      </div>

      {/* Canvas */}
      <div className="governance-map-container" style={{ flex: 1, minHeight: 0 }}>
        {nodes.length === 0 ? (
          <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100%' }}>
            <Empty description="No agents found. Register agents to see the governance map." />
          </div>
        ) : (
          <GovernanceCanvas
            nodes={nodes}
            edges={edges}
            onNodeClick={handleNodeClick}
            searchHighlight={searchHighlight}
          />
        )}
      </div>

      {/* Detail drawer for agents */}
      <GovernanceDetailPanel
        agent={selectedAgent}
        controls={controls}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      />

      {/* Sub-agent popup */}
      <SubAgentPopup
        open={popupOpen}
        onClose={() => setPopupOpen(false)}
        parentAgentId={popupData.parentAgentId}
        subAgentName={popupData.subAgentName}
        parentAgentName={popupData.parentAgentName}
      />

      {/* Kill confirmation modal */}
      <KillConfirmModal
        agentName={killTarget?.name || ''}
        open={!!killTarget}
        onCancel={() => setKillTarget(null)}
        onConfirm={handleKill}
        loading={killAgent.isPending}
      />

      {/* Agent Actions drawer — opens via the lightning-bolt icon on each card */}
      <AgentActionsDrawer
        agent={actionsAgent}
        open={actionsDrawerOpen}
        onClose={() => setActionsDrawerOpen(false)}
      />
    </div>
  );
}
