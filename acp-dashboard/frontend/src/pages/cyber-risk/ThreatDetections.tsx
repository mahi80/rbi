import { useState } from 'react';
import {
  Card, Table, Tag, Space, Typography, Select, Button, Modal, message, Descriptions,
  Tooltip, Alert,
} from 'antd';
import { FireOutlined, AlertOutlined, CheckOutlined, CloseOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../../api/client';

const { Title, Text } = Typography;

interface Detection {
  id: string;
  rule_id: string;
  agent_id: string;
  agent_name: string;
  severity: 'P1' | 'P2' | 'P3' | 'P4';
  atlas_technique: string;
  title: string;
  evidence: Record<string, unknown>;
  status: 'open' | 'triaged' | 'dismissed' | 'promoted';
  incident_id: string | null;
  created_at: string;
  updated_at: string;
}

interface ListResponse { detections: Detection[]; count: number; }

const SEVERITY_COLOR: Record<string, string> = {
  P1: '#dc2626', P2: '#ea580c', P3: '#eab308', P4: '#94a3b8',
};

function useDetections(filters: { status: string; severity: string }) {
  return useQuery<ListResponse>({
    queryKey: ['cyber-risk', 'detections', filters.status, filters.severity],
    queryFn: () => api.get('/api/cyber-risk/detections', {
      params: { status: filters.status, severity: filters.severity, limit: 200 },
    }).then((r) => r.data),
    refetchInterval: 30000,
  });
}

async function setStatus(id: string, status: 'triaged' | 'dismissed' | 'promoted') {
  const r = await api.post(`/api/cyber-risk/detections/${id}/status`, { status });
  return r.data;
}

export default function ThreatDetections() {
  const [statusFilter, setStatusFilter] = useState<string>('open');
  const [severityFilter, setSeverityFilter] = useState<string>('all');
  const [picked, setPicked] = useState<Detection | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const { data, isLoading, refetch } = useDetections({ status: statusFilter, severity: severityFilter });
  const detections = data?.detections || [];

  const act = async (det: Detection, status: 'triaged' | 'dismissed' | 'promoted') => {
    setBusy(det.id);
    try {
      const r = await setStatus(det.id, status);
      if (status === 'promoted' && r.incident_id) {
        message.success(`Promoted to incident ${r.incident_id}`);
      } else {
        message.success(`Marked ${status}`);
      }
      await refetch();
      setPicked(null);
    } catch (e) {
      message.error('Failed to update');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <FireOutlined /> AI Threat Detections
          </Title>
          <Text type="secondary">
            ATLAS-mapped rules engine · runs every 60s on audit log + incidents + MCP records
          </Text>
        </div>
        <Space>
          <Select
            value={statusFilter}
            onChange={setStatusFilter}
            style={{ width: 140 }}
            options={[
              { label: 'Open', value: 'open' },
              { label: 'Triaged', value: 'triaged' },
              { label: 'Dismissed', value: 'dismissed' },
              { label: 'Promoted', value: 'promoted' },
              { label: 'All', value: 'all' },
            ]}
          />
          <Select
            value={severityFilter}
            onChange={setSeverityFilter}
            style={{ width: 140 }}
            options={[
              { label: 'All severities', value: 'all' },
              { label: 'P1 (critical)', value: 'P1' },
              { label: 'P2', value: 'P2' },
              { label: 'P3', value: 'P3' },
              { label: 'P4', value: 'P4' },
            ]}
          />
        </Space>
      </Space>

      {detections.length === 0 && !isLoading && (
        <Alert
          type="success"
          showIcon
          message="No open threat detections"
          description="The rules engine runs every 60s. Detections are deduplicated for 6 hours by signature."
        />
      )}

      <Card loading={isLoading}>
        <Table<Detection>
          dataSource={detections}
          rowKey="id"
          pagination={{ pageSize: 25 }}
          size="small"
          onRow={(row) => ({ onClick: () => setPicked(row), style: { cursor: 'pointer' } })}
          columns={[
            {
              title: 'Sev',
              dataIndex: 'severity',
              width: 60,
              render: (s) => <Tag color={SEVERITY_COLOR[s]}>{s}</Tag>,
              sorter: (a, b) => a.severity.localeCompare(b.severity),
            },
            {
              title: 'ATLAS',
              dataIndex: 'atlas_technique',
              width: 110,
              render: (t) => <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 11 }}>{t}</Tag>,
            },
            { title: 'Rule', dataIndex: 'rule_id', width: 180 },
            { title: 'Title', dataIndex: 'title', ellipsis: true },
            { title: 'Agent', dataIndex: 'agent_name', width: 200, ellipsis: true },
            {
              title: 'Status',
              dataIndex: 'status',
              width: 100,
              render: (s) => {
                const color = s === 'open' ? 'red' : s === 'triaged' ? 'gold' : s === 'promoted' ? 'volcano' : 'default';
                return <Tag color={color}>{s}</Tag>;
              },
            },
            {
              title: 'When',
              dataIndex: 'created_at',
              width: 170,
              render: (t: string) => <Text type="secondary" style={{ fontSize: 11 }}>{new Date(t).toLocaleString()}</Text>,
              sorter: (a, b) => a.created_at.localeCompare(b.created_at),
              defaultSortOrder: 'descend',
            },
          ]}
        />
      </Card>

      <Modal
        open={!!picked}
        onCancel={() => setPicked(null)}
        title={picked ? `${picked.severity} · ${picked.atlas_technique} · ${picked.rule_id}` : ''}
        width={680}
        footer={picked && picked.status === 'open' ? (
          <Space>
            <Button icon={<CloseOutlined />} loading={busy === picked.id} onClick={() => act(picked, 'dismissed')}>
              Dismiss
            </Button>
            <Button icon={<CheckOutlined />} loading={busy === picked.id} onClick={() => act(picked, 'triaged')}>
              Mark triaged
            </Button>
            <Button type="primary" danger icon={<AlertOutlined />} loading={busy === picked.id}
              onClick={() => act(picked, 'promoted')}>
              Promote to incident
            </Button>
          </Space>
        ) : null}
      >
        {picked && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Text strong>{picked.title}</Text>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="Agent">{picked.agent_name} <Text type="secondary" style={{ fontSize: 11 }}>({picked.agent_id})</Text></Descriptions.Item>
              <Descriptions.Item label="Status"><Tag>{picked.status}</Tag></Descriptions.Item>
              {picked.incident_id && (
                <Descriptions.Item label="Linked incident">
                  <Tooltip title="Click to open in Incidents">
                    <a href={`/incidents`}>{picked.incident_id}</a>
                  </Tooltip>
                </Descriptions.Item>
              )}
              <Descriptions.Item label="Created">{new Date(picked.created_at).toLocaleString()}</Descriptions.Item>
            </Descriptions>
            <div>
              <Text type="secondary" style={{ fontSize: 12 }}>Evidence (raw)</Text>
              <pre style={{
                background: '#0f172a', color: '#cbd5e1',
                padding: 12, borderRadius: 6, marginTop: 4,
                fontSize: 11, overflow: 'auto', maxHeight: 240,
              }}>{JSON.stringify(picked.evidence, null, 2)}</pre>
            </div>
          </Space>
        )}
      </Modal>
    </div>
  );
}
