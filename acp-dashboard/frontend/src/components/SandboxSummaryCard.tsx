import { Spin, Tag, Tooltip } from 'antd';
import { CheckCircleOutlined, CloseCircleOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useSandboxRuns } from '../api/hooks/useSandboxRuns';

interface Props {
  agentId: string;
  style?: React.CSSProperties;
}

const STATUS_COLOR: Record<string, string> = {
  pending: 'default',
  running: 'blue',
  completed: 'green',
  failed: 'red',
};

export default function SandboxSummaryCard({ agentId, style }: Props) {
  const navigate = useNavigate();
  const { data, isLoading } = useSandboxRuns(agentId, { limit: 1 });
  const latest = data?.runs?.[0];

  const baseStyle: React.CSSProperties = {
    background: 'rgba(15,17,23,0.88)',
    backdropFilter: 'blur(8px)',
    border: '1px solid rgba(99,102,241,0.3)',
    borderRadius: 10,
    padding: '10px 14px',
    minWidth: 220,
    color: '#e2e5ed',
    cursor: 'pointer',
    ...style,
  };

  if (isLoading) {
    return (
      <div style={baseStyle}>
        <Spin size="small" /> <span style={{ fontSize: 11, color: '#9ca3af', marginLeft: 6 }}>Loading sandbox status…</span>
      </div>
    );
  }

  if (!latest) {
    return (
      <Tooltip title="Trigger a sandbox run from the agent's Integration Tests tab">
        <div style={baseStyle} onClick={() => navigate(`/governance/${agentId}?tab=integration-tests`)}>
          <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#6b7280', letterSpacing: 0.5 }}>
            Sandbox Integration
          </div>
          <div style={{ fontSize: 13, fontWeight: 600, marginTop: 2 }}>No runs yet — click to open</div>
        </div>
      </Tooltip>
    );
  }

  const passed = latest.passed_probes ?? 0;
  const total = latest.total_probes ?? 0;
  const icon =
    latest.status === 'completed' && latest.failed_probes === 0 ? <CheckCircleOutlined /> :
    latest.status === 'failed' || (latest.failed_probes ?? 0) > 0 ? <CloseCircleOutlined /> :
    <ClockCircleOutlined />;

  return (
    <Tooltip title={`Open Integration Tests tab · triggered ${latest.trigger_reason}`}>
      <div style={baseStyle} onClick={() => navigate(`/governance/${agentId}?tab=integration-tests`)}>
        <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#6b7280', letterSpacing: 0.5 }}>
          Sandbox Integration
        </div>
        <div style={{ fontSize: 13, fontWeight: 600, marginTop: 2, display: 'flex', alignItems: 'center', gap: 6 }}>
          {icon}
          <span>Latest: {passed}/{total} passed</span>
          <Tag color={STATUS_COLOR[latest.status] || 'default'} style={{ marginLeft: 'auto' }}>
            {latest.status}
          </Tag>
        </div>
        {latest.started_at && (
          <div style={{ fontSize: 10, color: '#9ca3af', marginTop: 2 }}>
            {new Date(latest.started_at).toLocaleString()}
          </div>
        )}
      </div>
    </Tooltip>
  );
}
