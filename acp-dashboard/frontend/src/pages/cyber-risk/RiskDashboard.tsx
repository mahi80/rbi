import { useMemo, useState } from 'react';
import { Card, Row, Col, Statistic, Tag, Table, Tooltip, Space, Typography, Alert, Button } from 'antd';
import {
  RadarChartOutlined, FireOutlined, ThunderboltOutlined,
  ReloadOutlined, ArrowUpOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import HierarchyFilterBar, { useHierarchyFilter } from '../../components/HierarchyFilterBar';
import { useCyberRiskList, type CyberRiskListRow, recomputeCyberRisk } from '../../api/hooks/useCyberRisk';
import RiskScoreBreakdown from './RiskScoreBreakdown';

const { Title, Text } = Typography;

function bandColor(score: number): string {
  if (score >= 81) return '#dc2626';
  if (score >= 61) return '#ea580c';
  if (score >= 31) return '#eab308';
  return '#16a34a';
}

function bandLabel(score: number): string {
  if (score >= 81) return 'CRITICAL';
  if (score >= 61) return 'HIGH';
  if (score >= 31) return 'MEDIUM';
  return 'LOW';
}

export default function RiskDashboard() {
  const navigate = useNavigate();
  const { value: hierarchy, setValue: setHierarchy } = useHierarchyFilter();
  const [recomputing, setRecomputing] = useState<string | null>(null);

  const { data, isLoading, refetch } = useCyberRiskList({
    bu: hierarchy.bu || 'all',
    process_name: hierarchy.process || 'all',
    agent_id: hierarchy.agent_id || 'all',
  });

  // WS event ``cyber_risk_changed`` is wired to invalidate ['cyber-risk']
  // in useWSInvalidation (mounted globally in DashboardLayout) — no
  // per-page subscription needed.

  const agents = data?.agents || [];
  const aggregate = data?.aggregate;
  const top10 = useMemo(() => agents.slice(0, 10), [agents]);

  const handleRecompute = async (agentId: string) => {
    setRecomputing(agentId);
    try {
      await recomputeCyberRisk(agentId);
      await refetch();
    } finally {
      setRecomputing(null);
    }
  };

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <RadarChartOutlined /> Cyber Risk Score
          </Title>
          <Text type="secondary">
            Real-time 0–100 score per agent · blended from 8 runtime signals · recomputed every 5 min
          </Text>
        </div>
        <HierarchyFilterBar value={hierarchy} onChange={setHierarchy} />
      </Space>

      {/* Aggregate cards */}
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Agents scored"
              value={aggregate?.count ?? 0}
              loading={isLoading}
              prefix={<ThunderboltOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Average score"
              value={aggregate?.avg ?? 0}
              precision={1}
              suffix="/ 100"
              loading={isLoading}
              valueStyle={{ color: bandColor(aggregate?.avg ?? 0) }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Worst agent"
              value={aggregate?.max ?? 0}
              suffix="/ 100"
              loading={isLoading}
              valueStyle={{ color: bandColor(aggregate?.max ?? 0) }}
              prefix={<ArrowUpOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Critical / High"
              value={(aggregate?.critical ?? 0) + (aggregate?.high ?? 0)}
              loading={isLoading}
              valueStyle={{ color: '#dc2626' }}
              prefix={<FireOutlined />}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {aggregate?.critical ?? 0} critical · {aggregate?.high ?? 0} high
            </Text>
          </Card>
        </Col>
      </Row>

      {agents.length === 0 && !isLoading && (
        <Alert
          type="info"
          showIcon
          message="No risk scores yet"
          description="Scores populate after the first scheduler tick (~5 min after dashboard boot). Recompute manually from any agent's drawer to see a score sooner."
          style={{ marginBottom: 16 }}
        />
      )}

      {/* Heatmap */}
      <Card title="Agent heatmap" style={{ marginBottom: 16 }} loading={isLoading}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {agents.map((a) => (
            <Tooltip
              key={a.agent_id}
              title={
                <div>
                  <strong>{a.agent_name}</strong>{a.agent_code ? ` (${a.agent_code})` : ''}
                  <div>BU: {a.bu || '—'}</div>
                  <div>Tier: {a.autonomy_tier}</div>
                  <div>Score: <strong>{a.score}</strong> ({a.tier})</div>
                  <div style={{ marginTop: 4, opacity: 0.8 }}>Click to open agent drawer</div>
                </div>
              }
            >
              <div
                onClick={() => navigate(`/agents?focus=${a.agent_id}`)}
                style={{
                  width: 64,
                  height: 64,
                  background: bandColor(a.score),
                  borderRadius: 6,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  cursor: 'pointer',
                  color: 'white',
                  fontWeight: 700,
                  fontSize: 18,
                  boxShadow: '0 1px 2px rgba(0,0,0,0.1)',
                }}
              >
                {a.score}
              </div>
            </Tooltip>
          ))}
        </div>
        <div style={{ marginTop: 12, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          {(['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const).map((label) => {
            const sample = label === 'LOW' ? 15 : label === 'MEDIUM' ? 45 : label === 'HIGH' ? 70 : 90;
            return (
              <Space key={label} size={4}>
                <span style={{ width: 12, height: 12, background: bandColor(sample), display: 'inline-block', borderRadius: 2 }} />
                <Text type="secondary" style={{ fontSize: 12 }}>{label}</Text>
              </Space>
            );
          })}
        </div>
      </Card>

      {/* Top-10 leaderboard */}
      <Card title="Top-10 highest-risk agents" loading={isLoading}>
        <Table<CyberRiskListRow>
          dataSource={top10}
          rowKey="agent_id"
          pagination={false}
          size="small"
          expandable={{
            expandedRowRender: (row) => (
              <RiskScoreBreakdown
                breakdown={{
                  agent_id: row.agent_id,
                  agent_name: row.agent_name,
                  agent_code: row.agent_code,
                  bu: row.bu,
                  score: row.score,
                  tier: row.tier,
                  baseline: false,
                  components: row.components,
                  computed_at: row.updated_at || '',
                  raw_computed: row.score,
                  audit_count_24h: 0,
                }}
                compact
              />
            ),
          }}
          columns={[
            {
              title: 'Agent',
              dataIndex: 'agent_name',
              render: (_, row) => (
                <Space direction="vertical" size={0}>
                  <Text strong>{row.agent_name}</Text>
                  {row.agent_code && <Text type="secondary" style={{ fontSize: 11 }}>{row.agent_code}</Text>}
                </Space>
              ),
            },
            { title: 'BU', dataIndex: 'bu', width: 140 },
            {
              title: 'Tier',
              dataIndex: 'autonomy_tier',
              width: 90,
              render: (t) => <Tag>{t}</Tag>,
            },
            {
              title: 'Score',
              dataIndex: 'score',
              width: 110,
              sorter: (a, b) => a.score - b.score,
              defaultSortOrder: 'descend',
              render: (s) => (
                <Tag color={bandColor(s)} style={{ fontWeight: 700, fontSize: 13, padding: '2px 10px' }}>
                  {s} · {bandLabel(s)}
                </Tag>
              ),
            },
            {
              title: 'Updated',
              dataIndex: 'updated_at',
              width: 180,
              render: (u: string | null) => (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {u ? new Date(u).toLocaleString() : '—'}
                </Text>
              ),
            },
            {
              title: '',
              key: 'actions',
              width: 110,
              render: (_, row) => (
                <Button
                  size="small"
                  icon={<ReloadOutlined />}
                  loading={recomputing === row.agent_id}
                  onClick={() => handleRecompute(row.agent_id)}
                >
                  Recompute
                </Button>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
