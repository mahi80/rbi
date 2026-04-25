import { useState } from 'react';
import {
  Card, Row, Col, Tag, Typography, Space, Modal, Button, message, Select, Empty,
  Steps,
} from 'antd';
import { MedicineBoxOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../../api/client';

const { Title, Text, Paragraph } = Typography;

interface AutoAction { action: string; value?: unknown; label: string; }

interface Playbook {
  id: string;
  slug: string;
  name: string;
  atlas_technique: string;
  severity_default: string;
  description: string;
  steps: string[];
  auto_actions: AutoAction[];
}

const SEVERITY_COLOR: Record<string, string> = {
  P1: '#dc2626', P2: '#ea580c', P3: '#eab308', P4: '#94a3b8',
};

interface IncidentLite { id: string; title: string; severity: string; agent_name: string; }

function usePlaybooks() {
  return useQuery<{ playbooks: Playbook[]; count: number }>({
    queryKey: ['cyber-risk', 'playbooks'],
    queryFn: () => api.get('/api/cyber-risk/playbooks').then((r) => r.data),
  });
}

function useIncidents() {
  return useQuery<{ incidents: IncidentLite[] }>({
    queryKey: ['incidents-lite'],
    queryFn: () => api.get('/api/incidents').then((r) => r.data),
  });
}

export default function IRPlaybooks() {
  const [picked, setPicked] = useState<Playbook | null>(null);
  const [applyTo, setApplyTo] = useState<string | undefined>(undefined);
  const [busy, setBusy] = useState(false);

  const { data, isLoading } = usePlaybooks();
  const { data: incData } = useIncidents();
  const playbooks = data?.playbooks || [];
  const incidents = incData?.incidents || [];

  const apply = async () => {
    if (!picked || !applyTo) return;
    setBusy(true);
    try {
      await api.post(`/api/cyber-risk/playbooks/${picked.slug}/apply`, { incident_id: applyTo });
      message.success(`Playbook attached to ${applyTo}`);
      setPicked(null);
      setApplyTo(undefined);
    } catch (e) {
      message.error('Apply failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          <MedicineBoxOutlined /> AI Incident Playbooks
        </Title>
        <Text type="secondary">
          Pre-wired runbooks for AI-specific incidents · ATLAS-mapped · attach to any incident in one click
        </Text>
      </div>

      {!isLoading && playbooks.length === 0 && (
        <Empty description="No playbooks loaded yet. Restart the dashboard container to seed from cyber_playbooks.json." />
      )}

      <Row gutter={[16, 16]}>
        {playbooks.map((pb) => (
          <Col xs={24} md={12} xl={8} key={pb.id}>
            <Card
              hoverable
              onClick={() => setPicked(pb)}
              title={
                <Space>
                  <Tag color={SEVERITY_COLOR[pb.severity_default]}>{pb.severity_default}</Tag>
                  <span>{pb.name}</span>
                </Space>
              }
              extra={<Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 11 }}>{pb.atlas_technique}</Tag>}
            >
              <Paragraph type="secondary" ellipsis={{ rows: 4 }} style={{ marginBottom: 8 }}>
                {pb.description}
              </Paragraph>
              <Space size={8} wrap>
                <Tag>{pb.steps.length} steps</Tag>
                <Tag>{pb.auto_actions.length} auto-actions</Tag>
              </Space>
            </Card>
          </Col>
        ))}
      </Row>

      <Modal
        open={!!picked}
        onCancel={() => { setPicked(null); setApplyTo(undefined); }}
        title={picked ? `${picked.severity_default} · ${picked.atlas_technique} · ${picked.name}` : ''}
        width={760}
        footer={picked && (
          <Space>
            <Select
              placeholder="Attach to incident…"
              style={{ width: 320 }}
              value={applyTo}
              onChange={setApplyTo}
              options={incidents.map((i) => ({
                label: `${i.severity} · ${i.id} · ${i.title || i.agent_name}`.slice(0, 80),
                value: i.id,
              }))}
              showSearch
              optionFilterProp="label"
            />
            <Button type="primary" disabled={!applyTo} loading={busy} onClick={apply}>
              Attach to incident
            </Button>
          </Space>
        )}
      >
        {picked && (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Paragraph>{picked.description}</Paragraph>

            <div>
              <Text strong style={{ fontSize: 13 }}>Runbook steps</Text>
              <Steps
                direction="vertical"
                size="small"
                style={{ marginTop: 8 }}
                items={picked.steps.map((step) => ({
                  title: <Text style={{ fontSize: 13 }}>{step}</Text>,
                  status: 'wait' as const,
                }))}
              />
            </div>

            {picked.auto_actions.length > 0 && (
              <div>
                <Text strong style={{ fontSize: 13 }}>
                  <ThunderboltOutlined /> Auto-action hints
                </Text>
                <Space direction="vertical" size={4} style={{ marginTop: 8, width: '100%' }}>
                  {picked.auto_actions.map((a, i) => (
                    <Card key={i} size="small" bodyStyle={{ padding: '8px 12px' }}>
                      <Tag color="blue">{a.action}</Tag>
                      <Text>{a.label}</Text>
                      {a.value !== undefined && (
                        <Text type="secondary" style={{ marginLeft: 8, fontFamily: 'monospace', fontSize: 11 }}>
                          {JSON.stringify(a.value)}
                        </Text>
                      )}
                    </Card>
                  ))}
                </Space>
              </div>
            )}
          </Space>
        )}
      </Modal>
    </div>
  );
}
