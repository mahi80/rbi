/**
 * MascotSpeechBubble — push-mode alert card anchored above the FloatingMascot.
 *
 * Displays a single SLM-generated alert (severity pill + one-line message +
 * quick-action buttons). Supports an auto-dismiss timer for LOW/INFO alerts
 * and a manual queue count chip when more events are waiting.
 */
import { useEffect, useMemo, useState } from 'react';
import type { AiAlert, AiQuickAction } from '../api/types';

interface Props {
  alert: AiAlert | null;
  loading: boolean;
  pendingCount?: number;
  onDismiss: () => void;
  onQuickAction: (action: AiQuickAction) => void;
}

const SEVERITY_COLORS: Record<AiAlert['severity'], { bg: string; fg: string; border: string }> = {
  CRITICAL: { bg: '#fee2e2', fg: '#991b1b', border: '#dc2626' },
  HIGH:     { bg: '#fef3c7', fg: '#92400e', border: '#f59e0b' },
  MEDIUM:   { bg: '#dbeafe', fg: '#1e40af', border: '#3b82f6' },
  LOW:      { bg: '#dcfce7', fg: '#166534', border: '#22c55e' },
  INFO:     { bg: '#f3f4f6', fg: '#374151', border: '#9ca3af' },
};

const AUTO_DISMISS_MS: Partial<Record<AiAlert['severity'], number>> = {
  LOW: 15000,
  INFO: 15000,
};

function useTypingText(full: string, speed = 20): string {
  const [shown, setShown] = useState('');
  useEffect(() => {
    setShown('');
    if (!full) return;
    let i = 0;
    const id = setInterval(() => {
      i += 1;
      setShown(full.slice(0, i));
      if (i >= full.length) clearInterval(id);
    }, speed);
    return () => clearInterval(id);
  }, [full, speed]);
  return shown;
}

export default function MascotSpeechBubble({
  alert, loading, pendingCount = 0, onDismiss, onQuickAction,
}: Props) {
  const typing = useTypingText(alert?.message || '', 22);

  // Auto-dismiss for low-severity alerts
  useEffect(() => {
    if (!alert) return;
    const ms = AUTO_DISMISS_MS[alert.severity];
    if (!ms) return;
    const t = setTimeout(onDismiss, ms);
    return () => clearTimeout(t);
  }, [alert, onDismiss]);

  const sev = alert?.severity ?? 'INFO';
  const colors = SEVERITY_COLORS[sev];

  const shown = useMemo(() => (loading || !alert ? '...' : typing), [loading, alert, typing]);

  if (!alert && !loading) return null;

  return (
    <div
      style={{
        position: 'fixed',
        bottom: 150,
        right: 24,
        width: 320,
        background: '#fff',
        borderRadius: 14,
        boxShadow: '0 8px 32px rgba(0,0,0,0.2)',
        border: `1.5px solid ${colors.border}`,
        zIndex: 1001,
        fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
        overflow: 'hidden',
      }}
      role="dialog"
      aria-label="AEGIS alert"
    >
      {/* Header */}
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '10px 14px', borderBottom: `1px solid ${colors.border}33`,
        background: colors.bg,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{
            background: colors.border, color: '#fff',
            padding: '2px 8px', borderRadius: 999,
            fontSize: 10, fontWeight: 700, letterSpacing: 0.5,
          }}>
            {sev}
          </span>
          <span style={{ fontSize: 12, fontWeight: 600, color: colors.fg }}>
            AEGIS · {alert?.issue_type || 'monitoring'}
          </span>
        </div>
        <button
          onClick={onDismiss}
          aria-label="Dismiss"
          style={{
            background: 'transparent', border: 'none', cursor: 'pointer',
            color: colors.fg, fontSize: 16, lineHeight: 1, padding: 2,
          }}
        >×</button>
      </div>

      {/* Body */}
      <div style={{ padding: '12px 14px' }}>
        <div style={{
          fontSize: 13, color: '#111827', lineHeight: 1.5,
          minHeight: 36,
        }}>
          {loading && !alert ? <TypingDots /> : shown}
        </div>

        {alert?.action && (
          <div style={{
            fontSize: 11, color: '#6b7280', marginTop: 8,
            fontStyle: 'italic',
          }}>
            → {alert.action}
          </div>
        )}
      </div>

      {/* Quick actions */}
      {alert?.quick_actions && alert.quick_actions.length > 0 && (
        <div style={{
          display: 'flex', gap: 6, flexWrap: 'wrap',
          padding: '0 14px 12px',
        }}>
          {alert.quick_actions.slice(0, 3).map((a, i) => (
            <button
              key={i}
              onClick={() => onQuickAction(a)}
              style={{
                background: i === 0 ? colors.border : '#fff',
                color: i === 0 ? '#fff' : colors.fg,
                border: `1px solid ${colors.border}`,
                padding: '5px 10px',
                borderRadius: 8,
                fontSize: 11, fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              {a.label}
            </button>
          ))}
        </div>
      )}

      {/* Queue badge */}
      {pendingCount > 0 && (
        <div style={{
          fontSize: 10, color: '#6b7280',
          padding: '6px 14px',
          borderTop: '1px solid #e5e7eb',
          background: '#f9fafb',
          textAlign: 'right',
        }}>
          +{pendingCount} more queued
        </div>
      )}
    </div>
  );
}

function TypingDots() {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTick((t) => (t + 1) % 4), 350);
    return () => clearInterval(id);
  }, []);
  const dots = '.'.repeat(tick);
  return <span style={{ color: '#9ca3af' }}>AEGIS is thinking{dots}</span>;
}
