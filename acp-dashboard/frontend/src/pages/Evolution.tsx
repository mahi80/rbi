import { useState } from 'react';
import { Typography, Card, Table, Tag, Button, Row, Col, Statistic, Drawer, Descriptions, Modal, InputNumber, message, Spin } from 'antd';
import { ThunderboltOutlined, CheckCircleOutlined, ExperimentOutlined, SafetyCertificateOutlined, RocketOutlined } from '@ant-design/icons';
import { useEvolutionRuns, useEvolutionRunDetail, useTriggerEvolution, usePromoteEvolution, EvolutionRun, EvolutionVariant } from '../api/hooks/useEvolution';

function tryParseJSON(str: string): string {
  try { return JSON.stringify(JSON.parse(str), null, 2); }
  catch { return str; }
}

export default function Evolution() {
  const [selectedRunId, setSelectedRunId] = useState('');
  const [triggerModal, setTriggerModal] = useState(false);
  const [triggerAgent, setTriggerAgent] = useState('');
  const [popSize, setPopSize] = useState(10);
  const [generations, setGenerations] = useState(20);

  const { data, isLoading } = useEvolutionRuns();
  const { data: detail } = useEvolutionRunDetail(selectedRunId);
  const triggerMutation = useTriggerEvolution();
  const promoteMutation = usePromoteEvolution();

  const runs = data?.runs || [];
  const totalRuns = runs.length;
  const completedRuns = runs.filter(r => r.status === 'completed').length;
  const bestOverall = runs.length ? Math.max(...runs.map(r => r.best_fitness)) : 0;
  const totalVariants = runs.reduce((s, r) => s + r.variants_evaluated, 0);

  const handleTrigger = () => {
    if (!triggerAgent) { message.warning('Enter agent ID'); return; }
    triggerMutation.mutate(
      { agentId: triggerAgent, config: { population_size: popSize, generations } },
      { onSuccess: () => { message.success('Evolution started'); setTriggerModal(false); } }
    );
  };

  const handlePromote = (runId: string) => {
    Modal.confirm({
      title: 'Promote Best Variant?',
      content: 'This will update the agent config with the evolved values. The current config will be replaced.',
      onOk: () => promoteMutation.mutate(runId, { onSuccess: () => message.success('Variant promoted') }),
    });
  };

  const runColumns = [
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', width: 150, ellipsis: true },
    { title: 'Trigger', dataIndex: 'trigger', key: 'trigger', width: 90,
      render: (t: string) => <Tag color={t === 'drift' ? 'orange' : t === 'scheduled' ? 'blue' : 'default'}>{t}</Tag> },
    { title: 'Status', dataIndex: 'status', key: 'status', width: 100,
      render: (s: string) => <Tag color={s === 'completed' ? 'green' : s === 'running' ? 'processing' : s === 'failed' ? 'red' : 'default'}>{s}</Tag> },
    { title: 'Generations', key: 'gens', width: 100,
      render: (_: unknown, r: EvolutionRun) => `${r.generations_completed}/${r.generations_target}` },
    { title: 'Variants', dataIndex: 'variants_evaluated', key: 'vars', width: 80 },
    { title: 'Best Fitness', dataIndex: 'best_fitness', key: 'fit', width: 100,
      render: (f: number) => <Tag color={f >= 0.8 ? 'green' : f >= 0.5 ? 'orange' : 'red'}>{(f * 100).toFixed(1)}%</Tag> },
    { title: 'Safety Violations', dataIndex: 'safety_violations', key: 'safe', width: 100,
      render: (v: number) => v === 0 ? <Tag color="green">0</Tag> : <Tag color="red">{v}</Tag> },
    { title: 'Date', dataIndex: 'started_at', key: 'date', width: 150,
      render: (t: string) => t ? new Date(t).toLocaleString() : '-' },
    { title: 'Actions', key: 'actions', width: 120,
      render: (_: unknown, r: EvolutionRun) => (
        <span>
          <Button size="small" type="link" onClick={() => setSelectedRunId(r.id)}>View</Button>
          {r.status === 'completed' && (
            <Button size="small" type="link" onClick={() => handlePromote(r.id)} style={{ color: '#389e0d' }}>Promote</Button>
          )}
        </span>
      ),
    },
  ];

  const variantColumns = [
    { title: 'Variant', dataIndex: 'variant_id', key: 'vid', width: 120, ellipsis: true },
    { title: 'Gen', dataIndex: 'generation', key: 'gen', width: 60 },
    { title: 'Fitness', dataIndex: 'fitness', key: 'fit', width: 100,
      render: (f: number) => <Tag color={f >= 0.8 ? 'green' : f >= 0.5 ? 'orange' : 'red'}>{(f * 100).toFixed(1)}%</Tag> },
    { title: 'Safe', dataIndex: 'is_safe', key: 'safe', width: 60,
      render: (s: boolean) => s ? <Tag color="green">Yes</Tag> : <Tag color="red">No</Tag> },
    { title: 'Config', dataIndex: 'config_json', key: 'config',
      render: (c: string) => <code style={{ fontSize: 11 }}>{c.substring(0, 80)}...</code> },
  ];

  return (
    <>
      <Typography.Title level={3}>Evolution</Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="Evolution Runs" value={totalRuns} prefix={<ThunderboltOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Completed" value={completedRuns} prefix={<CheckCircleOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Best Fitness" value={`${(bestOverall * 100).toFixed(1)}%`} prefix={<ExperimentOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Variants Evaluated" value={totalVariants} prefix={<SafetyCertificateOutlined />} /></Card></Col>
      </Row>

      <Card
        title="Evolution Runs"
        extra={<Button type="primary" icon={<RocketOutlined />} onClick={() => setTriggerModal(true)}>Run Evolution</Button>}
        style={{ marginBottom: 16 }}
      >
        {isLoading ? <Spin style={{ display: 'block', margin: '40px auto' }} /> : (
          <Table dataSource={runs} columns={runColumns} rowKey="id" size="small" pagination={{ pageSize: 10 }} />
        )}
      </Card>

      {/* Variant Leaderboard */}
      {detail && (
        <Card title={`Variant Leaderboard — Run ${detail.run.id.substring(0, 12)}... (${detail.total_variants} variants)`}>
          <Row gutter={16} style={{ marginBottom: 16 }}>
            <Col span={6}><Statistic title="Best Fitness" value={`${(detail.run.best_fitness * 100).toFixed(1)}%`} /></Col>
            <Col span={6}><Statistic title="Generations" value={`${detail.run.generations_completed}/${detail.run.generations_target}`} /></Col>
            <Col span={6}><Statistic title="Safety Violations" value={detail.run.safety_violations} /></Col>
            <Col span={6}>
              <div style={{ marginTop: 8 }}>
                <strong>Best Config:</strong>
                <pre style={{ fontSize: 11, background: '#f5f5f5', padding: 8, borderRadius: 4, maxHeight: 80, overflow: 'auto' }}>
                  {tryParseJSON(detail.run.best_config_json)}
                </pre>
              </div>
            </Col>
          </Row>
          <Table dataSource={detail.variants} columns={variantColumns} rowKey="id" size="small" pagination={{ pageSize: 20 }} />
        </Card>
      )}

      {/* Trigger Modal */}
      <Modal
        title="Run Evolution" open={triggerModal} onCancel={() => setTriggerModal(false)}
        onOk={handleTrigger} confirmLoading={triggerMutation.isPending}
      >
        <div style={{ marginBottom: 16 }}>
          <label>Agent ID:</label>
          <input
            style={{ width: '100%', padding: 8, marginTop: 4, border: '1px solid #d9d9d9', borderRadius: 6 }}
            placeholder="niveshai-advisor"
            value={triggerAgent} onChange={e => setTriggerAgent(e.target.value)}
          />
        </div>
        <Row gutter={16}>
          <Col span={12}>
            <label>Population Size:</label>
            <InputNumber min={4} max={50} value={popSize} onChange={v => setPopSize(v || 10)} style={{ width: '100%' }} />
          </Col>
          <Col span={12}>
            <label>Generations:</label>
            <InputNumber min={5} max={100} value={generations} onChange={v => setGenerations(v || 20)} style={{ width: '100%' }} />
          </Col>
        </Row>
        <div style={{ marginTop: 16, padding: 12, background: '#f6ffed', borderRadius: 6, fontSize: 12 }}>
          <SafetyCertificateOutlined style={{ color: '#389e0d', marginRight: 8 }} />
          <strong>Safety constraints enforced:</strong> Q1 Loop Guard, Q2 Policy Engine, Q6 Autonomy (max TIER_2), Q8 Security, Q13 Compliance — cannot be evolved past.
        </div>
      </Modal>
    </>
  );
}
