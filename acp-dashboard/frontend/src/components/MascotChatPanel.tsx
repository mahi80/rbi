/**
 * MascotChatPanel — modern chat popup anchored to the mascot.
 *
 * Not a side drawer. Opens as a floating card near the mascot's current
 * position (passed via `anchor`), flipping left/above as needed to stay
 * on-screen. Glass-morphism styling + spring animation.
 *
 * Supports:
 *  - text messages (typing dots while pending)
 *  - artifact chips (download / navigate / POST-to-endpoint)
 *  - SQL result preview table
 *  - collapsible "View SQL" chip
 */
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Input, Button, Table, Tag, Tooltip, message as antdMessage } from 'antd';
import { SendOutlined, FileTextOutlined, DatabaseOutlined, CloseOutlined } from '@ant-design/icons';
import api from '../api/client';
import { useAiAsk } from '../api/hooks/useAiAsk';
import type { AiQuickAction } from '../api/types';

interface Props {
  open: boolean;
  /** Mascot's current top-left position in px. Popup anchors relative to this. */
  anchor: { x: number; y: number };
  onClose: () => void;
}

const SUGGESTIONS = [
  'How many agents do we have?',
  'Generate RBI quarterly report',
  'Which agents are over budget?',
  'Explain RBI Rec 21',
];

const POPUP_W = 420;
const POPUP_H = 560;
const MASCOT_SIZE = 110;

export default function MascotChatPanel({ open, anchor, onClose }: Props) {
  const navigate = useNavigate();
  const { turns, sending, send } = useAiAsk();
  const [input, setInput] = useState('');
  const [mounted, setMounted] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Mount / unmount for exit animation
  useEffect(() => {
    if (open) {
      setMounted(true);
      requestAnimationFrame(() => requestAnimationFrame(() => { /* trigger transition */ }));
    } else {
      const t = setTimeout(() => setMounted(false), 220);
      return () => clearTimeout(t);
    }
  }, [open]);

  // Auto-scroll to newest turn
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [turns]);

  // Compute popup position: prefer above the mascot; flip down if not enough room
  // above; prefer left of mascot; flip right if not enough room left.
  const pad = 16;
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1440;
  const vh = typeof window !== 'undefined' ? window.innerHeight : 900;

  let x = anchor.x + MASCOT_SIZE / 2 - POPUP_W + 40; // default: above-left of mascot
  let y = anchor.y - POPUP_H - 8;
  // Flip if clipped
  if (y < pad) y = Math.min(anchor.y + MASCOT_SIZE + 8, vh - POPUP_H - pad);
  if (x < pad) x = pad;
  if (x + POPUP_W > vw - pad) x = vw - POPUP_W - pad;

  const handleSend = () => {
    if (!input.trim() || sending) return;
    send(input);
    setInput('');
  };

  const handleArtifact = async (a: AiQuickAction) => {
    if (a.href) {
      if (a.href.startsWith('/api/')) {
        // GET → open in new tab for PDF download etc.
        window.open(a.href, '_blank', 'noopener,noreferrer');
      } else {
        navigate(a.href);
        onClose();
      }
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
    }
  };

  if (!mounted && !open) return null;

  return (
    <div
      style={{
        position: 'fixed',
        left: x, top: y,
        width: POPUP_W, height: POPUP_H,
        zIndex: 1002,
        pointerEvents: 'auto',
        opacity: open ? 1 : 0,
        transform: `translateY(${open ? 0 : 8}px) scale(${open ? 1 : 0.98})`,
        transformOrigin: 'bottom right',
        transition: 'opacity 200ms ease, transform 200ms cubic-bezier(0.18, 0.89, 0.32, 1.28)',
      }}
      role="dialog"
      aria-label="AEGIS chat"
    >
      <div style={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        background: 'linear-gradient(180deg, rgba(255,255,255,0.98) 0%, rgba(248,250,252,0.98) 100%)',
        backdropFilter: 'blur(18px)',
        WebkitBackdropFilter: 'blur(18px)',
        borderRadius: 18,
        border: '1px solid rgba(22, 163, 74, 0.25)',
        boxShadow: '0 20px 60px rgba(15, 23, 42, 0.28), 0 0 0 1px rgba(22, 163, 74, 0.06) inset',
        overflow: 'hidden',
      }}>
        {/* Header */}
        <div style={{
          padding: '14px 16px',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          background: 'linear-gradient(135deg, #16a34a 0%, #22c55e 100%)',
          color: '#fff',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{
              width: 30, height: 30, borderRadius: 10,
              background: 'rgba(255,255,255,0.2)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 16,
            }}>🛡</div>
            <div>
              <div style={{ fontSize: 15, fontWeight: 700, letterSpacing: 0.2 }}>AEGIS</div>
              <div style={{ fontSize: 11, opacity: 0.85, display: 'flex', alignItems: 'center', gap: 5 }}>
                <span style={{
                  width: 6, height: 6, borderRadius: '50%', background: '#bbf7d0',
                  boxShadow: '0 0 6px #bbf7d0',
                }} />
                watching 32 controls · live
              </div>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close"
            style={{
              background: 'rgba(255,255,255,0.15)', border: 'none', cursor: 'pointer',
              color: '#fff', width: 28, height: 28, borderRadius: 8,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}
          >
            <CloseOutlined style={{ fontSize: 13 }} />
          </button>
        </div>

        {/* Thread */}
        <div ref={scrollRef} style={{ flex: 1, overflowY: 'auto', padding: '14px 16px' }}>
          {turns.length === 0 && (
            <div style={{
              color: '#475569', fontSize: 13, lineHeight: 1.65,
              background: 'rgba(22, 163, 74, 0.06)',
              border: '1px solid rgba(22, 163, 74, 0.15)',
              padding: '12px 14px', borderRadius: 12,
            }}>
              <div style={{ fontWeight: 600, color: '#0f172a', marginBottom: 4 }}>
                👋 Hi, I'm AEGIS.
              </div>
              I watch 32 controls across 8 frameworks. Ask me for a report, a count,
              or what's happening across your agents.
            </div>
          )}
          {turns.map((t) => (
            <div
              key={t.id}
              style={{
                display: 'flex',
                justifyContent: t.role === 'user' ? 'flex-end' : 'flex-start',
                marginTop: 10,
              }}
            >
              <div
                style={{
                  maxWidth: '88%',
                  background: t.role === 'user'
                    ? 'linear-gradient(135deg, #2563eb 0%, #3b82f6 100%)'
                    : '#fff',
                  color: t.role === 'user' ? '#fff' : '#0f172a',
                  padding: '9px 13px',
                  borderRadius: t.role === 'user' ? '14px 14px 4px 14px' : '14px 14px 14px 4px',
                  fontSize: 13,
                  lineHeight: 1.55,
                  whiteSpace: 'pre-wrap',
                  boxShadow: t.role === 'user'
                    ? '0 2px 8px rgba(37, 99, 235, 0.25)'
                    : '0 1px 3px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(15, 23, 42, 0.04)',
                }}
              >
                {t.loading ? <ThinkingDots /> : t.text}

                {t.response?.artifacts && t.response.artifacts.length > 0 && (
                  <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {t.response.artifacts.map((a, i) => (
                      <Button
                        key={i}
                        size="small"
                        icon={<FileTextOutlined />}
                        onClick={() => handleArtifact(a)}
                        style={{ fontSize: 11, borderRadius: 8 }}
                      >
                        {a.label}
                      </Button>
                    ))}
                  </div>
                )}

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
                    <div style={{ fontSize: 10, color: '#64748b', marginTop: 4 }}>
                      {t.response.data.row_count} row(s)
                      {t.response.data.truncated && ' · truncated to 50'}
                    </div>
                  </div>
                )}

                {t.response?.sql && (
                  <Tooltip title={<pre style={{ margin: 0, fontSize: 11, whiteSpace: 'pre-wrap' }}>{t.response.sql}</pre>}>
                    <Tag icon={<DatabaseOutlined />} color="default" style={{ marginTop: 6, fontSize: 10, borderRadius: 6 }}>
                      View SQL
                    </Tag>
                  </Tooltip>
                )}
              </div>
            </div>
          ))}
        </div>

        {/* Suggestions (no turns yet) */}
        {turns.length === 0 && (
          <div style={{ padding: '0 16px 10px', display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {SUGGESTIONS.map((s, i) => (
              <button
                key={i}
                onClick={() => send(s)}
                style={{
                  background: 'rgba(22, 163, 74, 0.08)',
                  border: '1px solid rgba(22, 163, 74, 0.2)',
                  color: '#166534',
                  padding: '5px 10px', borderRadius: 999,
                  fontSize: 11, cursor: 'pointer', fontWeight: 500,
                }}
              >
                {s}
              </button>
            ))}
          </div>
        )}

        {/* Input */}
        <div style={{
          padding: '10px 14px 14px',
          borderTop: '1px solid rgba(15, 23, 42, 0.06)',
          background: 'rgba(255,255,255,0.6)',
        }}>
          <Input.Search
            placeholder="Ask AEGIS anything…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onSearch={handleSend}
            enterButton={<Button type="primary" icon={<SendOutlined />} loading={sending} />}
            disabled={sending}
            size="middle"
          />
        </div>
      </div>
    </div>
  );
}

function ThinkingDots() {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTick((t) => (t + 1) % 4), 350);
    return () => clearInterval(id);
  }, []);
  return <span style={{ color: '#94a3b8' }}>AEGIS is thinking{'.'.repeat(tick)}</span>;
}
