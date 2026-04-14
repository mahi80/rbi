import { useState, useCallback, useEffect } from 'react';
import { Select, Segmented, Input, Space, Spin, Empty, Tag } from 'antd';
import { SearchOutlined, ApartmentOutlined } from '@ant-design/icons';
import { useAgents } from '../api/hooks/useAgents';
import { useProcesses } from '../api/hooks/useProcesses';
import { useControls } from '../api/hooks/useControls';
import GovernanceCanvas from '../components/governance-map/GovernanceCanvas';
import GovernanceDetailPanel from '../components/governance-map/GovernanceDetailPanel';
import SubAgentPopup from '../components/governance-map/SubAgentPopup';
import BUFilter from '../components/BUFilter';
import { useGovernanceGraph, type FilterState, type GroupBy, type LayoutDir } from '../hooks/useGovernanceGraph';
import type { Agent } from '../api/types';

export default function GovernanceMap() {
  const [bu, setBU] = useState('all');
  const { data: agentData, isLoading: agentsLoading } = useAgents(bu);
  const { data: processData } = useProcesses(bu);
  const { data: controlsData } = useControls();

  const agents = agentData?.agents || [];
  const processes = processData?.processes || [];
  const controls = controlsData || [];
  const bus = agentData?.global?.bus || [];

  // Filters
  const [filters, setFilters] = useState<FilterState>({ bu: 'all', framework: 'all', tier: 'all', status: 'all' });
  const [groupBy, setGroupBy] = useState<GroupBy>('none');
  const [layoutDir, setLayoutDir] = useState<LayoutDir>('TB');
  const [searchText, setSearchText] = useState('');
  const [searchHighlight, setSearchHighlight] = useState('');

  // Expand/collapse
  const [expandedWorkflows, setExpandedWorkflows] = useState<Set<string>>(new Set());

  // Selection state
  const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [popupOpen, setPopupOpen] = useState(false);
  const [popupData, setPopupData] = useState({ parentAgentId: '', subAgentName: '', parentAgentName: '' });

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

  // Sync BU filter
  useEffect(() => {
    setFilters(f => ({ ...f, bu }));
  }, [bu]);

  // Build graph
  const { nodes, edges } = useGovernanceGraph(agents, processes, controls, filters, groupBy, layoutDir, expandedWorkflows);

  // Unique values for filters
  const frameworks = [...new Set(agents.map(a => a.framework).filter(Boolean))];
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
      // nodeId format: parentId__sub__subName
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
      <div style={{ padding: '16px 24px 0', flexShrink: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
          <Space align="center">
            <ApartmentOutlined style={{ fontSize: 18, color: '#6366f1' }} />
            <span style={{ fontSize: 16, fontWeight: 600, whiteSpace: 'nowrap' }}>Governance Map</span>
            <Tag color="blue">{agents.length} agent{agents.length !== 1 ? 's' : ''}</Tag>
          </Space>
          <Input
            placeholder="Search agents..."
            prefix={<SearchOutlined />}
            value={searchText}
            onChange={e => setSearchText(e.target.value)}
            style={{ width: 220 }}
            allowClear
          />
        </div>

        {/* Filters bar */}
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
          <BUFilter bus={bus} value={bu} onChange={setBU} />
          <Select
            value={filters.framework}
            onChange={v => setFilters(f => ({ ...f, framework: v }))}
            style={{ width: 130 }}
            size="small"
            options={[{ value: 'all', label: 'All Frameworks' }, ...frameworks.map(f => ({ value: f, label: f }))]}
          />
          <Select
            value={filters.tier}
            onChange={v => setFilters(f => ({ ...f, tier: v }))}
            style={{ width: 120 }}
            size="small"
            options={[
              { value: 'all', label: 'All Tiers' },
              { value: 'TIER_1', label: 'TIER_1' },
              { value: 'TIER_2', label: 'TIER_2' },
              { value: 'TIER_3', label: 'TIER_3' },
            ]}
          />
          <Select
            value={filters.status}
            onChange={v => setFilters(f => ({ ...f, status: v }))}
            style={{ width: 120 }}
            size="small"
            options={[{ value: 'all', label: 'All Status' }, ...statuses.map(s => ({ value: s, label: s.toUpperCase() }))]}
          />
          <Segmented
            value={groupBy}
            onChange={v => setGroupBy(v as GroupBy)}
            options={[
              { value: 'none', label: 'No Group' },
              { value: 'bu', label: 'By BU' },
              { value: 'process', label: 'By Process' },
            ]}
            size="small"
          />
          <Segmented
            value={layoutDir}
            onChange={v => setLayoutDir(v as LayoutDir)}
            options={[
              { value: 'TB', label: 'Top-Down' },
              { value: 'LR', label: 'Left-Right' },
            ]}
            size="small"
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
    </div>
  );
}
