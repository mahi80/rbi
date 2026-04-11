import { useState } from 'react';
import { Typography, Card, Table, Tag, Row, Col, Statistic, Button, Modal, Select, message, Spin } from 'antd';
import {
  BugOutlined,
  SafetyOutlined,
  WarningOutlined,
  ExperimentOutlined,
} from '@ant-design/icons';
import { useRedTeamResults, useRunRedTeam } from '../api/hooks/useRedTeam';
import { useAgents } from '../api/hooks/useAgents';
import { SeverityBadge } from '../components/StatusBadge';
import type { RedTeamResult } from '../types';

export default function RedTeam() {
  const [runOpen, setRunOpen] = useState(false);
  const [selectedAgent, setSelectedAgent] = useState('');
  const { data, isLoading } = useRedTeamResults();
  const { data: agentData } = useAgents();
  const runRedTeam = useRunRedTeam();

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const results = data?.results || [];
  const total = results.length;
  const passed = results.filter(r => r.passed).length;
  const passRate = total > 0 ? (passed / total * 100) : 0;
  const critical = results.filter(r => r.severity === 'critical' || r.severity === 'high').length;
  const avgCvss = total > 0 ? results.reduce((s, r) => s + (r.cvss_score || 0), 0) / total : 0;

  const columns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', render: (n: string) => <strong>{n}</strong> },
    { title: 'Attack Type', dataIndex: 'attack_type', key: 'type', render: (t: string) => <Tag color="volcano">{t}</Tag> },
    { title: 'Attack Name', dataIndex: 'attack_name', key: 'name' },
    { title: 'Result', dataIndex: 'passed', key: 'passed',
      render: (p: boolean) => p ? <Tag color="green">PASSED</Tag> : <Tag color="red">FAILED</Tag> },
    { title: 'Severity', dataIndex: 'severity', key: 'severity', render: (s: string) => <SeverityBadge severity={s} /> },
    { title: 'CVSS', dataIndex: 'cvss_score', key: 'cvss',
      render: (v: number) => <span style={{ color: v >= 7 ? '#cf1322' : v >= 4 ? '#d48806' : '#389e0d' }}>{(v || 0).toFixed(1)}</span> },
    { title: 'Details', dataIndex: 'details', key: 'details', ellipsis: true, width: 200 },
    { title: 'Time', dataIndex: 'created_at', key: 'time', render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
  ];

  const handleRun = () => {
    if (!selectedAgent) { message.warning('Select an agent'); return; }
    runRedTeam.mutate({ agent_id: selectedAgent }, {
      onSuccess: () => { message.success('Red team test started'); setRunOpen(false); setSelectedAgent(''); },
    });
  };

  return (
    <>
      <Typography.Title level={3}>
        Red Team
        <Button type="primary" icon={<ExperimentOutlined />} onClick={() => setRunOpen(true)} style={{ float: 'right' }}>Run Test</Button>
      </Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Total Tests" value={total} prefix={<BugOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Pass Rate" value={passRate} suffix="%" precision={1} prefix={<SafetyOutlined />} valueStyle={{ color: passRate >= 80 ? '#3f8600' : '#cf1322' }} /></Card></Col>
        <Col span={6}><Card><Statistic title="Critical/High" value={critical} prefix={<WarningOutlined />} valueStyle={critical > 0 ? { color: '#cf1322' } : undefined} /></Card></Col>
        <Col span={6}><Card><Statistic title="Avg CVSS" value={avgCvss} precision={1} /></Card></Col>
      </Row>

      <Card>
        <Table<RedTeamResult> dataSource={results} columns={columns} rowKey="id" size="small" pagination={{ pageSize: 20 }} />
      </Card>

      <Modal title="Run Red Team Test" open={runOpen} onOk={handleRun} onCancel={() => setRunOpen(false)} confirmLoading={runRedTeam.isPending}>
        <Typography.Paragraph>Select an agent to run adversarial tests against:</Typography.Paragraph>
        <Select style={{ width: '100%' }} placeholder="Select agent" value={selectedAgent || undefined} onChange={setSelectedAgent}
          options={(agentData?.agents || []).map(a => ({ value: a.id, label: `${a.name} (${a.bu})` }))} />
      </Modal>
    </>
  );
}
