import { useState, useMemo } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Select, Spin, Alert, Empty } from 'antd';
import {
  LineChartOutlined,
  WarningOutlined,
  ReloadOutlined,
  DashboardOutlined,
} from '@ant-design/icons';
import { useDrift } from '../api/hooks/useDrift';
import { useAgents } from '../api/hooks/useAgents';
import type { DriftSnapshot } from '../types';

export default function DriftMonitor() {
  const [agentFilter, setAgentFilter] = useState<string | undefined>(undefined);
  const { data: agentData } = useAgents();
  const { data, isLoading } = useDrift(agentFilter);

  const snapshots = data?.snapshots || [];
  const needsRetraining = data?.needs_retraining_count || 0;
  const totalAlerts = data?.total_alerts || 0;
  const avgAccuracy = snapshots.length > 0
    ? snapshots.reduce((s, d) => s + (d.accuracy || 0), 0) / snapshots.length
    : 0;

  const snapshotColumns = [
    { title: 'Agent ID', dataIndex: 'agent_id', key: 'agent', render: (n: string) => <strong>{n?.replace(/^agent_/, '').slice(0, 20)}</strong> },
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

  const alertRows = useMemo(() => {
    const rows: Array<{ key: string; agent_id: string; alert: string; created_at: string }> = [];
    snapshots.forEach((s, i) => {
      (s.alerts || []).forEach((alert, j) => {
        rows.push({ key: `${i}-${j}`, agent_id: s.agent_id, alert, created_at: s.created_at });
      });
    });
    return rows;
  }, [snapshots]);

  const alertColumns = [
    { title: 'Agent ID', dataIndex: 'agent_id', key: 'agent' },
    { title: 'Alert', dataIndex: 'alert', key: 'alert' },
    { title: 'Time', dataIndex: 'created_at', key: 'time',
      render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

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

      {/* Trend summary — simple bar indicators instead of chart library */}
      <Card title="Accuracy & Override Rate" style={{ marginBottom: 16 }}>
        {snapshots.length > 0 ? (
          <Table
            dataSource={[...snapshots].reverse().slice(0, 20)}
            rowKey={(r, i) => `trend-${i}`}
            size="small"
            pagination={false}
            columns={[
              { title: 'Agent', dataIndex: 'agent_id', render: (v: string) => v?.replace(/^agent_/, '').slice(0, 16) },
              { title: 'Accuracy', dataIndex: 'accuracy', render: (v: number) => {
                const pct = Math.round((v || 0) * 100);
                return (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ width: 100, height: 8, background: '#f0f0f0', borderRadius: 4, overflow: 'hidden' }}>
                      <div style={{ width: `${pct}%`, height: '100%', background: pct >= 80 ? '#389e0d' : pct >= 50 ? '#d48806' : '#cf1322', borderRadius: 4 }} />
                    </div>
                    <span style={{ fontSize: 12, color: pct >= 80 ? '#389e0d' : '#cf1322' }}>{pct}%</span>
                  </div>
                );
              }},
              { title: 'Override', dataIndex: 'override_rate', render: (v: number) => {
                const pct = Math.round((v || 0) * 100);
                return (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ width: 100, height: 8, background: '#f0f0f0', borderRadius: 4, overflow: 'hidden' }}>
                      <div style={{ width: `${Math.min(pct, 100)}%`, height: '100%', background: pct > 20 ? '#cf1322' : '#389e0d', borderRadius: 4 }} />
                    </div>
                    <span style={{ fontSize: 12 }}>{pct}%</span>
                  </div>
                );
              }},
              { title: 'Retrain', dataIndex: 'needs_retraining', render: (v: boolean) => v ? <Tag color="red">YES</Tag> : <Tag color="green">No</Tag> },
              { title: 'Time', dataIndex: 'created_at', render: (t: string) => t ? new Date(t).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '-' },
            ]}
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
