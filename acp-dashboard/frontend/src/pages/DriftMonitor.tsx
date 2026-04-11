import { useState, useMemo } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Select, Spin, Alert, Empty } from 'antd';
import {
  LineChartOutlined,
  WarningOutlined,
  ReloadOutlined,
  DashboardOutlined,
} from '@ant-design/icons';
import { Line } from '@ant-design/charts';
import { useDrift } from '../api/hooks/useDrift';
import { useAgents } from '../api/hooks/useAgents';
import type { DriftSnapshot } from '../types';

export default function DriftMonitor() {
  const [agentFilter, setAgentFilter] = useState<string | undefined>(undefined);
  const { data: agentData } = useAgents();
  const { data, isLoading } = useDrift(agentFilter);

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const snapshots = data?.snapshots || [];
  const needsRetraining = data?.needs_retraining_count || 0;
  const totalAlerts = data?.total_alerts || 0;
  const avgAccuracy = snapshots.length > 0
    ? snapshots.reduce((s, d) => s + (d.accuracy || 0), 0) / snapshots.length
    : 0;

  // Chart data: reverse to chronological order, format for @ant-design/charts
  const chartData = useMemo(() => {
    const sorted = [...snapshots].reverse();
    const rows: Array<{ time: string; value: number; metric: string; agent: string }> = [];
    for (const s of sorted) {
      const time = s.created_at ? new Date(s.created_at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
      const agent = s.agent_id?.replace(/^agent_/, '').slice(0, 16) || 'unknown';
      rows.push({ time, value: Math.round((s.accuracy || 0) * 100), metric: 'Accuracy %', agent });
      rows.push({ time, value: Math.round((s.override_rate || 0) * 100), metric: 'Override Rate %', agent });
    }
    return rows;
  }, [snapshots]);

  // Flatten alerts
  const alertRows = useMemo(() => {
    const rows: Array<{ key: string; agent_id: string; alert: string; created_at: string }> = [];
    snapshots.forEach((s, i) => {
      (s.alerts || []).forEach((alert, j) => {
        rows.push({ key: `${i}-${j}`, agent_id: s.agent_id, alert, created_at: s.created_at });
      });
    });
    return rows;
  }, [snapshots]);

  const snapshotColumns = [
    { title: 'Agent ID', dataIndex: 'agent_id', key: 'agent', render: (n: string) => <strong>{n}</strong> },
    { title: 'Accuracy', dataIndex: 'accuracy', key: 'accuracy',
      render: (v: number) => <span style={{ color: v >= 0.8 ? '#389e0d' : v >= 0.5 ? '#d48806' : '#cf1322' }}>{((v || 0) * 100).toFixed(1)}%</span> },
    { title: 'Override Rate', dataIndex: 'override_rate', key: 'override',
      render: (v: number) => `${((v || 0) * 100).toFixed(1)}%` },
    { title: 'Needs Retraining', dataIndex: 'needs_retraining', key: 'retrain',
      render: (v: boolean) => v ? <Tag color="red">YES</Tag> : <Tag color="green">No</Tag> },
    { title: 'Alerts', dataIndex: 'alerts', key: 'alerts',
      render: (a: string[]) => a?.length > 0 ? <Tag color="orange">{a.length}</Tag> : 0 },
    { title: 'Time', dataIndex: 'created_at', key: 'time',
      render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  const alertColumns = [
    { title: 'Agent ID', dataIndex: 'agent_id', key: 'agent' },
    { title: 'Alert', dataIndex: 'alert', key: 'alert' },
    { title: 'Time', dataIndex: 'created_at', key: 'time',
      render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  return (
    <>
      <Typography.Title level={3}>
        Drift Monitor
        <Select
          style={{ float: 'right', width: 250 }}
          placeholder="Filter by agent"
          allowClear
          value={agentFilter}
          onChange={setAgentFilter}
          options={(agentData?.agents || []).map(a => ({ value: a.id, label: a.name }))}
        />
      </Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Snapshots" value={snapshots.length} prefix={<LineChartOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Needs Retraining" value={needsRetraining} prefix={<ReloadOutlined />} valueStyle={needsRetraining > 0 ? { color: '#cf1322' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="Total Alerts" value={totalAlerts} prefix={<WarningOutlined />} valueStyle={totalAlerts > 0 ? { color: '#d48806' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="Avg Accuracy" value={avgAccuracy * 100} suffix="%" precision={1} prefix={<DashboardOutlined />} valueStyle={{ color: avgAccuracy >= 0.8 ? '#389e0d' : '#cf1322' }} /></Card></Col>
      </Row>

      {needsRetraining > 0 && (
        <Alert type="warning" message={`${needsRetraining} agent(s) flagged for retraining`} showIcon style={{ marginBottom: 16 }} />
      )}

      {/* Trend Charts */}
      <Card title="Accuracy & Override Rate Trends" style={{ marginBottom: 16 }}>
        {chartData.length > 0 ? (
          <Line
            data={chartData}
            xField="time"
            yField="value"
            colorField="metric"
            height={300}
            smooth
            point={{ size: 3 }}
            yAxis={{ label: { formatter: (v: string) => `${v}%` }, min: 0, max: 100 }}
            color={['#389e0d', '#cf1322']}
            legend={{ position: 'top' }}
            tooltip={{ formatter: (datum: Record<string, unknown>) => ({ name: String(datum.metric || ''), value: `${datum.value ?? 0}%` }) }}
          />
        ) : (
          <Empty description="No drift data yet" />
        )}
      </Card>

      <Card title="Drift Snapshots" style={{ marginBottom: 16 }}>
        <Table<DriftSnapshot>
          dataSource={snapshots}
          columns={snapshotColumns}
          rowKey={(r, i) => `${r.agent_id}-${i}`}
          size="small"
          pagination={{ pageSize: 20 }}
        />
      </Card>

      {alertRows.length > 0 && (
        <Card title="Active Alerts">
          <Table
            dataSource={alertRows}
            columns={alertColumns}
            rowKey="key"
            size="small"
            pagination={{ pageSize: 10 }}
          />
        </Card>
      )}
    </>
  );
}
