/**
 * ByVendor — per-LLM-provider risk dashboard (Day 3 of FM Sitharaman work stream).
 *
 * Pivots existing data on `agent.framework` so a bank board can see
 * "how exposed are we to Anthropic specifically?" on one screen. Direct
 * response to the FM's framing about Claude Mythos — banks need to see
 * per-vendor exposure, not just per-agent.
 *
 * Reads from GET /api/cyber-risk/by-vendor.
 */
import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Alert,
  Card,
  Col,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import {
  ApiOutlined,
  ReloadOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../../api/client';
import HierarchyFilterBar, { useHierarchyFilter } from '../../components/HierarchyFilterBar';

const { Title, Text } = Typography;

interface VendorRow {
  vendor: string;
  agent_count: number;
  scored_count: number;
  avg_cyber_risk_score: number | null;
  max_cyber_risk_score: number | null;
  agents_high_risk: number;
  agents_paused: number;
  open_threat_alerts: number;
  eu_high_risk_count: number;
  agents_by_tier: Record<string, number>;
}

interface VendorAggregate {
  total_vendors: number;
  total_agents: number;
  vendor_with_highest_risk: string | null;
  any_high_risk_open_alerts: boolean;
  weighted_avg_score: number | null;
}

interface VendorResponse {
  vendors: VendorRow[];
  aggregate: VendorAggregate;
}


function bandColor(score: number | null): string {
  if (score === null) return '#9096ab';
  if (score >= 81) return '#dc2626';
  if (score >= 61) return '#ea580c';
  if (score >= 31) return '#eab308';
  return '#16a34a';
}

function bandLabel(score: number | null): string {
  if (score === null) return 'unscored';
  if (score >= 81) return 'CRITICAL';
  if (score >= 61) return 'HIGH';
  if (score >= 31) return 'MEDIUM';
  return 'LOW';
}

// Display labels for common framework slugs (lower-cased keys).
const VENDOR_DISPLAY: Record<string, string> = {
  anthropic: 'Anthropic (Claude)',
  openai: 'OpenAI',
  bedrock: 'AWS Bedrock',
  azure: 'Azure AI',
  langgraph: 'LangGraph',
  langchain: 'LangChain',
  crewai: 'CrewAI',
  databricks: 'Databricks',
  copilot: 'Microsoft Copilot Studio',
  mcp: 'MCP',
  a2a: 'A2A',
  custom: 'Custom',
  unknown: 'Unknown / Not declared',
};


export default function ByVendor() {
  const navigate = useNavigate();
  const { value: hierarchy, setValue: setHierarchy } = useHierarchyFilter();
  const [refreshTick, setRefreshTick] = useState(0);

  const { data, isLoading, refetch } = useQuery<VendorResponse>({
    queryKey: ['cyber-risk-by-vendor', hierarchy.bu, refreshTick],
    queryFn: () =>
      api
        .get<VendorResponse>(
          `/api/cyber-risk/by-vendor?bu=${encodeURIComponent(hierarchy.bu || 'all')}`,
        )
        .then((r) => r.data),
    staleTime: 60_000,
  });

  const vendors = data?.vendors || [];
  const aggregate = data?.aggregate;

  const columns = useMemo(
    () => [
      {
        title: 'Vendor',
        dataIndex: 'vendor',
        key: 'vendor',
        render: (vendor: string, row: VendorRow) => (
          <Space direction="vertical" size={0}>
            <Text strong style={{ fontSize: 14 }}>
              {VENDOR_DISPLAY[vendor] || vendor}
            </Text>
            <Text type="secondary" style={{ fontSize: 11 }}>
              <ApiOutlined /> {row.agent_count} agent{row.agent_count !== 1 ? 's' : ''}
            </Text>
          </Space>
        ),
      },
      {
        title: 'Avg score',
        dataIndex: 'avg_cyber_risk_score',
        key: 'avg',
        align: 'center' as const,
        render: (avg: number | null) => (
          <Tag color={bandColor(avg)} style={{ fontWeight: 600, fontSize: 12 }}>
            {avg === null ? '—' : `${avg.toFixed(1)} · ${bandLabel(avg)}`}
          </Tag>
        ),
      },
      {
        title: 'Max',
        dataIndex: 'max_cyber_risk_score',
        key: 'max',
        align: 'center' as const,
        width: 80,
        render: (max: number | null) => (
          <Text style={{ color: bandColor(max), fontWeight: 600 }}>
            {max === null ? '—' : max}
          </Text>
        ),
      },
      {
        title: 'High-risk',
        dataIndex: 'agents_high_risk',
        key: 'high',
        align: 'center' as const,
        width: 90,
        render: (count: number, row: VendorRow) => (
          <Tooltip title="Agents with cyber risk score ≥ 70 (banking-grade ceiling)">
            <Tag color={count > 0 ? 'red' : 'default'} style={{ margin: 0 }}>
              {count}/{row.agent_count}
            </Tag>
          </Tooltip>
        ),
      },
      {
        title: 'Paused',
        dataIndex: 'agents_paused',
        key: 'paused',
        align: 'center' as const,
        width: 80,
        render: (count: number) => (
          <Tag color={count > 0 ? 'orange' : 'default'} style={{ margin: 0 }}>
            {count}
          </Tag>
        ),
      },
      {
        title: 'Open alerts',
        dataIndex: 'open_threat_alerts',
        key: 'alerts',
        align: 'center' as const,
        width: 100,
        render: (count: number) => (
          <Tooltip title="Unacknowledged HIGH/CRITICAL Mascot alerts on this vendor's agents">
            <Tag
              color={count > 0 ? 'red' : 'default'}
              icon={count > 0 ? <WarningOutlined /> : null}
              style={{ margin: 0 }}
            >
              {count}
            </Tag>
          </Tooltip>
        ),
      },
      {
        title: 'EU high-risk',
        dataIndex: 'eu_high_risk_count',
        key: 'eu',
        align: 'center' as const,
        width: 110,
        render: (count: number) => (
          <Tooltip title="Agents classified as EU AI Act Annex III high-risk on this vendor">
            <Tag color={count > 0 ? 'gold' : 'default'} style={{ margin: 0 }}>
              {count}
            </Tag>
          </Tooltip>
        ),
      },
    ],
    [],
  );

  const handleRefresh = () => {
    setRefreshTick((t) => t + 1);
    refetch();
  };

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <ApiOutlined /> Per-Vendor Risk
          </Title>
          <Text type="secondary">
            How exposed are we to each LLM provider? Pivots fleet data by{' '}
            <code>agent.framework</code>. Day 3 of the FM Sitharaman / Claude Mythos
            work stream — answers "how exposed are we to Anthropic specifically?" on
            one screen.
          </Text>
        </div>
        <span
          style={{ cursor: 'pointer', color: '#6366f1' }}
          onClick={handleRefresh}
          role="button"
        >
          <ReloadOutlined /> Refresh
        </span>
      </Space>

      <HierarchyFilterBar value={hierarchy} onChange={setHierarchy} />

      {/* Aggregate roll-up */}
      <Row gutter={16} style={{ marginTop: 16, marginBottom: 16 }}>
        <Col xs={24} sm={12} md={6}>
          <Card size="small">
            <Statistic
              title="Vendors in fleet"
              value={aggregate?.total_vendors ?? '—'}
              prefix={<ApiOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card size="small">
            <Statistic
              title="Total agents"
              value={aggregate?.total_agents ?? '—'}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card size="small">
            <Statistic
              title="Weighted avg score"
              value={
                aggregate?.weighted_avg_score === null ||
                aggregate?.weighted_avg_score === undefined
                  ? '—'
                  : aggregate.weighted_avg_score.toFixed(1)
              }
              valueStyle={{
                color: bandColor(aggregate?.weighted_avg_score ?? null),
              }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card size="small">
            <Statistic
              title="Highest-risk vendor"
              value={
                aggregate?.vendor_with_highest_risk
                  ? VENDOR_DISPLAY[aggregate.vendor_with_highest_risk] ||
                    aggregate.vendor_with_highest_risk
                  : '—'
              }
            />
          </Card>
        </Col>
      </Row>

      {aggregate?.any_high_risk_open_alerts && (
        <Alert
          type="error"
          showIcon
          icon={<WarningOutlined />}
          message="Open HIGH/CRITICAL alerts on at least one vendor's agents"
          description="Visit /cyber-risk/threat-detections to triage. Until cleared, the affected agents are at elevated risk."
          style={{ marginBottom: 16 }}
        />
      )}

      <Card title="Per-vendor breakdown" size="small">
        <Table<VendorRow>
          dataSource={vendors}
          columns={columns}
          rowKey="vendor"
          loading={isLoading}
          pagination={false}
          size="small"
        />
      </Card>

      <Card title="What this view answers" size="small" style={{ marginTop: 16 }}>
        <ul style={{ marginBottom: 0, paddingLeft: 20, lineHeight: 1.8 }}>
          <li>
            <b>FM Sitharaman / Claude Mythos question</b>: <i>"how exposed are we
            to Anthropic specifically?"</i> — see the Anthropic row's avg score +
            high-risk count + open alerts.
          </li>
          <li>
            <b>Vendor disclosure response</b>: when a provider discloses a vuln,
            this page answers <i>"which subset of our fleet is affected?"</i>{' '}
            in seconds. Combine with the threat-impact scanner (auto-fires
            hourly) for the per-agent matches.
          </li>
          <li>
            <b>Multi-vendor diversification</b>: if one vendor concentrates &gt;70%
            of your high-risk agents, that's a concentration risk — board talking point.
          </li>
          <li>
            <b>EU AI Act overlay</b>: see how many Annex III high-risk agents
            sit on each provider, so the EU AI Act conformity-pack workflow can
            be planned by vendor.
          </li>
        </ul>
      </Card>
    </div>
  );
}
