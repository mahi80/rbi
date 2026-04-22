import { useState } from 'react';
import { Alert, Button, Divider, Empty, Modal, Space, Table, Tag, Tooltip, Typography } from 'antd';
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  ClockCircleOutlined,
  MinusCircleOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import {
  useSandboxRuns,
  useSandboxRunDetail,
  useRunSandboxTests,
  type SandboxProbe,
  type SandboxRun,
} from '../api/hooks/useSandboxRuns';
import {
  useSubAgentCoverage,
  useDeclaredVsObserved,
} from '../api/hooks/useSubAgentCoverage';

const { Text } = Typography;

interface Props {
  agentId: string;
}

const PROBE_STATUS_COLOR: Record<string, string> = {
  pass: 'green',
  fail: 'red',
  skipped: 'default',
  timeout: 'orange',
  running: 'blue',
  pending: 'default',
};

const PROBE_STATUS_ICON: Record<string, typeof CheckCircleOutlined> = {
  pass: CheckCircleOutlined,
  fail: CloseCircleOutlined,
  skipped: MinusCircleOutlined,
  timeout: ClockCircleOutlined,
  running: PlayCircleOutlined,
  pending: ClockCircleOutlined,
};

const RUN_STATUS_COLOR: Record<string, string> = {
  pending: 'default',
  running: 'blue',
  completed: 'green',
  failed: 'red',
};

function ProbeBadge({ probe, onClick }: { probe: SandboxProbe; onClick: () => void }) {
  const Icon = PROBE_STATUS_ICON[probe.status] || MinusCircleOutlined;
  return (
    <Tag
      icon={<Icon />}
      color={PROBE_STATUS_COLOR[probe.status] || 'default'}
      style={{ cursor: 'pointer', marginBottom: 4 }}
      onClick={onClick}
    >
      {probe.control_id} · {probe.probe_name.replace(/_/g, ' ')}
    </Tag>
  );
}

function RunRow({ runId }: { runId: string }) {
  const { data, isLoading } = useSandboxRunDetail(runId);
  const [selectedProbe, setSelectedProbe] = useState<SandboxProbe | null>(null);

  if (isLoading || !data) {
    return <Text type="secondary">Loading probe details…</Text>;
  }

  let evidencePretty = '';
  if (selectedProbe) {
    try {
      evidencePretty = JSON.stringify(JSON.parse(selectedProbe.evidence_json || '{}'), null, 2);
    } catch {
      evidencePretty = selectedProbe.evidence_json || '';
    }
  }

  return (
    <div style={{ padding: '8px 0' }}>
      {data.probes.length === 0 ? (
        <Text type="secondary">No probes yet — run is still starting.</Text>
      ) : (
        <Space wrap size={[4, 4]}>
          {data.probes.map((p) => (
            <ProbeBadge key={p.id} probe={p} onClick={() => setSelectedProbe(p)} />
          ))}
        </Space>
      )}
      <Modal
        open={!!selectedProbe}
        title={selectedProbe ? `${selectedProbe.control_id} · ${selectedProbe.probe_name}` : ''}
        onCancel={() => setSelectedProbe(null)}
        footer={null}
        width={640}
      >
        {selectedProbe && (
          <div>
            <p>
              <Text strong>Status: </Text>
              <Tag color={PROBE_STATUS_COLOR[selectedProbe.status] || 'default'}>
                {selectedProbe.status}
              </Tag>
              <Text type="secondary" style={{ marginLeft: 8 }}>
                {selectedProbe.duration_ms}ms
              </Text>
            </p>
            <p>
              <Text strong>Expected:</Text>
              <div style={{ paddingLeft: 12, color: '#555' }}>{selectedProbe.expected}</div>
            </p>
            <p>
              <Text strong>Observed:</Text>
              <div style={{ paddingLeft: 12, color: '#555' }}>{selectedProbe.observed}</div>
            </p>
            <p>
              <Text strong>Evidence:</Text>
              <pre
                style={{
                  background: '#f5f5f5',
                  padding: 12,
                  borderRadius: 4,
                  fontSize: 12,
                  maxHeight: 320,
                  overflow: 'auto',
                }}
              >
                {evidencePretty}
              </pre>
            </p>
          </div>
        )}
      </Modal>
    </div>
  );
}

function SubAgentCoverageSection({ agentId }: { agentId: string }) {
  const { data, isLoading } = useSubAgentCoverage(agentId, 24);

  if (isLoading || !data) return null;
  if (data.declared_total === 0) return null;

  const silentPct = Math.round((data.silent_total / data.declared_total) * 100);

  return (
    <div style={{ marginBottom: 16, padding: 12, border: '1px solid #f0f0f0', borderRadius: 4 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <Text strong>Sub-agent coverage (last 24h)</Text>
        <Space size={4}>
          <Tag color="green">{data.emitted_total} emitted</Tag>
          <Tag color={data.silent_total > 0 ? 'orange' : 'default'}>
            {data.silent_total} silent ({silentPct}%)
          </Tag>
          <Tag>{data.declared_total} declared</Tag>
        </Space>
      </div>
      <Space wrap size={[4, 4]}>
        {data.coverage.map((c) => (
          <Tooltip
            key={c.name}
            title={
              c.silent
                ? `${c.name} — declared but no audit traffic in last 24h`
                : `${c.name} — ${c.emitted_count} audit row(s)`
            }
          >
            <Tag
              color={c.silent ? 'default' : 'green'}
              icon={c.silent ? <MinusCircleOutlined /> : <CheckCircleOutlined />}
            >
              {c.name}
              {!c.silent && <span style={{ marginLeft: 4, opacity: 0.7 }}>×{c.emitted_count}</span>}
            </Tag>
          </Tooltip>
        ))}
      </Space>
      {data.unknown_emissions.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {data.unknown_emissions.length} tool_name(s) observed but not matching any declared sub-agent:
          </Text>
          <div style={{ marginTop: 4 }}>
            <Space wrap size={[4, 4]}>
              {data.unknown_emissions.slice(0, 8).map((u) => (
                <Tag key={u.tool_name} color="orange">
                  {u.tool_name} ×{u.count}
                </Tag>
              ))}
            </Space>
          </div>
        </div>
      )}
    </div>
  );
}

function DeclaredVsObservedSection({ agentId }: { agentId: string }) {
  const { data, isLoading } = useDeclaredVsObserved(agentId, 24);

  if (isLoading || !data) return null;
  if (data.declared_count === 0 && data.observed_count === 0) return null;

  return (
    <div style={{ marginBottom: 16, padding: 12, border: '1px solid #f0f0f0', borderRadius: 4 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <Text strong>AEGIS declared vs observed (last 24h)</Text>
        <Space size={4}>
          <Tag color="blue">{data.declared_count} declared</Tag>
          <Tag color="green">{data.observed_count} observed</Tag>
          {data.declared_count > 0 && (
            <Tag color={data.declared_count > data.observed_count ? 'orange' : 'default'}>
              delta {data.declared_count - data.observed_count}
            </Tag>
          )}
        </Space>
      </div>
      {data.scanner_framework && (
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
          Scanner framework: <Tag style={{ marginLeft: 4 }}>{data.scanner_framework}</Tag>
        </Text>
      )}
      {data.declared_count === 0 && (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 4 }}
          message="No AEGIS integration points on record — onboarding scan report missing or empty."
        />
      )}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginTop: 8 }}>
        <div>
          <Text type="secondary" style={{ fontSize: 12 }}>Declared (govern() insertion sites)</Text>
          <div style={{ marginTop: 4, maxHeight: 120, overflow: 'auto' }}>
            {data.declared.length === 0 ? (
              <Text type="secondary" style={{ fontSize: 12 }}>—</Text>
            ) : (
              data.declared.slice(0, 20).map((ip, i) => (
                <div key={`${ip.file}:${ip.line}:${i}`} style={{ fontSize: 12, fontFamily: 'monospace' }}>
                  {ip.file}:{ip.line} <Text type="secondary">({ip.framework})</Text>
                </div>
              ))
            )}
          </div>
        </div>
        <div>
          <Text type="secondary" style={{ fontSize: 12 }}>Observed (distinct tool_name)</Text>
          <div style={{ marginTop: 4, maxHeight: 120, overflow: 'auto' }}>
            {data.observed.length === 0 ? (
              <Text type="secondary" style={{ fontSize: 12 }}>No audit traffic in window</Text>
            ) : (
              <Space wrap size={[4, 4]}>
                {data.observed.slice(0, 20).map((o) => (
                  <Tag key={o.tool_name}>
                    {o.tool_name} <span style={{ opacity: 0.7 }}>×{o.count}</span>
                  </Tag>
                ))}
              </Space>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function IntegrationTestsPanel({ agentId }: Props) {
  const { data, isLoading, refetch } = useSandboxRuns(agentId);
  const runTests = useRunSandboxTests();

  const runs: SandboxRun[] = data?.runs ?? [];
  const latest = runs[0];
  const anyActive = runs.some((r) => r.status === 'pending' || r.status === 'running');

  return (
    <div>
      <SubAgentCoverageSection agentId={agentId} />
      <DeclaredVsObservedSection agentId={agentId} />
      <Divider style={{ margin: '8px 0 16px' }} />
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
        <Space>
          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            loading={runTests.isPending}
            disabled={anyActive}
            onClick={() => runTests.mutate(agentId)}
          >
            Run tests
          </Button>
          <Button icon={<ReloadOutlined />} onClick={() => refetch()} disabled={isLoading}>
            Refresh
          </Button>
        </Space>
        {latest && (
          <Text type="secondary">
            Latest: {latest.passed_probes}/{latest.total_probes} passed · {latest.status}
          </Text>
        )}
      </div>

      {runTests.isError && (
        <Alert
          type="error"
          message="Failed to trigger sandbox run"
          description={(runTests.error as Error)?.message || 'Unknown error'}
          showIcon
          closable
          style={{ marginBottom: 12 }}
        />
      )}

      {runs.length === 0 && !isLoading ? (
        <Empty
          description="No runs yet — click Run tests to fire the first one."
          image={Empty.PRESENTED_IMAGE_SIMPLE}
        />
      ) : (
        <Table<SandboxRun>
          dataSource={runs}
          rowKey="id"
          size="small"
          loading={isLoading}
          pagination={{ pageSize: 10, size: 'small' }}
          expandable={{
            expandedRowRender: (record) => <RunRow runId={record.id} />,
            rowExpandable: (record) =>
              record.total_probes > 0 ||
              record.status === 'running' ||
              record.status === 'pending',
          }}
          columns={[
            {
              title: 'Started',
              dataIndex: 'started_at',
              width: 160,
              render: (v: string | null) => (v ? new Date(v).toLocaleString() : '-'),
            },
            {
              title: 'Status',
              dataIndex: 'status',
              width: 100,
              render: (s: string) => (
                <Tag color={RUN_STATUS_COLOR[s] || 'default'}>{s.toUpperCase()}</Tag>
              ),
            },
            {
              title: 'Probes',
              width: 150,
              render: (_: unknown, r: SandboxRun) => (
                <Space size={4}>
                  <Tag color="green">{r.passed_probes} pass</Tag>
                  {r.failed_probes > 0 && <Tag color="red">{r.failed_probes} fail</Tag>}
                  {r.skipped_probes > 0 && <Tag>{r.skipped_probes} skip</Tag>}
                </Space>
              ),
            },
            {
              title: 'Trigger',
              dataIndex: 'trigger_reason',
              width: 120,
              render: (v: string) => <Tag>{v}</Tag>,
            },
          ]}
        />
      )}
    </div>
  );
}
