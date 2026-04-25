import { useMemo } from 'react';
import {
  Card, Row, Col, Statistic, Tag, Table, Typography, Space, Button, Tooltip,
  Empty, Alert,
} from 'antd';
import { FundOutlined, DownloadOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../../api/client';
import HierarchyFilterBar, { useHierarchyFilter } from '../../components/HierarchyFilterBar';

const { Title, Text } = Typography;

interface QuantRow {
  agent_id: string;
  agent_code: string;
  agent_name: string;
  bu: string;
  autonomy_tier: string;
  cyber_risk_score: number;
  max_blast_radius: number;
  bu_loss_factor_inr: number;
  sle_inr: number;
  coverage_gap: number;
  aro_per_year: number;
  ale_inr_per_year: number;
  formula: Record<string, unknown>;
  computed_at: string;
}

interface QuantResponse {
  agents: QuantRow[];
  aggregate: {
    total_agents: number;
    total_sle_inr: number;
    total_ale_inr_per_year: number;
    max_ale_inr: number;
    by_bu: Record<string, { count: number; ale_inr: number }>;
  };
  currency: string;
}

function inr(n: number): string {
  // Indian numbering: lakh / crore display.
  if (n >= 1_00_00_000) return `₹${(n / 1_00_00_000).toFixed(2)} Cr`;
  if (n >= 1_00_000) return `₹${(n / 1_00_000).toFixed(2)} L`;
  if (n >= 1000) return `₹${(n / 1000).toFixed(1)}k`;
  return `₹${n.toFixed(0)}`;
}

function useQuant(bu: string) {
  return useQuery<QuantResponse>({
    queryKey: ['cyber-risk', 'quant', bu],
    queryFn: () => api.get('/api/cyber-risk/quantification', { params: { bu } }).then((r) => r.data),
    staleTime: 60 * 1000,
  });
}

function downloadCSV(rows: QuantRow[]) {
  const headers = [
    'agent_id', 'agent_code', 'agent_name', 'bu', 'autonomy_tier',
    'cyber_risk_score', 'max_blast_radius', 'bu_loss_factor_inr',
    'sle_inr', 'coverage_gap', 'aro_per_year', 'ale_inr_per_year',
  ];
  const lines = [
    headers.join(','),
    ...rows.map((r) => headers.map((h) => {
      const v = (r as unknown as Record<string, unknown>)[h];
      const s = typeof v === 'string' ? `"${v.replace(/"/g, '""')}"` : String(v ?? '');
      return s;
    }).join(',')),
  ];
  const blob = new Blob([lines.join('\n')], { type: 'text/csv' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `cyber-risk-quantification-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function RiskQuantification() {
  const { value: hierarchy, setValue: setHierarchy } = useHierarchyFilter();
  const { data, isLoading } = useQuant(hierarchy.bu || 'all');

  const rows = data?.agents || [];
  const agg = data?.aggregate;

  const buBreakdown = useMemo(
    () => Object.entries(agg?.by_bu || {}).sort(([, a], [, b]) => b.ale_inr - a.ale_inr),
    [agg],
  );

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <FundOutlined /> Risk Quantification (₹)
          </Title>
          <Text type="secondary">
            FAIR-style annual loss exposure per agent · SLE × ARO = ALE · board-deck-ready
          </Text>
        </div>
        <Space>
          <HierarchyFilterBar value={hierarchy} onChange={setHierarchy} showClear />
          <Button
            icon={<DownloadOutlined />}
            disabled={rows.length === 0}
            onClick={() => downloadCSV(rows)}
          >
            CSV
          </Button>
        </Space>
      </Space>

      {!isLoading && rows.length === 0 && (
        <Empty description="No agents to quantify in this BU yet." />
      )}

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Agents in scope"
              value={agg?.total_agents ?? 0}
              loading={isLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Worst-case loss (SLE total)"
              value={inr(agg?.total_sle_inr ?? 0)}
              loading={isLoading}
            />
            <Text type="secondary" style={{ fontSize: 11 }}>
              if every agent fired its worst-case event
            </Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="ALE (annual)"
              value={inr(agg?.total_ale_inr_per_year ?? 0)}
              loading={isLoading}
              valueStyle={{ color: '#dc2626' }}
            />
            <Text type="secondary" style={{ fontSize: 11 }}>
              probability-weighted yearly loss across the portfolio
            </Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="Worst single agent (ALE)"
              value={inr(agg?.max_ale_inr ?? 0)}
              loading={isLoading}
              valueStyle={{ color: '#ea580c' }}
            />
          </Card>
        </Col>
      </Row>

      {buBreakdown.length > 0 && (
        <Card title="ALE by BU" size="small" style={{ marginBottom: 16 }}>
          <Space wrap size={12}>
            {buBreakdown.map(([bu, v]) => (
              <Card key={bu} size="small" bodyStyle={{ padding: '8px 12px' }}>
                <Text strong>{bu}</Text>
                <div>
                  <Text type="secondary" style={{ fontSize: 11 }}>{v.count} agents</Text>
                  <Tag color="red" style={{ marginLeft: 8 }}>{inr(v.ale_inr)}</Tag>
                </div>
              </Card>
            ))}
          </Space>
        </Card>
      )}

      <Card loading={isLoading}>
        <Alert
          type="info"
          showIcon
          message="How to read this table"
          description={
            <span>
              <b>SLE</b> = single-event loss (max blast radius × BU factor).
              <b> ARO</b> = annualised rate of occurrence (cyber risk score × baseline × coverage gap).
              <b> ALE</b> = SLE × ARO. The numbers are rule-of-thumb FAIR estimates intended to give a
              defensible CRO/board figure, not actuarial precision. Hover any cell for the inputs.
            </span>
          }
          style={{ marginBottom: 12 }}
        />
        <Table<QuantRow>
          dataSource={rows}
          rowKey="agent_id"
          pagination={{ pageSize: 25 }}
          size="small"
          summary={() => agg ? (
            <Table.Summary.Row style={{ background: '#f8fafc', fontWeight: 700 }}>
              <Table.Summary.Cell index={0} colSpan={4}>Portfolio total</Table.Summary.Cell>
              <Table.Summary.Cell index={4}>—</Table.Summary.Cell>
              <Table.Summary.Cell index={5}>—</Table.Summary.Cell>
              <Table.Summary.Cell index={6}>{inr(agg.total_sle_inr)}</Table.Summary.Cell>
              <Table.Summary.Cell index={7}>—</Table.Summary.Cell>
              <Table.Summary.Cell index={8} align="right">{inr(agg.total_ale_inr_per_year)}</Table.Summary.Cell>
            </Table.Summary.Row>
          ) : null}
          columns={[
            {
              title: 'Agent',
              key: 'agent',
              render: (_, r) => (
                <Space direction="vertical" size={0}>
                  <Text strong>{r.agent_name}</Text>
                  {r.agent_code && <Text type="secondary" style={{ fontSize: 11 }}>{r.agent_code}</Text>}
                </Space>
              ),
            },
            { title: 'BU', dataIndex: 'bu', width: 130 },
            {
              title: 'Tier',
              dataIndex: 'autonomy_tier',
              width: 80,
              render: (t) => <Tag>{t}</Tag>,
            },
            {
              title: 'Score',
              dataIndex: 'cyber_risk_score',
              width: 70,
              sorter: (a, b) => a.cyber_risk_score - b.cyber_risk_score,
            },
            {
              title: 'Blast',
              dataIndex: 'max_blast_radius',
              width: 60,
              render: (b) => <Tag color={b >= 4 ? 'red' : b === 3 ? 'orange' : 'default'}>{b}</Tag>,
            },
            {
              title: <Tooltip title="Coverage gap = fraction of governance NOT enabled (floor 0.2)">Cov. gap</Tooltip>,
              dataIndex: 'coverage_gap',
              width: 90,
              render: (g) => (g * 100).toFixed(0) + '%',
            },
            {
              title: 'SLE',
              dataIndex: 'sle_inr',
              width: 110,
              render: (v) => inr(v),
            },
            {
              title: <Tooltip title="Annualised rate of occurrence">ARO</Tooltip>,
              dataIndex: 'aro_per_year',
              width: 90,
              render: (v) => v.toFixed(3),
            },
            {
              title: <Text strong style={{ color: '#dc2626' }}>ALE / yr</Text>,
              dataIndex: 'ale_inr_per_year',
              width: 130,
              align: 'right',
              sorter: (a, b) => a.ale_inr_per_year - b.ale_inr_per_year,
              defaultSortOrder: 'descend',
              render: (v) => <Text strong style={{ color: '#dc2626' }}>{inr(v)}</Text>,
            },
          ]}
        />
      </Card>
    </div>
  );
}
