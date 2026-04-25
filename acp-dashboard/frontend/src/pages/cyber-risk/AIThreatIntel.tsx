import { useMemo, useState } from 'react';
import {
  Card, Tag, Typography, Space, Select, List, Empty, Input, Tooltip,
} from 'antd';
import { BookOutlined, LinkOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import api from '../../api/client';

const { Title, Text, Paragraph } = Typography;

interface Advisory {
  id: string;
  category: string;
  title: string;
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
  summary: string;
  source: string;
  url?: string;
  cve?: string;
  acp_control?: string;
  published: string;
}

interface IntelResponse {
  advisories: Advisory[];
  categories: Record<string, string>;
  count: number;
}

const SEVERITY_COLOR: Record<string, string> = {
  CRITICAL: '#dc2626', HIGH: '#ea580c', MEDIUM: '#eab308', LOW: '#16a34a',
};

function useThreatIntel(category: string, severity: string) {
  return useQuery<IntelResponse>({
    queryKey: ['cyber-risk', 'threat-intel', category, severity],
    queryFn: () => api.get('/api/cyber-risk/threat-intel', {
      params: { category, severity },
    }).then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  });
}

export default function AIThreatIntel() {
  const [category, setCategory] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [search, setSearch] = useState('');

  const { data, isLoading } = useThreatIntel(category, severity);
  const advisories = data?.advisories || [];
  const categories = data?.categories || {};

  const filtered = useMemo(() => {
    if (!search) return advisories;
    const q = search.toLowerCase();
    return advisories.filter((a) =>
      a.title.toLowerCase().includes(q) ||
      a.summary.toLowerCase().includes(q) ||
      a.id.toLowerCase().includes(q) ||
      (a.cve || '').toLowerCase().includes(q),
    );
  }, [advisories, search]);

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <BookOutlined /> AI Threat Intel
          </Title>
          <Text type="secondary">
            OWASP LLM Top 10 · MCP supply chain · model poisoning · framework advisories — curated and mapped to the ACP control that mitigates each
          </Text>
        </div>
        <Space>
          <Input.Search
            placeholder="Search title / CVE / summary"
            allowClear
            style={{ width: 280 }}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select
            value={category}
            onChange={setCategory}
            style={{ width: 220 }}
            options={[
              { label: 'All categories', value: 'all' },
              ...Object.entries(categories).map(([k, v]) => ({
                label: v.length > 40 ? v.slice(0, 38) + '…' : v,
                value: k,
                title: v,
              })),
            ]}
          />
          <Select
            value={severity}
            onChange={setSeverity}
            style={{ width: 160 }}
            options={[
              { label: 'All severities', value: 'all' },
              { label: 'Critical', value: 'CRITICAL' },
              { label: 'High', value: 'HIGH' },
              { label: 'Medium', value: 'MEDIUM' },
              { label: 'Low', value: 'LOW' },
            ]}
          />
        </Space>
      </Space>

      {!isLoading && filtered.length === 0 && (
        <Empty description="No advisories match these filters." />
      )}

      <List
        loading={isLoading}
        dataSource={filtered}
        renderItem={(adv) => (
          <List.Item>
            <Card style={{ width: '100%' }} size="small">
              <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 8 }} wrap>
                <Space size={8} wrap>
                  <Tag color={SEVERITY_COLOR[adv.severity]} style={{ fontWeight: 700 }}>
                    {adv.severity}
                  </Tag>
                  <Tag style={{ fontFamily: 'monospace', fontSize: 11 }}>{adv.id}</Tag>
                  {adv.cve && (
                    <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 11 }}>{adv.cve}</Tag>
                  )}
                  <Tooltip title={categories[adv.category] || adv.category}>
                    <Tag color="cyan">{adv.category.replace(/_/g, ' ')}</Tag>
                  </Tooltip>
                </Space>
                <Space size={8}>
                  <Text type="secondary" style={{ fontSize: 11 }}>{adv.published}</Text>
                  {adv.url && (
                    <a href={adv.url} target="_blank" rel="noreferrer">
                      <LinkOutlined /> source
                    </a>
                  )}
                </Space>
              </Space>
              <Text strong style={{ fontSize: 14 }}>{adv.title}</Text>
              <Paragraph style={{ marginTop: 8, marginBottom: 8 }}>{adv.summary}</Paragraph>
              <Space size={8} wrap>
                <Text type="secondary" style={{ fontSize: 11 }}>Source: {adv.source}</Text>
                {adv.acp_control && (
                  <Tag color="green">Mitigated by: {adv.acp_control}</Tag>
                )}
              </Space>
            </Card>
          </List.Item>
        )}
      />
    </div>
  );
}
