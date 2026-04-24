import { useState } from 'react';
import { Typography, Card, Table, Tag, Select, Row, Col, Drawer, Spin, Descriptions, Collapse, Statistic } from 'antd';
import { CodeOutlined, RobotOutlined, ApiOutlined, NodeIndexOutlined } from '@ant-design/icons';
import { useTraces, useTraceDetail, TraceSpan } from '../api/hooks/useTraces';
import HierarchyFilterBar, { useHierarchyFilter } from '../components/HierarchyFilterBar';

const SPAN_TYPE_COLORS: Record<string, string> = {
  llm_call: 'purple',
  tool_call: 'blue',
  node: 'green',
  decision: 'orange',
};

const STATUS_COLORS: Record<string, string> = {
  completed: 'green',
  failed: 'red',
  timeout: 'orange',
  running: 'processing',
};

function SpanTypeIcon({ type }: { type: string }) {
  switch (type) {
    case 'llm_call': return <RobotOutlined />;
    case 'tool_call': return <ApiOutlined />;
    case 'node': return <NodeIndexOutlined />;
    default: return <CodeOutlined />;
  }
}

function tryParseJSON(str: string): string {
  try {
    const obj = JSON.parse(str);
    return JSON.stringify(obj, null, 2);
  } catch { return str; }
}

export default function Traces() {
  const [spanTypeFilter, setSpanTypeFilter] = useState<string>('');
  const { value: hierarchy, setValue: setHierarchy } = useHierarchyFilter();
  const [selectedTraceId, setSelectedTraceId] = useState<string>('');
  const [selectedSpan, setSelectedSpan] = useState<TraceSpan | null>(null);

  const { data, isLoading } = useTraces({
    span_type: spanTypeFilter,
    bu: hierarchy.bu || undefined,
    process_name: hierarchy.process || undefined,
    agent_id: hierarchy.agent_id || undefined,
  });
  const { data: traceDetail } = useTraceDetail(selectedTraceId);

  const spans = data?.spans || [];

  // Stats
  const llmCalls = spans.filter(s => s.span_type === 'llm_call').length;
  const toolCalls = spans.filter(s => s.span_type === 'tool_call').length;
  const totalTokens = spans.reduce((sum, s) => sum + (s.total_tokens || 0), 0);
  const totalCost = spans.reduce((sum, s) => sum + (s.cost_usd || 0), 0);

  const columns = [
    {
      title: 'Type', dataIndex: 'span_type', key: 'type', width: 100,
      render: (t: string) => (
        <Tag color={SPAN_TYPE_COLORS[t] || 'default'} icon={<SpanTypeIcon type={t} />}>{t}</Tag>
      ),
    },
    { title: 'Name', dataIndex: 'name', key: 'name', width: 180, ellipsis: true },
    { title: 'Agent', dataIndex: 'agent_name', key: 'agent', width: 140, ellipsis: true },
    { title: 'BU', dataIndex: 'bu', key: 'bu', width: 100 },
    { title: 'Process', dataIndex: 'process_name', key: 'proc', width: 130, ellipsis: true },
    {
      title: 'Model', dataIndex: 'llm_model', key: 'model', width: 110,
      render: (m: string) => m ? <Tag color="purple">{m}</Tag> : '-',
    },
    {
      title: 'Tokens', key: 'tokens', width: 100,
      render: (_: unknown, r: TraceSpan) => r.total_tokens > 0 ? (
        <span title={`${r.prompt_tokens} in + ${r.completion_tokens} out`}>
          {r.total_tokens.toLocaleString()}
        </span>
      ) : '-',
    },
    {
      title: 'Cost', dataIndex: 'cost_usd', key: 'cost', width: 80,
      render: (c: number) => c > 0 ? `$${c.toFixed(4)}` : '-',
    },
    {
      title: 'Duration', dataIndex: 'duration_ms', key: 'dur', width: 80,
      render: (d: number) => d > 0 ? `${d.toFixed(0)}ms` : '-',
    },
    {
      title: 'Status', dataIndex: 'status', key: 'status', width: 90,
      render: (s: string) => <Tag color={STATUS_COLORS[s] || 'default'}>{s}</Tag>,
    },
    {
      title: 'Time', dataIndex: 'started_at', key: 'time', width: 150,
      render: (t: string) => t ? new Date(t).toLocaleString() : '-',
    },
  ];

  // Tree view for trace detail
  const renderSpanTree = (spans: TraceSpan[], depth = 0): React.ReactElement[] => {
    return spans.map(sp => (
      <div key={sp.id} style={{ marginLeft: depth * 24, borderLeft: depth > 0 ? '2px solid #d9d9d9' : 'none', paddingLeft: depth > 0 ? 12 : 0, marginBottom: 8 }}>
        <Card
          size="small"
          hoverable
          onClick={() => setSelectedSpan(sp)}
          style={{ background: sp.span_type === 'llm_call' ? '#f9f0ff' : sp.status === 'failed' ? '#fff2f0' : '#fff' }}
        >
          <Row gutter={16} align="middle">
            <Col>
              <Tag color={SPAN_TYPE_COLORS[sp.span_type] || 'default'} icon={<SpanTypeIcon type={sp.span_type} />}>
                {sp.span_type}
              </Tag>
            </Col>
            <Col flex="auto"><strong>{sp.name}</strong></Col>
            {sp.llm_model && <Col><Tag color="purple">{sp.llm_model}</Tag></Col>}
            {sp.total_tokens > 0 && <Col>{sp.total_tokens} tokens</Col>}
            {sp.cost_usd > 0 && <Col>${sp.cost_usd.toFixed(4)}</Col>}
            {sp.duration_ms > 0 && <Col>{sp.duration_ms.toFixed(0)}ms</Col>}
            <Col><Tag color={STATUS_COLORS[sp.status] || 'default'}>{sp.status}</Tag></Col>
          </Row>
        </Card>
        {sp.children && sp.children.length > 0 && renderSpanTree(sp.children, depth + 1)}
      </div>
    ));
  };

  return (
    <>
      <Typography.Title level={3}>Traces</Typography.Title>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card><Statistic title="LLM Calls" value={llmCalls} prefix={<RobotOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Tool Calls" value={toolCalls} prefix={<ApiOutlined />} /></Card></Col>
        <Col span={6}><Card><Statistic title="Total Tokens" value={totalTokens} /></Card></Col>
        <Col span={6}><Card><Statistic title="Total Cost" value={`$${totalCost.toFixed(4)}`} /></Card></Col>
      </Row>

      <Card
        title="Execution Traces"
        extra={
          <Row gutter={8} align="middle">
            <Col>
              <HierarchyFilterBar value={hierarchy} onChange={setHierarchy} compact />
            </Col>
            <Col>
              <Select
                placeholder="Span Type" allowClear style={{ width: 140 }}
                value={spanTypeFilter || undefined}
                onChange={v => setSpanTypeFilter(v || '')}
                options={[
                  { value: 'llm_call', label: 'LLM Calls' },
                  { value: 'tool_call', label: 'Tool Calls' },
                  { value: 'node', label: 'Nodes' },
                  { value: 'decision', label: 'Decisions' },
                ]}
              />
            </Col>
          </Row>
        }
        style={{ marginBottom: 16 }}
      >
        {isLoading ? <Spin style={{ display: 'block', margin: '40px auto' }} /> : (
          <Table
            dataSource={spans}
            columns={columns}
            rowKey="id"
            size="small"
            pagination={{ pageSize: 20 }}
            onRow={(record) => ({
              onClick: () => {
                setSelectedTraceId(record.trace_id);
                setSelectedSpan(record);
              },
              style: { cursor: 'pointer' },
            })}
          />
        )}
      </Card>

      {/* Trace Tree View */}
      {traceDetail && (
        <Card
          title={`Trace: ${traceDetail.trace_id.substring(0, 12)}... (${traceDetail.total_spans} spans, ${traceDetail.total_tokens} tokens, $${traceDetail.total_cost_usd.toFixed(4)})`}
          style={{ marginBottom: 16 }}
        >
          {renderSpanTree(traceDetail.tree)}
        </Card>
      )}

      {/* Span Detail Drawer */}
      <Drawer
        title={selectedSpan ? `${selectedSpan.span_type}: ${selectedSpan.name}` : 'Span Detail'}
        open={!!selectedSpan}
        onClose={() => setSelectedSpan(null)}
        width={700}
      >
        {selectedSpan && (
          <>
            <Descriptions bordered column={2} size="small" style={{ marginBottom: 16 }}>
              <Descriptions.Item label="Type"><Tag color={SPAN_TYPE_COLORS[selectedSpan.span_type]}>{selectedSpan.span_type}</Tag></Descriptions.Item>
              <Descriptions.Item label="Status"><Tag color={STATUS_COLORS[selectedSpan.status]}>{selectedSpan.status}</Tag></Descriptions.Item>
              <Descriptions.Item label="Agent">{selectedSpan.agent_name}</Descriptions.Item>
              <Descriptions.Item label="BU">{selectedSpan.bu}</Descriptions.Item>
              <Descriptions.Item label="Process">{selectedSpan.process_name}</Descriptions.Item>
              <Descriptions.Item label="Session">{selectedSpan.session_id?.substring(0, 12)}...</Descriptions.Item>
              {selectedSpan.llm_model && <Descriptions.Item label="LLM Model" span={2}><Tag color="purple">{selectedSpan.llm_model}</Tag></Descriptions.Item>}
              <Descriptions.Item label="Prompt Tokens">{selectedSpan.prompt_tokens}</Descriptions.Item>
              <Descriptions.Item label="Completion Tokens">{selectedSpan.completion_tokens}</Descriptions.Item>
              <Descriptions.Item label="Total Tokens">{selectedSpan.total_tokens}</Descriptions.Item>
              <Descriptions.Item label="Cost">${selectedSpan.cost_usd.toFixed(4)}</Descriptions.Item>
              <Descriptions.Item label="Duration">{selectedSpan.duration_ms.toFixed(0)}ms</Descriptions.Item>
              <Descriptions.Item label="Time">{selectedSpan.started_at ? new Date(selectedSpan.started_at).toLocaleString() : '-'}</Descriptions.Item>
              {selectedSpan.error && <Descriptions.Item label="Error" span={2}><Tag color="red">{selectedSpan.error}</Tag></Descriptions.Item>}
            </Descriptions>

            <Collapse defaultActiveKey={selectedSpan.llm_prompt ? ['prompt', 'response'] : ['input', 'output']} items={[
              ...(selectedSpan.llm_prompt ? [
                { key: 'prompt', label: 'LLM Prompt', children: <pre style={{ background: '#f5f5f5', padding: 12, borderRadius: 6, whiteSpace: 'pre-wrap', fontSize: 12, maxHeight: 300, overflow: 'auto' }}>{selectedSpan.llm_prompt}</pre> },
                { key: 'response', label: 'LLM Response', children: <pre style={{ background: '#f0f5ff', padding: 12, borderRadius: 6, whiteSpace: 'pre-wrap', fontSize: 12, maxHeight: 300, overflow: 'auto' }}>{selectedSpan.llm_response}</pre> },
              ] : []),
              { key: 'input', label: 'Input Data', children: <pre style={{ background: '#f5f5f5', padding: 12, borderRadius: 6, whiteSpace: 'pre-wrap', fontSize: 12, maxHeight: 300, overflow: 'auto' }}>{tryParseJSON(selectedSpan.input_json)}</pre> },
              { key: 'output', label: 'Output Data', children: <pre style={{ background: '#f0f5ff', padding: 12, borderRadius: 6, whiteSpace: 'pre-wrap', fontSize: 12, maxHeight: 300, overflow: 'auto' }}>{tryParseJSON(selectedSpan.output_json)}</pre> },
            ]} />
          </>
        )}
      </Drawer>
    </>
  );
}
