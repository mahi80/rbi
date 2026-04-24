/**
 * MascotChatPanel — pull-mode chat drawer opened when the user clicks the mascot.
 *
 * The user can ask AEGIS for reports, NLP-to-SQL questions, or general chat.
 * Answers stream through /ai/ask and render with:
 *  - plain text
 *  - SQL table (if intent = sql_question)
 *  - artifact chips (download/action buttons for reports)
 *
 * Kept under ~200 LOC by leaning on Ant Design primitives.
 */
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Drawer, Input, Button, Table, Tag, Tooltip, message as antdMessage } from 'antd';
import { SendOutlined, FileTextOutlined, DatabaseOutlined } from '@ant-design/icons';
import api from '../api/client';
import { useAiAsk } from '../api/hooks/useAiAsk';
import type { AiQuickAction } from '../api/types';

interface Props {
  open: boolean;
  onClose: () => void;
}

const SUGGESTIONS = [
  'Vuln report for onboarding 42',
  'Generate RBI quarterly report',
  'How many agents over budget?',
  'Pending approvals this week',
];

export default function MascotChatPanel({ open, onClose }: Props) {
  const navigate = useNavigate();
  const { turns, sending, send } = useAiAsk();
  const [input, setInput] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);

  // Greeting on first open
  useEffect(() => {
    if (open && turns.length === 0) {
      // Intentionally not calling send() — just render a welcome message
    }
  }, [open, turns.length]);

  // Auto-scroll to bottom on new turn
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [turns]);

  const handleSend = () => {
    if (!input.trim() || sending) return;
    send(input);
    setInput('');
  };

  const handleArtifact = async (a: AiQuickAction) => {
    if (a.href) {
      // If it's a backend GET path, open in a new tab so the user gets the PDF.
      window.open(a.href, '_blank', 'noopener,noreferrer');
      return;
    }
    if (a.action === 'post_report' && a.endpoint) {
      try {
        const res = await api.post(a.endpoint, a.body ?? {}, { responseType: 'blob' });
        const blob = new Blob([res.data]);
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${String(a.body?.report_type ?? 'report')}.docx`;
        link.click();
        URL.revokeObjectURL(url);
      } catch {
        antdMessage.error('Report generation failed');
      }
      return;
    }
    if (a.action === 'kill_agent' && a.agent_id) {
      navigate(`/agents/${a.agent_id}/monitor`);
      onClose();
      return;
    }
    antdMessage.info(`Unknown action: ${a.label}`);
  };

  return (
    <Drawer
      title={
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 18 }}>🛡</span>
          <div>
            <div style={{ fontSize: 15, fontWeight: 600 }}>AEGIS</div>
            <div style={{ fontSize: 11, color: '#6b7280', fontWeight: 400 }}>
              watching 32 controls · live
            </div>
          </div>
        </div>
      }
      placement="right"
      width={420}
      open={open}
      onClose={onClose}
      destroyOnClose={false}
      styles={{ body: { display: 'flex', flexDirection: 'column', padding: 0 } }}
    >
      {/* Thread */}
      <div ref={scrollRef} style={{ flex: 1, overflowY: 'auto', padding: '12px 16px' }}>
        {turns.length === 0 && (
          <div style={{ color: '#6b7280', fontSize: 13, lineHeight: 1.6 }}>
            👋 Hi, I'm AEGIS. I watch 32 controls across 8 frameworks. Ask me for a report, a count,
            or what's happening across your agents.
          </div>
        )}
        {turns.map((t) => (
          <div
            key={t.id}
            style={{
              display: 'flex',
              justifyContent: t.role === 'user' ? 'flex-end' : 'flex-start',
              marginBottom: 10,
            }}
          >
            <div
              style={{
                maxWidth: '85%',
                background: t.role === 'user' ? '#2563eb' : '#f3f4f6',
                color: t.role === 'user' ? '#fff' : '#111827',
                padding: '8px 12px',
                borderRadius: 12,
                fontSize: 13,
                lineHeight: 1.5,
                whiteSpace: 'pre-wrap',
              }}
            >
              {t.loading ? <ThinkingDots /> : t.text}

              {/* Artifact chips */}
              {t.response?.artifacts && t.response.artifacts.length > 0 && (
                <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {t.response.artifacts.map((a, i) => (
                    <Button
                      key={i}
                      size="small"
                      icon={<FileTextOutlined />}
                      onClick={() => handleArtifact(a)}
                      style={{ fontSize: 11 }}
                    >
                      {a.label}
                    </Button>
                  ))}
                </div>
              )}

              {/* SQL result table */}
              {t.response?.data && t.response.data.rows.length > 0 && (
                <div style={{ marginTop: 8 }}>
                  <Table
                    size="small"
                    dataSource={t.response.data.rows.slice(0, 10).map((r, i) => ({ ...r, key: i }))}
                    columns={t.response.data.columns.map((c) => ({ title: c, dataIndex: c, key: c }))}
                    pagination={false}
                    scroll={{ x: true }}
                    style={{ marginTop: 4 }}
                  />
                  <div style={{ fontSize: 10, color: '#6b7280', marginTop: 4 }}>
                    {t.response.data.row_count} row(s)
                    {t.response.data.truncated && ' · truncated to 50'}
                  </div>
                </div>
              )}

              {/* Collapsible SQL */}
              {t.response?.sql && (
                <Tooltip title={t.response.sql}>
                  <Tag icon={<DatabaseOutlined />} color="default" style={{ marginTop: 6, fontSize: 10 }}>
                    View SQL
                  </Tag>
                </Tooltip>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Suggestion chips (only when no turns) */}
      {turns.length === 0 && (
        <div style={{ padding: '0 16px 8px', display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {SUGGESTIONS.map((s, i) => (
            <Tag
              key={i}
              color="blue"
              style={{ cursor: 'pointer', fontSize: 11 }}
              onClick={() => send(s)}
            >
              {s}
            </Tag>
          ))}
        </div>
      )}

      {/* Input */}
      <div style={{ padding: '10px 16px', borderTop: '1px solid #e5e7eb', background: '#fff' }}>
        <Input.Search
          placeholder="Ask AEGIS anything…"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onSearch={handleSend}
          enterButton={<Button type="primary" icon={<SendOutlined />} loading={sending} />}
          disabled={sending}
        />
      </div>
    </Drawer>
  );
}

function ThinkingDots() {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTick((t) => (t + 1) % 4), 350);
    return () => clearInterval(id);
  }, []);
  return <span style={{ color: '#9ca3af' }}>AEGIS is thinking{'.'.repeat(tick)}</span>;
}
