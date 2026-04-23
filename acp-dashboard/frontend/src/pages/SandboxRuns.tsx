/**
 * SandboxRuns — top-level page for browsing integration-test / sandbox
 * runs across all registered agents. Wraps the existing per-agent
 * IntegrationTestsPanel with an agent picker so the panel can be reached
 * from the sidebar instead of only through the Governance Map drawer.
 */
import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Card, Empty, Select, Space, Typography } from 'antd';
import { ExperimentOutlined } from '@ant-design/icons';
import IntegrationTestsPanel from '../components/IntegrationTestsPanel';
import { useAgents } from '../api/hooks/useAgents';

const { Title, Text } = Typography;

export default function SandboxRuns() {
  const [searchParams, setSearchParams] = useSearchParams();
  const agentId = searchParams.get('agent_id');

  // Match the Simulation page's behaviour — include test / sandbox agents
  // in the picker since this IS the page where those show up.
  const agentsQuery = useAgents('all', { includeTest: true });
  const agents = agentsQuery.data?.agents ?? [];
  const options = useMemo(
    () => agents.map((a) => ({
      value: a.id,
      label: `${a.name} (${a.bu || 'no BU'}) · ${a.framework || 'unknown'}`,
    })),
    [agents],
  );

  const setAgent = (v: string | undefined) => {
    const next = new URLSearchParams(searchParams);
    if (v) next.set('agent_id', v); else next.delete('agent_id');
    setSearchParams(next);
  };

  return (
    <div>
      <Space align="center" size={12} style={{ marginBottom: 16 }}>
        <ExperimentOutlined style={{ fontSize: 22, color: '#6366f1' }} />
        <Title level={3} style={{ margin: 0 }}>Integration Tests</Title>
        <Text type="secondary">
          Sandbox probe runs — every governance control exercised against the live agent.
        </Text>
      </Space>

      <Card style={{ marginBottom: 16 }}>
        <Space align="center" wrap>
          <Text strong>Agent:</Text>
          <Select
            style={{ minWidth: 380 }}
            placeholder="Pick an agent to view its sandbox runs"
            value={agentId ?? undefined}
            allowClear
            showSearch
            optionFilterProp="label"
            onChange={setAgent}
            options={options}
            loading={agentsQuery.isLoading}
          />
          {agents.length === 0 && !agentsQuery.isLoading && (
            <Text type="secondary">No agents registered yet.</Text>
          )}
        </Space>
      </Card>

      {agentId ? (
        <IntegrationTestsPanel agentId={agentId} />
      ) : (
        <Card>
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span>
                Pick an agent above to see its integration-test history, probe-by-probe pass/fail,
                and trigger a fresh sandbox run.
              </span>
            }
          />
        </Card>
      )}
    </div>
  );
}
