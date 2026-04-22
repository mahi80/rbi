import { useQuery } from '@tanstack/react-query';
import { Card, Col, Empty, Row, Space, Table, Tag, Typography, Alert } from 'antd';
import { CheckCircleOutlined, CloseCircleOutlined, MinusCircleOutlined } from '@ant-design/icons';
import api from '../api/client';

const { Text } = Typography;

interface CanaryRun {
  id: string;
  framework: string;
  agent_id: string;
  status: 'pass' | 'fail' | 'running' | 'skip';
  started_at: string | null;
  completed_at: string | null;
  expected_events: Record<string, unknown>;
  observed_events: Record<string, unknown>;
  expected_controls: string[];
  observed_controls: string[];
  error_text: string;
}

interface RunsResponse {
  runs: CanaryRun[];
  latest_per_framework: Record<string, CanaryRun>;
}

const FRAMEWORKS = [
  'langgraph',
  'crewai',
  'openai',
  'mcp',
  'a2a',
  'azure',
  'bedrock',
  'databricks',
  'copilot',
];

function statusColor(s: string) {
  if (s === 'pass') return 'green';
  if (s === 'fail') return 'red';
  if (s === 'running') return 'blue';
  if (s === 'skip') return 'default';
  return 'default';
}

function statusIcon(s: string) {
  if (s === 'pass') return <CheckCircleOutlined />;
  if (s === 'fail') return <CloseCircleOutlined />;
  return <MinusCircleOutlined />;
}

function statusLabel(s: string): string {
  if (s === 'skip') return 'NOT REGISTERED';
  return s.toUpperCase();
}

function FrameworkCard({ fw, latest }: { fw: string; latest?: CanaryRun }) {
  if (!latest) {
    return (
      <Card title={<Text strong>{fw}</Text>} size="small" style={{ minHeight: 140 }}>
        <Text type="secondary">No runs yet</Text>
      </Card>
    );
  }

  const whenIso = latest.completed_at || latest.started_at;
  const when = whenIso ? new Date(whenIso).toLocaleString() : '—';

  return (
    <Card
      title={
        <Space>
          <Text strong>{fw}</Text>
          <Tag icon={statusIcon(latest.status)} color={statusColor(latest.status)}>
            {statusLabel(latest.status)}
          </Tag>
        </Space>
      }
      size="small"
      style={{ minHeight: 140 }}
    >
      <div>
        <Text type="secondary" style={{ fontSize: 12 }}>Last run: </Text>
        <Text style={{ fontSize: 12 }}>{when}</Text>
      </div>
      {latest.error_text && (
        <div style={{ marginTop: 6, fontSize: 12, color: '#dc2626' }}>
          {latest.error_text.slice(0, 140)}
        </div>
      )}
      {latest.observed_controls?.length > 0 && (
        <div style={{ marginTop: 6 }}>
          <Text type="secondary" style={{ fontSize: 11 }}>Controls: </Text>
          <Space wrap size={[2, 2]}>
            {latest.observed_controls.slice(0, 6).map((c) => (
              <Tag key={c} color="green" style={{ margin: 0, fontSize: 10 }}>{c}</Tag>
            ))}
          </Space>
        </div>
      )}
    </Card>
  );
}

export default function FrameworkConformance() {
  const { data, isLoading } = useQuery<RunsResponse>({
    queryKey: ['canary-runs'],
    queryFn: () => api.get('/api/canaries/runs').then((r) => r.data),
    refetchInterval: 30_000,
  });

  const latest = data?.latest_per_framework ?? {};
  const runs = data?.runs ?? [];
  const totalRuns = runs.length;
  const passRuns = runs.filter((r) => r.status === 'pass').length;

  return (
    <div style={{ padding: 24 }}>
      <Typography.Title level={3}>Framework Conformance</Typography.Title>
      <Text type="secondary">
        Continuous canary runs prove each framework adapter is still wiring govern() correctly.
        Green = latest run passed all expected events + controls.
      </Text>

      <div style={{ margin: '16px 0' }}>
        <Space>
          <Tag color="blue">{totalRuns} total runs</Tag>
          <Tag color="green">{passRuns} pass</Tag>
          <Tag color="red">{runs.filter((r) => r.status === 'fail').length} fail</Tag>
          <Tag color="default">{runs.filter((r) => r.status === 'skip').length} skip</Tag>
        </Space>
      </div>

      {!isLoading && totalRuns === 0 && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="No canary runs yet"
          description="LangGraph canary runs on a 6-hour cron. Trigger one manually via: docker exec acp-google python /app/scripts/run_canary.py --framework langgraph --agent-id <id>"
        />
      )}

      <Row gutter={[12, 12]}>
        {FRAMEWORKS.map((fw) => (
          <Col key={fw} xs={24} sm={12} md={8} lg={6}>
            <FrameworkCard fw={fw} latest={latest[fw]} />
          </Col>
        ))}
      </Row>

      <Typography.Title level={4} style={{ marginTop: 32 }}>Recent runs</Typography.Title>
      {runs.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No canary runs yet" />
      ) : (
        <Table<CanaryRun>
          dataSource={runs}
          rowKey="id"
          size="small"
          loading={isLoading}
          pagination={{ pageSize: 20, size: 'small' }}
          columns={[
            {
              title: 'Started',
              dataIndex: 'started_at',
              width: 170,
              render: (v) => (v ? new Date(v).toLocaleString() : '—'),
            },
            {
              title: 'Framework',
              dataIndex: 'framework',
              width: 120,
              render: (f: string) => <Tag>{f}</Tag>,
            },
            {
              title: 'Agent',
              dataIndex: 'agent_id',
              width: 260,
              render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text>,
            },
            {
              title: 'Status',
              dataIndex: 'status',
              width: 90,
              render: (s: string) => (
                <Tag icon={statusIcon(s)} color={statusColor(s)}>{statusLabel(s)}</Tag>
              ),
            },
            {
              title: 'Observed controls',
              dataIndex: 'observed_controls',
              render: (cs: string[] | undefined) => (
                <Space wrap size={[2, 2]}>
                  {(cs || []).slice(0, 8).map((c) => (
                    <Tag key={c} color="geekblue" style={{ fontSize: 10 }}>{c}</Tag>
                  ))}
                </Space>
              ),
            },
            {
              title: 'Error',
              dataIndex: 'error_text',
              render: (e: string) =>
                e ? <Text type="danger" style={{ fontSize: 12 }}>{e.slice(0, 120)}</Text> : '',
            },
          ]}
        />
      )}
    </div>
  );
}
