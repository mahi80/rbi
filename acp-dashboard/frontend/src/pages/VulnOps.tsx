import { useState } from 'react';
import { Typography, Card, Row, Col, Statistic, Table, Tag, Button, Space, Alert, Spin, message, Tooltip } from 'antd';
import { BugOutlined, ScanOutlined, WarningOutlined, SafetyOutlined, ThunderboltOutlined, CloudDownloadOutlined, DatabaseOutlined } from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

const { Title, Text } = Typography;

const SEV_COLORS: Record<string, string> = { critical: '#dc2626', high: '#ea580c', medium: '#ca8a04', low: '#2563eb' };

interface VulnDbStats {
  exists: boolean;
  generated_at: string | null;
  sources: string[];
  total_packages: number;
  total_entries: number;
  age_hours: number | null;
  fresh: boolean;
  mcp_risk_patterns_count: number;
  typosquat_count: number;
}

export default function VulnOps() {
  const qc = useQueryClient();
  const { data: stats, isLoading } = useQuery<any>({
    queryKey: ['vulnops-stats'],
    queryFn: () => api.get('/api/vulnops/stats').then(r => r.data).catch(() => ({})),
    refetchInterval: 30000,
    retry: false,
  });

  const { data: patterns } = useQuery<any>({
    queryKey: ['vulnops-patterns'],
    queryFn: () => api.get('/api/vulnops/patterns').then(r => r.data).catch(() => ({ patterns: [] })),
    retry: false,
  });

  const { data: vulnDbStats } = useQuery<VulnDbStats>({
    queryKey: ['vuln-db-stats'],
    queryFn: () => api.get('/api/vuln/db/stats').then(r => r.data),
    refetchInterval: 60000,
    retry: false,
  });

  const triggerScan = useMutation({
    mutationFn: () => api.post('/api/vulnops/scan').then(r => r.data),
    onSuccess: (d: any) => {
      qc.invalidateQueries({ queryKey: ['vulnops-stats'] });
      message.success(`Scan complete: ${d.scanned || 0} agents, ${d.new_findings || 0} new findings`);
    },
    onError: () => message.error('Scan failed'),
  });

  const triggerRefresh = useMutation({
    mutationFn: () => api.post('/api/vuln/refresh', {}).then(r => r.data),
    onSuccess: (d: any) => {
      qc.invalidateQueries({ queryKey: ['vuln-db-stats'] });
      const s = d.stats || {};
      message.success(
        `DB refreshed: ${s.total_packages ?? '?'} packages, ` +
        `${s.total_entries ?? '?'} entries (curated +${s.curated_added ?? 0}, OSV +${s.osv_added ?? 0})`,
      );
    },
    onError: () => message.error('DB refresh failed'),
  });

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const s = stats || {};
  const agentList = s.agents || [];
  const patternList = patterns?.patterns || [];

  const agentColumns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'name', render: (v: string) => <strong>{v}</strong> },
    { title: 'Code', dataIndex: 'agent_code', key: 'code',
      render: (v: string) => v ? <Tag color="purple" style={{ fontFamily: 'monospace' }}>{v}</Tag> : '—' },
    { title: 'Critical', dataIndex: 'critical', key: 'c',
      render: (v: number) => <span style={{ color: v > 0 ? SEV_COLORS.critical : '#16a34a', fontWeight: 700 }}>{v}</span> },
    { title: 'High', dataIndex: 'high', key: 'h',
      render: (v: number) => <span style={{ color: v > 0 ? SEV_COLORS.high : undefined }}>{v}</span> },
    { title: 'Medium', dataIndex: 'medium', key: 'm', render: (v: number) => v },
    { title: 'Low', dataIndex: 'low', key: 'l', render: (v: number) => v },
    { title: 'Total', dataIndex: 'total', key: 't', render: (v: number) => <strong>{v}</strong> },
  ];

  const patternColumns = [
    { title: 'Pattern', dataIndex: 'name', key: 'name', render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
    { title: 'Severity', dataIndex: 'severity', key: 'sev',
      render: (v: string) => <Tag color={v === 'block' ? 'red' : 'orange'}>{v.toUpperCase()}</Tag> },
    { title: 'Description', dataIndex: 'description', key: 'desc' },
  ];

  return (
    <>
      <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          <ThunderboltOutlined style={{ marginRight: 8, color: '#6366f1' }} />
          VulnOps — Continuous Vulnerability Management
        </Title>
        <Space>
          <Tooltip title="Pull fresh CVE data from OSV + GitHub Advisory + curated MCP advisories into the local DB. Runs automatically every 12h; click to refresh now.">
            <Button icon={<CloudDownloadOutlined />} loading={triggerRefresh.isPending}
              onClick={() => triggerRefresh.mutate()}>
              Refresh Vuln DB
            </Button>
          </Tooltip>
          <Button type="primary" icon={<ScanOutlined />} loading={triggerScan.isPending}
            onClick={() => triggerScan.mutate()}>
            Re-Scan All Agents
          </Button>
        </Space>
      </Space>

      {vulnDbStats && vulnDbStats.exists && (
        <Alert
          type={vulnDbStats.fresh ? 'info' : 'warning'}
          style={{ marginBottom: 16 }}
          icon={<DatabaseOutlined />}
          message={
            <span>
              Vulnerability DB: <strong>{vulnDbStats.total_packages}</strong> packages ·{' '}
              <strong>{vulnDbStats.total_entries}</strong> CVE entries ·{' '}
              <strong>{vulnDbStats.mcp_risk_patterns_count}</strong> MCP risk patterns ·{' '}
              {vulnDbStats.age_hours !== null ? (
                <>age <strong>{vulnDbStats.age_hours.toFixed(1)}h</strong></>
              ) : (
                'age unknown'
              )}{' '}
              · sources: {(vulnDbStats.sources || []).join(', ')}
            </span>
          }
          description={
            !vulnDbStats.fresh
              ? "DB is older than 24 hours. Click Refresh Vuln DB to pull the latest."
              : undefined
          }
        />
      )}

      <Alert type="info" style={{ marginBottom: 16 }}
        message="Mythos-ready: Scheduled + runtime vulnerability detection across all agent repos and I/O"
        description="Code-level scanning re-runs AEGIS against a live DB on agent repos. Runtime patterns detect exploit signatures in agent inputs/outputs at wire speed. DB auto-refreshes every 12h via in-container APScheduler — zero GitHub Actions cost." />

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={4}><Card size="small"><Statistic title="Agents Scanned" value={s.total_agents_scanned || 0} prefix={<BugOutlined />} /></Card></Col>
        <Col span={4}><Card size="small"><Statistic title="Total Findings" value={s.total_findings || 0} prefix={<WarningOutlined />}
          valueStyle={s.total_findings > 0 ? { color: '#ea580c' } : undefined} /></Card></Col>
        <Col span={4}><Card size="small"><Statistic title="Critical" value={s.critical || 0}
          valueStyle={{ color: s.critical > 0 ? '#dc2626' : '#16a34a', fontWeight: 700 }} /></Card></Col>
        <Col span={4}><Card size="small"><Statistic title="High" value={s.high || 0}
          valueStyle={s.high > 0 ? { color: '#ea580c' } : undefined} /></Card></Col>
        <Col span={4}><Card size="small"><Statistic title="Agents at Risk" value={s.agents_with_critical || 0}
          valueStyle={s.agents_with_critical > 0 ? { color: '#dc2626' } : { color: '#16a34a' }} /></Card></Col>
        <Col span={4}><Card size="small"><Statistic title="Runtime Patterns" value={patternList.length} prefix={<SafetyOutlined />} /></Card></Col>
      </Row>

      {/* Severity breakdown bars */}
      {s.total_findings > 0 && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', gap: 4, height: 24, borderRadius: 8, overflow: 'hidden' }}>
            {[['critical', s.critical], ['high', s.high], ['medium', s.medium], ['low', s.low]].map(([sev, count]) => (
              count > 0 ? <div key={sev as string} style={{
                flex: count as number, background: SEV_COLORS[sev as string],
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                color: '#fff', fontSize: 11, fontWeight: 700,
              }}>{(sev as string).toUpperCase()}: {count as number}</div> : null
            ))}
          </div>
        </Card>
      )}

      <Card title="Agent Vulnerability Status" style={{ marginBottom: 16 }}>
        <Table dataSource={agentList} columns={agentColumns} rowKey="agent_code" size="small"
          pagination={false} locale={{ emptyText: 'No agents scanned yet. Click "Re-Scan All Agents" to start.' }} />
      </Card>

      <Card title={`Runtime Exploit Detection (${patternList.length} patterns)`} size="small">
        <Table dataSource={patternList} columns={patternColumns} rowKey="name" size="small"
          pagination={{ pageSize: 10 }} locale={{ emptyText: 'Loading patterns...' }} />
      </Card>
    </>
  );
}
