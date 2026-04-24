import { useMemo } from 'react';
import { Select, Space, Button, Tag } from 'antd';
import { CloseOutlined, ApartmentOutlined, ClusterOutlined, RobotOutlined } from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import { useAgents } from '../api/hooks/useAgents';
import { useProcesses } from '../api/hooks/useProcesses';

/**
 * Cascading BU → Process → Agent filter, mirroring the onboarding
 * wizard's hierarchy. Drop-in replacement for the single BU filter on
 * `/audit` and `/traces`.
 *
 * State is URL-param-backed (`bu`, `process`, `agent_id`) so:
 *   - the filter survives refresh,
 *   - the filtered view is shareable by URL,
 *   - pages can re-read the same params without duplicate state.
 *
 * Dependencies — all already in the app:
 *   - `useAgents()`  → full agent list + global.bus for the BU dropdown.
 *   - `useProcesses(bu)` → processes filtered by BU (server-side).
 */

export interface HierarchyFilterValue {
  bu: string;          // "" | "all" means unfiltered
  process: string;     // process NAME (ProcessModel.name); "" means unfiltered
  agent_id: string;    // AgentModel.id; "" means unfiltered
}

export function useHierarchyFilter(): {
  value: HierarchyFilterValue;
  setValue: (v: HierarchyFilterValue) => void;
  clear: () => void;
} {
  const [sp, setSp] = useSearchParams();
  const value: HierarchyFilterValue = {
    bu: sp.get('bu') || '',
    process: sp.get('process') || '',
    agent_id: sp.get('agent_id') || '',
  };
  const setValue = (v: HierarchyFilterValue) => {
    const next = new URLSearchParams(sp);
    // Preserve any unrelated params (?page=, etc.) while toggling ours.
    if (v.bu) next.set('bu', v.bu); else next.delete('bu');
    if (v.process) next.set('process', v.process); else next.delete('process');
    if (v.agent_id) next.set('agent_id', v.agent_id); else next.delete('agent_id');
    setSp(next, { replace: true });
  };
  const clear = () => {
    const next = new URLSearchParams(sp);
    ['bu', 'process', 'agent_id'].forEach(k => next.delete(k));
    setSp(next, { replace: true });
  };
  return { value, setValue, clear };
}

interface Props {
  value: HierarchyFilterValue;
  onChange: (v: HierarchyFilterValue) => void;
  /** Hide the clear-all button when there's only one row of controls anyway. */
  showClear?: boolean;
  /** Compact width for tight toolbars (e.g. Traces Card extra slot). */
  compact?: boolean;
}

/**
 * Stateless cascading filter bar. Parent owns the value (typically via
 * ``useHierarchyFilter``). Cascade rules:
 *   - BU change → process + agent reset.
 *   - Process change → agent reset.
 *   - Agent change → leaf (no reset).
 *
 * Options come from the shared ``useAgents`` / ``useProcesses`` hooks so
 * every page using this bar sees the same, auto-refreshed universe.
 */
export default function HierarchyFilterBar({
  value, onChange, showClear = true, compact = false,
}: Props) {
  const { data: agentData } = useAgents();
  const { data: processData } = useProcesses(value.bu || 'all');

  const bus: string[] = agentData?.global?.bus || [];
  const allProcesses = processData?.processes || [];
  const allAgents = agentData?.agents || [];

  // Processes are server-filtered by BU when BU is set. When not set we
  // still show every process (useProcesses('all') returns the full list).
  const processOptions = useMemo(
    () => {
      // Collapse duplicate process names (a process name like "Loan
      // Origination" can exist for multiple agents).
      const seen = new Set<string>();
      const uniq: { label: string; value: string }[] = [];
      for (const p of allProcesses) {
        if (!p?.name || seen.has(p.name)) continue;
        seen.add(p.name);
        uniq.push({ label: p.name, value: p.name });
      }
      return uniq;
    },
    [allProcesses],
  );

  // Agent dropdown is narrowed by BU AND by process (if either is set).
  // When process is picked, only agents whose processes.name == process
  // are listed. Join on processData.
  const agentOptions = useMemo(() => {
    const agentIdsForProcess = value.process
      ? new Set(
          allProcesses
            .filter(p => p.name === value.process)
            .map(p => p.agent_id),
        )
      : null;
    return allAgents
      .filter(a => !value.bu || value.bu === 'all' || a.bu === value.bu)
      .filter(a => !agentIdsForProcess || agentIdsForProcess.has(a.id))
      .map(a => ({
        label: a.agent_code ? `${a.name} (${a.agent_code})` : a.name,
        value: a.id,
      }));
  }, [allAgents, allProcesses, value.bu, value.process]);

  const width = compact ? 140 : 180;

  return (
    <Space wrap>
      <Select
        placeholder={<span><ApartmentOutlined /> BU</span>}
        allowClear
        value={value.bu || undefined}
        style={{ width }}
        onChange={(v) => onChange({ bu: v || '', process: '', agent_id: '' })}
        options={[
          { label: 'All BUs', value: 'all' },
          ...bus.map(b => ({ label: b, value: b })),
        ]}
      />
      <Select
        placeholder={<span><ClusterOutlined /> Process</span>}
        allowClear
        value={value.process || undefined}
        style={{ width }}
        disabled={processOptions.length === 0}
        onChange={(v) => onChange({ bu: value.bu, process: v || '', agent_id: '' })}
        options={processOptions}
        notFoundContent="No processes"
      />
      <Select
        placeholder={<span><RobotOutlined /> Agent</span>}
        allowClear
        value={value.agent_id || undefined}
        style={{ width: width + 40 }}
        disabled={agentOptions.length === 0}
        onChange={(v) => onChange({ ...value, agent_id: v || '' })}
        options={agentOptions}
        showSearch
        optionFilterProp="label"
      />
      {showClear && (value.bu || value.process || value.agent_id) && (
        <Button
          size="small"
          type="text"
          icon={<CloseOutlined />}
          onClick={() => onChange({ bu: '', process: '', agent_id: '' })}
        >
          Clear
        </Button>
      )}
      {(value.process || value.agent_id) && (
        <Tag color="blue" style={{ marginLeft: 4 }}>
          hierarchy active
        </Tag>
      )}
    </Space>
  );
}
