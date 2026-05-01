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
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Input, Button, Table, Tag, Tooltip, Modal, Checkbox, message as antdMessage } from 'antd';
import {
  SendOutlined, FileTextOutlined, DatabaseOutlined, CloseOutlined,
  BulbOutlined, EyeOutlined, MessageOutlined, BellOutlined,
  ReadOutlined,
} from '@ant-design/icons';
import api from '../api/client';
import { useAiAsk } from '../api/hooks/useAiAsk';
import { useRogueAlerts } from '../api/hooks/useRogueAlerts';
import { useGuideStats } from '../api/hooks/useGuideStats';
import { useGuideStore } from '../store/useGuideStore';
import { CHAPTERS } from '../data/guide_chapters';
import ChapterPanel from './guide/ChapterPanel';
import JourneyProgressBar from './guide/JourneyProgressBar';
import NextStepCard from './guide/NextStepCard';
import type { AiQuickAction, MascotAlert } from '../api/types';

interface Props {
  open: boolean;
  /** Mascot's current top-left position in px. Popup anchors relative to this. */
  anchor: { x: number; y: number };
  onClose: () => void;
}

interface Capability {
  icon: string;
  title: string;
  subtitle: string;
  color: string;  // accent tint
  examples: string[];
}

const CAPABILITIES: Capability[] = [
  {
    icon: '📊',
    title: 'Reports',
    subtitle: 'Download RBI, EU AI Act, GDPR, OWASP, NIST, UK AI, audit CSV, vuln PDFs',
    color: '#3b82f6',
    examples: [
      'Generate RBI quarterly report',
      'Audit report as CSV',
      'Vuln report for agent LEN-LOA-01',
    ],
  },
  {
    icon: '🔎',
    title: 'Data questions',
    subtitle: 'Live counts, lists, breakdowns across 20 tables',
    color: '#22c55e',
    examples: [
      'How many agents do we have?',
      'Which agents are over budget?',
      'List the latest 5 incidents',
    ],
  },
  {
    icon: '🛠',
    title: 'How-to',
    subtitle: 'Runtime control toggles, cost impact, what each Q-control does',
    color: '#8b5cf6',
    examples: [
      'How do I disable Q14 at runtime?',
      'Cost impact of Q11 and Q29',
      'Explain Q29 in one line',
    ],
  },
  {
    icon: '🚨',
    title: 'Alerts',
    subtitle: 'I pop a bubble the moment any of the 36 controls fires — no asking needed',
    color: '#f59e0b',
    examples: [],
  },
];

const POPUP_W = 420;
const POPUP_H = 600;
const MASCOT_SIZE = 110;

export default function MascotChatPanel({ open, anchor, onClose }: Props) {
  const navigate = useNavigate();
  const { turns, sending, send } = useAiAsk();
  const [input, setInput] = useState('');
  const [mounted, setMounted] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  // Active tab lives in the cross-route guide store so that:
  //   1. The mascot remembers which tab the user was on across sessions
  //   2. The "Go to {chapter.cta}" button on /guide can pre-select Guide tab
  // before the panel opens (q:auto-open writes to the store, panel reads).
  const tab = useGuideStore((s) => s.activeTab);
  const setTab = useGuideStore((s) => s.setActiveTab);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Guide tab — chapter selection + navigation pulled from the store.
  const currentChapterId = useGuideStore((s) => s.currentChapterId);
  const advance = useGuideStore((s) => s.advance);
  const retreat = useGuideStore((s) => s.retreat);
  const guideStats = useGuideStats();
  const currentChapter = useMemo(
    () => CHAPTERS.find((c) => c.id === currentChapterId) ?? CHAPTERS[0],
    [currentChapterId],
  );

  // Mythos rogue scanner — pause polling while panel is closed.
  const { alerts, scanner, loading: alertsLoading, ack, runAction } = useRogueAlerts({
    enabled: open,
    pollMs: 30000,
  });
  const unseenCount = useMemo(() => alerts.filter((a) => !a.seen).length, [alerts]);

  // v58.0 — relaxation approval modal state.
  const [relaxModal, setRelaxModal] = useState<RelaxModalState | null>(null);

  // v56.3 / v58.1 — Mythos learning summary for the AEGIS subtitle.
  const [learning, setLearning] = useState<LearningSummary | null>(null);
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const fetchSummary = async () => {
      try {
        const res = await api.get<LearningSummary>('/ai/mascot/learning-summary');
        if (!cancelled) setLearning(res.data);
      } catch {
        // silent — header just falls back to scan-age line
      }
    };
    fetchSummary();
    const id = setInterval(fetchSummary, 5 * 60 * 1000); // refresh every 5 min
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [open]);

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

  // When the user toggles the help overlay on, scroll the capabilities card
  // into view so they can actually see what they asked to see.
  useEffect(() => {
    if (showHelp) {
      scrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }, [showHelp]);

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
      // Always open in a new tab so the chat stays in view — works for
      // PDF/CSV downloads, server-rendered pages like /guide, and SPA
      // routes (which do a clean full-load in the new tab).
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
      aria-label="Q chat"
    >
      <div style={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        background: 'linear-gradient(180deg, rgba(255,255,255,0.98) 0%, rgba(248,250,252,0.98) 100%)',
        backdropFilter: 'blur(24px)',
        WebkitBackdropFilter: 'blur(24px)',
        borderRadius: 28,
        border: '1px solid rgba(22, 163, 74, 0.22)',
        boxShadow: '0 24px 72px rgba(15, 23, 42, 0.32), 0 0 0 1px rgba(22, 163, 74, 0.05) inset',
        overflow: 'hidden',
      }}>
        {/* Header */}
        <div style={{
          padding: '16px 20px',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          background: 'linear-gradient(135deg, #16a34a 0%, #22c55e 60%, #4ade80 100%)',
          color: '#fff',
          borderTopLeftRadius: 28,
          borderTopRightRadius: 28,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{
              width: 34, height: 34, borderRadius: 14,
              background: 'rgba(255,255,255,0.22)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 17,
              boxShadow: '0 2px 8px rgba(0,0,0,0.12) inset',
            }}>🛡</div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700, letterSpacing: 0.2 }}>Q</div>
              <div style={{ fontSize: 11, opacity: 0.9, display: 'flex', alignItems: 'center', gap: 6, marginTop: 1 }}>
                <span style={{
                  width: 6, height: 6, borderRadius: '50%', background: '#bbf7d0',
                  boxShadow: '0 0 8px #bbf7d0',
                  animation: 'aegisPulse 1.6s ease-in-out infinite',
                }} />
                {scanner?.last_scan_age_seconds != null
                  ? `watching · scanned ${scanner.last_scan_age_seconds}s ago`
                  : scanner?.running
                    ? 'watching · scanning…'
                    : 'watching 36 controls · live'}
                {learningBadge(learning) && (
                  <Tooltip title={learningTooltip(learning)}>
                    <span style={{
                      marginLeft: 6, padding: '1px 6px',
                      borderRadius: 999,
                      background: 'rgba(255,255,255,0.20)',
                      fontSize: 10, fontWeight: 600,
                    }}>
                      🧬 {learningBadge(learning)}
                    </span>
                  </Tooltip>
                )}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button
              onClick={() => setShowHelp(!showHelp)}
              aria-label={showHelp ? 'Hide capabilities' : 'Show what Q can do'}
              title={showHelp ? 'Hide ideas' : 'What can I ask Q?'}
              style={{
                background: showHelp ? 'rgba(255,255,255,0.38)' : 'rgba(255,255,255,0.18)',
                border: 'none', cursor: 'pointer',
                color: '#fff', width: 32, height: 32, borderRadius: 12,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                transition: 'background 0.15s',
              }}
            >
              <BulbOutlined style={{ fontSize: 15 }} />
            </button>
            <button
              onClick={onClose}
              aria-label="Close"
              style={{
                background: 'rgba(255,255,255,0.18)', border: 'none', cursor: 'pointer',
                color: '#fff', width: 32, height: 32, borderRadius: 12,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
              }}
            >
              <CloseOutlined style={{ fontSize: 13 }} />
            </button>
          </div>
        </div>

        {/* Tab switcher */}
        <div style={{
          display: 'flex', alignItems: 'center', gap: 4,
          padding: '8px 12px',
          borderBottom: '1px solid rgba(15, 23, 42, 0.06)',
          background: 'rgba(248, 250, 252, 0.7)',
        }}>
          <TabButton
            active={tab === 'chat'}
            onClick={() => setTab('chat')}
            icon={<MessageOutlined />}
            label="Chat"
          />
          <TabButton
            active={tab === 'guide'}
            onClick={() => setTab('guide')}
            icon={<ReadOutlined />}
            label="Guide"
          />
          <TabButton
            active={tab === 'watch'}
            onClick={() => setTab('watch')}
            icon={<EyeOutlined />}
            label="Watch"
            badge={alerts.length}
            unseen={unseenCount > 0}
          />
        </div>

        {tab === 'chat' && (
        <>
        {/* Thread */}
        <div ref={scrollRef} style={{ flex: 1, overflowY: 'auto', padding: '16px 18px', position: 'relative' }}>
          {turns.length === 0 && (
            <div style={{
              color: '#475569', fontSize: 13, lineHeight: 1.6,
              background: 'linear-gradient(135deg, rgba(34, 197, 94, 0.08) 0%, rgba(59, 130, 246, 0.06) 100%)',
              border: '1px solid rgba(34, 197, 94, 0.18)',
              padding: '14px 16px', borderRadius: 20, marginBottom: 14,
            }}>
              <div style={{ fontWeight: 700, color: '#0f172a', marginBottom: 4, fontSize: 14 }}>
                👋 I am Q.
              </div>
              The Continuum sent me to watch 36 controls across 8 frameworks. Tap an example or type your own — I am rather good at this.
            </div>
          )}

          {/* Capabilities card — shown for new threads AND anytime user taps 💡 in the header */}
          {(turns.length === 0 || showHelp) && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 14 }}>
              {showHelp && turns.length > 0 && (
                <div style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  padding: '2px 4px',
                }}>
                  <div style={{ fontSize: 11, color: '#64748b', fontWeight: 500, letterSpacing: 0.3, textTransform: 'uppercase' }}>
                    What else can I help with?
                  </div>
                  <button
                    onClick={() => setShowHelp(false)}
                    aria-label="Hide capabilities"
                    style={{
                      background: 'transparent', border: 'none', cursor: 'pointer',
                      color: '#94a3b8', fontSize: 16, padding: 0, lineHeight: 1,
                    }}
                  >×</button>
                </div>
              )}
              {CAPABILITIES.map((c) => (
                <div
                  key={c.title}
                  style={{
                    background: '#fff',
                    border: `1px solid ${c.color}33`,
                    borderRadius: 18,
                    padding: '12px 14px',
                    boxShadow: '0 1px 3px rgba(15, 23, 42, 0.05)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginBottom: 2 }}>
                    <div style={{
                      width: 28, height: 28, borderRadius: 10,
                      background: `${c.color}15`,
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      fontSize: 15,
                    }}>{c.icon}</div>
                    <div style={{ fontSize: 13, fontWeight: 700, color: '#0f172a' }}>{c.title}</div>
                  </div>
                  <div style={{ fontSize: 11, color: '#64748b', lineHeight: 1.5, marginBottom: c.examples.length ? 8 : 0 }}>
                    {c.subtitle}
                  </div>
                  {c.examples.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                      {c.examples.map((ex) => (
                        <button
                          key={ex}
                          onClick={() => { send(ex); setShowHelp(false); }}
                          style={{
                            background: `${c.color}10`,
                            border: `1px solid ${c.color}33`,
                            color: c.color,
                            padding: '4px 10px', borderRadius: 999,
                            fontSize: 11, cursor: 'pointer', fontWeight: 500,
                            transition: 'background 0.15s',
                          }}
                          onMouseEnter={(e) => (e.currentTarget.style.background = `${c.color}22`)}
                          onMouseLeave={(e) => (e.currentTarget.style.background = `${c.color}10`)}
                        >
                          {ex}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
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
                  padding: '10px 14px',
                  borderRadius: t.role === 'user' ? '20px 20px 6px 20px' : '20px 20px 20px 6px',
                  fontSize: 13,
                  lineHeight: 1.55,
                  whiteSpace: 'pre-wrap',
                  boxShadow: t.role === 'user'
                    ? '0 3px 10px rgba(37, 99, 235, 0.25)'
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

        {/* Input (capability card has its own example chips — no duplicate suggestion row) */}
        <div style={{
          padding: '12px 18px 16px',
          borderTop: '1px solid rgba(15, 23, 42, 0.06)',
          background: 'rgba(255,255,255,0.7)',
          borderBottomLeftRadius: 28,
          borderBottomRightRadius: 28,
        }}>
          <Input.Search
            placeholder="Ask Q anything…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onSearch={handleSend}
            enterButton={<Button type="primary" icon={<SendOutlined />} loading={sending} style={{ borderRadius: 14 }} />}
            disabled={sending}
            size="middle"
            style={{ borderRadius: 14 }}
          />
        </div>
        </>
        )}

        {tab === 'guide' && (
          <div style={{ flex: 1, minHeight: 0, overflow: 'auto', display: 'flex', flexDirection: 'column', background: '#fafbfc', padding: '8px 8px 12px' }}>
            {/* Phase 5a journey: progress bar above chapter content */}
            <JourneyProgressBar />

            <div style={{ flex: 1, minHeight: 0 }}>
              <ChapterPanel
                chapter={currentChapter}
                stats={guideStats.data}
                floating
                onPrev={retreat}
                onNext={advance}
              />
            </div>

            {/* Phase 5a journey: next-step card below chapter content */}
            <NextStepCard />
          </div>
        )}

        {tab === 'watch' && (
          <WatchPanel
            alerts={alerts}
            loading={alertsLoading}
            scanner={scanner}
            onAck={ack}
            onAction={async (a, alert) => {
              if (a.href) {
                navigate(a.href);
                onClose();
                return;
              }
              if (a.action === 'open_relax_modal') {
                const ctx = (alert?.context || {}) as {
                  proposals?: RelaxProposal[];
                  agent_name?: string;
                };
                const proposals = Array.isArray(ctx.proposals) ? ctx.proposals : [];
                if (proposals.length === 0 || !alert?.agent_id) {
                  antdMessage.error('No proposals on this alert');
                  return;
                }
                setRelaxModal({
                  alertId: alert.id,
                  agentId: alert.agent_id,
                  agentName: ctx.agent_name || alert.agent_id,
                  proposals,
                });
                return;
              }
              const res = await runAction(a, alert?.id);
              if (res.ok) {
                antdMessage.success(`${a.label} done`);
                if (alert) ack(alert.id);
              } else {
                antdMessage.error(res.message || `${a.label} failed`);
              }
            }}
          />
        )}
        <RelaxApprovalModal
          state={relaxModal}
          onClose={() => setRelaxModal(null)}
          onApplied={(alertId) => {
            ack(alertId);
            setRelaxModal(null);
          }}
        />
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
  return <span style={{ color: '#94a3b8' }}>Q is thinking{'.'.repeat(tick)}</span>;
}

interface FilterChipProps {
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
}

function FilterChip({ label, count, active, onClick }: FilterChipProps) {
  return (
    <button
      onClick={onClick}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 5,
        padding: '3px 9px', borderRadius: 999,
        background: active ? '#16a34a' : '#fff',
        color: active ? '#fff' : '#475569',
        border: `1px solid ${active ? '#16a34a' : '#e2e8f0'}`,
        cursor: 'pointer',
        fontSize: 11, fontWeight: 600,
        transition: 'all 0.12s',
      }}
    >
      <span>{label}</span>
      <span style={{
        background: active ? 'rgba(255,255,255,0.28)' : '#f1f5f9',
        color: active ? '#fff' : '#64748b',
        fontSize: 9, fontWeight: 700,
        padding: '1px 6px', borderRadius: 999, lineHeight: 1.4,
        minWidth: 16, textAlign: 'center',
      }}>{count}</span>
    </button>
  );
}

interface TabButtonProps {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
  badge?: number;
  unseen?: boolean;
}

function TabButton({ active, onClick, icon, label, badge, unseen }: TabButtonProps) {
  return (
    <button
      onClick={onClick}
      style={{
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '6px 12px', borderRadius: 12,
        background: active ? '#16a34a' : 'transparent',
        color: active ? '#fff' : '#475569',
        border: 'none', cursor: 'pointer',
        fontSize: 12, fontWeight: 600,
        transition: 'background 0.15s, color 0.15s',
      }}
    >
      {icon}
      <span>{label}</span>
      {typeof badge === 'number' && badge > 0 && (
        <span style={{
          background: unseen ? '#ef4444' : (active ? 'rgba(255,255,255,0.28)' : '#cbd5e1'),
          color: unseen ? '#fff' : (active ? '#fff' : '#0f172a'),
          fontSize: 10, fontWeight: 700,
          padding: '1px 7px', borderRadius: 999, lineHeight: 1.4,
          minWidth: 18, textAlign: 'center',
        }}>
          {badge > 99 ? '99+' : badge}
        </span>
      )}
    </button>
  );
}

const SEVERITY_TINT: Record<string, { bg: string; border: string; ribbon: string; text: string }> = {
  CRITICAL: { bg: '#fef2f2', border: '#fecaca', ribbon: '#dc2626', text: '#991b1b' },
  HIGH:     { bg: '#fff7ed', border: '#fed7aa', ribbon: '#ea580c', text: '#9a3412' },
  MEDIUM:   { bg: '#eff6ff', border: '#bfdbfe', ribbon: '#2563eb', text: '#1e3a8a' },
  LOW:      { bg: '#f0fdf4', border: '#bbf7d0', ribbon: '#16a34a', text: '#166534' },
  INFO:     { bg: '#f8fafc', border: '#e2e8f0', ribbon: '#64748b', text: '#334155' },
};

function relativeTime(iso: string | null): string {
  if (!iso) return '';
  const t = new Date(iso).getTime();
  const age = Math.max(0, (Date.now() - t) / 1000);
  if (age < 60) return `${Math.floor(age)}s ago`;
  if (age < 3600) return `${Math.floor(age / 60)}m ago`;
  if (age < 86400) return `${Math.floor(age / 3600)}h ago`;
  return `${Math.floor(age / 86400)}d ago`;
}

interface WatchPanelProps {
  alerts: MascotAlert[];
  loading: boolean;
  scanner: import('../api/types').RogueScannerStatus | null;
  onAck: (id: string) => Promise<void>;
  onAction: (a: AiQuickAction, alert?: MascotAlert) => Promise<void>;
}

function WatchPanel({ alerts, loading, scanner, onAck, onAction }: WatchPanelProps) {
  // v55.6 — derive unique BUs from current alerts so the filter chips
  // adapt to whatever's surfaced (no hardcoded BU list). Sorted with
  // most-frequent first so the noisiest BU shows up earlier in the row.
  const [selectedBu, setSelectedBu] = useState<string | null>(null);
  const bus = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const a of alerts) {
      const bu = ((a.context as { bu?: string } | null)?.bu || '').trim();
      if (!bu) continue;
      counts[bu] = (counts[bu] || 0) + 1;
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }, [alerts]);
  const filteredAlerts = useMemo(() => {
    if (!selectedBu) return alerts;
    return alerts.filter((a) => ((a.context as { bu?: string } | null)?.bu || '') === selectedBu);
  }, [alerts, selectedBu]);

  return (
    <div style={{ flex: 1, overflowY: 'auto', padding: '14px 16px', background: '#fafbfc' }}>
      {/* Scanner status banner */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8,
        padding: '8px 12px', marginBottom: 12,
        background: 'linear-gradient(135deg, rgba(34, 197, 94, 0.12) 0%, rgba(34, 197, 94, 0.05) 100%)',
        border: '1px solid rgba(34, 197, 94, 0.22)',
        borderRadius: 12,
        fontSize: 11, color: '#166534', fontWeight: 500,
      }}>
        <BellOutlined />
        <span>
          {scanner?.running === false
            ? 'Scanner offline'
            : scanner?.last_scan_age_seconds != null
              ? `Last scan ${scanner.last_scan_age_seconds}s ago · every ${scanner.interval_seconds}s`
              : 'Mythos warming up…'}
        </span>
        <span style={{ marginLeft: 'auto', color: '#475569', fontWeight: 600 }}>
          {selectedBu
            ? `${filteredAlerts.length}/${alerts.length} (${selectedBu})`
            : `${alerts.length} active`}
        </span>
      </div>

      {/* v55.6 — BU filter chips. Hidden when no BU labels yet. */}
      {bus.length > 1 && (
        <div style={{
          display: 'flex', flexWrap: 'wrap', gap: 6,
          padding: '0 2px 10px', alignItems: 'center',
        }}>
          <span style={{
            fontSize: 10, color: '#64748b', fontWeight: 600,
            letterSpacing: 0.4, textTransform: 'uppercase',
            marginRight: 4,
          }}>
            Filter
          </span>
          <FilterChip
            label="All"
            count={alerts.length}
            active={selectedBu === null}
            onClick={() => setSelectedBu(null)}
          />
          {bus.map(([bu, n]) => (
            <FilterChip
              key={bu}
              label={bu}
              count={n}
              active={selectedBu === bu}
              onClick={() => setSelectedBu(bu)}
            />
          ))}
        </div>
      )}

      {filteredAlerts.length === 0 && !loading && (
        <div style={{
          padding: '32px 16px', textAlign: 'center',
          color: '#64748b', fontSize: 12,
        }}>
          <div style={{ fontSize: 28, marginBottom: 8 }}>🟢</div>
          <div style={{ fontWeight: 600, color: '#0f172a', marginBottom: 4 }}>
            {selectedBu ? `No active alerts in ${selectedBu}.` : 'All clear.'}
          </div>
          <div>
            {selectedBu
              ? <button onClick={() => setSelectedBu(null)} style={{
                  background: 'none', border: 'none', color: '#16a34a',
                  cursor: 'pointer', fontSize: 12, padding: 0, textDecoration: 'underline',
                }}>Show all BUs</button>
              : `I'm watching. Nothing's misbehaving right now.`}
          </div>
        </div>
      )}

      {filteredAlerts.map((alert) => {
        const isDigest = alert.issue_type === 'morning_digest';
        const isRelax = alert.issue_type === 'relaxation_opportunity';
        const tint = SEVERITY_TINT[alert.severity] || SEVERITY_TINT.INFO;
        const nthToday = (alert.context as { nth_today?: number } | null)?.nth_today;
        // v59.6 — show which narration layer wrote this alert.
        // ollama (green) / groq (blue) / rules (grey) — operators
        // can tell at a glance whether they're seeing SLM narration
        // or the deterministic floor.
        const narrationProvider = (
          alert.context as { narration_provider?: string } | null
        )?.narration_provider;
        return (
          <div
            key={alert.id}
            style={{
              background: isDigest
                ? 'linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%)'
                : isRelax
                  ? 'linear-gradient(135deg, #fef3c7 0%, #fef9c3 100%)'
                  : '#fff',
              border: `1px solid ${isRelax ? '#fbbf24' : tint.border}`,
              borderLeft: `4px solid ${isRelax ? '#d97706' : tint.ribbon}`,
              borderRadius: 12,
              marginBottom: 10,
              boxShadow: '0 1px 3px rgba(15, 23, 42, 0.05)',
            }}
          >
            <div style={{ padding: '10px 14px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                {isDigest ? (
                  <span style={{
                    background: '#0f172a', color: '#fff',
                    fontSize: 9, fontWeight: 700, letterSpacing: 0.4,
                    padding: '2px 6px', borderRadius: 4,
                  }}>
                    📰 DIGEST
                  </span>
                ) : isRelax ? (
                  <span style={{
                    background: '#d97706', color: '#fff',
                    fontSize: 9, fontWeight: 700, letterSpacing: 0.4,
                    padding: '2px 6px', borderRadius: 4,
                  }}>
                    💡 LEARN
                  </span>
                ) : (
                  <span style={{
                    background: tint.ribbon, color: '#fff',
                    fontSize: 9, fontWeight: 700, letterSpacing: 0.4,
                    padding: '2px 6px', borderRadius: 4,
                  }}>
                    {alert.severity}
                  </span>
                )}
                <span style={{ fontSize: 12, fontWeight: 600, color: tint.text, flex: 1 }}>
                  {alert.title}
                </span>
                {!isDigest && typeof nthToday === 'number' && nthToday >= 2 && (
                  <Tooltip title={`${nthToday} occurrences since midnight UTC`}>
                    <span style={{
                      background: '#fde68a', color: '#92400e',
                      fontSize: 9, fontWeight: 700,
                      padding: '2px 6px', borderRadius: 999, lineHeight: 1.2,
                    }}>
                      ×{nthToday}
                    </span>
                  </Tooltip>
                )}
                {!isDigest && !isRelax && narrationProvider && (
                  <Tooltip
                    title={
                      narrationProvider === 'ollama'
                        ? 'Narrated by local Ollama SLM (gemma3:4b on this VM — no data egress)'
                        : narrationProvider === 'groq'
                          ? 'Narrated by Groq cloud SLM (Ollama unavailable — fell back to cloud)'
                          : 'Deterministic rule-based fallback (both Ollama and Groq are unreachable)'
                    }
                  >
                    <span style={{
                      background:
                        narrationProvider === 'ollama' ? '#dcfce7'
                          : narrationProvider === 'groq' ? '#dbeafe'
                            : '#e2e8f0',
                      color:
                        narrationProvider === 'ollama' ? '#166534'
                          : narrationProvider === 'groq' ? '#1e40af'
                            : '#475569',
                      fontSize: 9, fontWeight: 600, letterSpacing: 0.2,
                      padding: '2px 6px', borderRadius: 4, lineHeight: 1.2,
                    }}>
                      {narrationProvider}
                    </span>
                  </Tooltip>
                )}
                <span style={{ fontSize: 10, color: '#94a3b8' }}>
                  {relativeTime(alert.created_at)}
                </span>
              </div>
              <div style={{ fontSize: 12, color: '#475569', lineHeight: 1.5, marginBottom: alert.action_cta?.length ? 8 : 0 }}>
                {alert.message}
              </div>
              {alert.action_cta && alert.action_cta.length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                  {alert.action_cta.map((a, i) => (
                    <Button
                      key={i}
                      size="small"
                      type={i === 0 ? 'primary' : 'default'}
                      onClick={() => onAction(a, alert)}
                      style={{ fontSize: 11, borderRadius: 8 }}
                    >
                      {a.label}
                    </Button>
                  ))}
                  <Button
                    size="small"
                    type="text"
                    onClick={() => onAck(alert.id)}
                    style={{ fontSize: 11, borderRadius: 8, marginLeft: 'auto', color: '#94a3b8' }}
                  >
                    Dismiss
                  </Button>
                </div>
              )}
            </div>
          </div>
        );
      })}
      <style>{`
        @keyframes aegisPulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.4; }
        }
      `}</style>
    </div>
  );
}


// ── v56.3 / v58.1 — learning-summary header badge ───────────────────────

interface LearningSummary {
  active_genome: { version: number; promoted_at: string | null; promoted_by: string } | null;
  last_run: { id: string; trigger: string; best_fitness: number; started_at: string | null } | null;
  evolution_runs_30d: number;
  feedback_7d: { total: number; positive_signals: number; negative_signals: number; average_reward: number };
}

function learningBadge(s: LearningSummary | null): string | null {
  if (!s || !s.last_run || !s.last_run.started_at) return null;
  const ms = Date.now() - new Date(s.last_run.started_at).getTime();
  if (ms < 0) return null;
  const days = Math.floor(ms / 86_400_000);
  const hours = Math.floor((ms % 86_400_000) / 3_600_000);
  const mins = Math.floor((ms % 3_600_000) / 60_000);
  if (days > 0) return `evolved ${days}d ago`;
  if (hours > 0) return `evolved ${hours}h ago`;
  if (mins > 0) return `evolved ${mins}m ago`;
  return 'evolved just now';
}

function learningTooltip(s: LearningSummary | null): string {
  if (!s) return '';
  const lines: string[] = [];
  if (s.active_genome) {
    lines.push(`Active genome: v${s.active_genome.version} (${s.active_genome.promoted_by || 'seed'})`);
  }
  if (s.last_run) {
    lines.push(
      `Last run: ${s.last_run.trigger}, fitness ${s.last_run.best_fitness.toFixed(3)}`,
    );
  }
  if (s.evolution_runs_30d) {
    lines.push(`${s.evolution_runs_30d} run(s) in 30d`);
  }
  if (s.feedback_7d?.total) {
    lines.push(
      `7d feedback: +${s.feedback_7d.positive_signals} / -${s.feedback_7d.negative_signals}, avg ${s.feedback_7d.average_reward.toFixed(2)}`,
    );
  }
  return lines.join('\n');
}


// ── v58.0 — Relax approval modal ────────────────────────────────────────

interface RelaxProposal {
  control: string;
  action: 'advisory_mode' | 'autonomy_tier_downgrade' | 'cost_budget_halve';
  from?: string | number;
  to?: string | number;
  evidence?: Record<string, unknown>;
}

interface RelaxModalState {
  alertId: string;
  agentId: string;
  agentName: string;
  proposals: RelaxProposal[];
}

interface RelaxApprovalModalProps {
  state: RelaxModalState | null;
  onClose: () => void;
  onApplied: (alertId: string) => void;
}

function describeProposal(p: RelaxProposal): string {
  if (p.action === 'advisory_mode') {
    const ev = p.evidence || {};
    const n = (ev.firings_30d as number) ?? 0;
    const w = (ev.window_days as number) ?? 30;
    return `${p.control} → advisory mode (fired ${n}× in ${w} days)`;
  }
  if (p.action === 'autonomy_tier_downgrade') {
    return `${p.control} ${p.from ?? '?'} → ${p.to ?? '?'}`;
  }
  if (p.action === 'cost_budget_halve') {
    const ev = p.evidence || {};
    const util = (ev.recent_utilization_pct as number) ?? 0;
    return `${p.control} budget $${p.from ?? '?'} → $${p.to ?? '?'} (utilisation ${util}%)`;
  }
  return `${p.control} → ${p.action}`;
}

function RelaxApprovalModal({ state, onClose, onApplied }: RelaxApprovalModalProps) {
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (state) {
      setSelected(new Set(state.proposals.map((_, i) => i)));
    } else {
      setSelected(new Set());
    }
  }, [state]);

  if (!state) return null;

  const toggle = (i: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(i)) next.delete(i);
      else next.add(i);
      return next;
    });
  };

  const submit = async () => {
    const picked = state.proposals.filter((_, i) => selected.has(i));
    if (picked.length === 0) {
      antdMessage.warning('Pick at least one to approve');
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.post<{ applied: unknown[]; rejected: unknown[]; failed: unknown[] }>(
        `/api/agents/${state.agentId}/relax`,
        { proposals: picked },
      );
      const applied = res.data.applied?.length ?? 0;
      const failed = res.data.failed?.length ?? 0;
      const rejected = res.data.rejected?.length ?? 0;
      if (applied) antdMessage.success(`${applied} relaxation(s) applied`);
      if (failed) antdMessage.warning(`${failed} failed`);
      if (rejected) antdMessage.error(`${rejected} rejected (sacred-set guard)`);
      onApplied(state.alertId);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'request failed';
      antdMessage.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={true}
      title={`Relax controls on ${state.agentName}`}
      onCancel={onClose}
      onOk={submit}
      okText={`Apply ${selected.size} relaxation(s)`}
      okButtonProps={{ disabled: selected.size === 0, loading: submitting }}
      cancelText="Cancel"
      width={520}
    >
      <div style={{ fontSize: 12, color: '#64748b', marginBottom: 12 }}>
        Pick which relaxations to apply. Sacred controls (PII, Injection,
        Hallucination, Compliance, Fairness on financial BUs) are never offered.
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {state.proposals.map((p, i) => (
          <label
            key={i}
            style={{
              display: 'flex', alignItems: 'flex-start', gap: 8,
              padding: '8px 10px', borderRadius: 8,
              border: `1px solid ${selected.has(i) ? '#fbbf24' : '#e2e8f0'}`,
              background: selected.has(i) ? '#fffbeb' : '#fff',
              cursor: 'pointer',
            }}
          >
            <Checkbox checked={selected.has(i)} onChange={() => toggle(i)} />
            <span style={{ fontSize: 12, color: '#0f172a', lineHeight: 1.4 }}>
              {describeProposal(p)}
            </span>
          </label>
        ))}
      </div>
    </Modal>
  );
}
