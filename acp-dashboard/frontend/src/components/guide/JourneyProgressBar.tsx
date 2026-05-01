/**
 * JourneyProgressBar — top-of-Guide-tab progress indicator (Phase 5a).
 *
 * Shows: journey title, "Step N of M", a row of checked/unchecked
 * step pips, and the current step's title. Compact (~50px tall) so it
 * doesn't crowd the chapter content below.
 *
 * Hidden when no active journey, when the user has dismissed the
 * journey UI for this session, or when the state fetch errored.
 */
import { useEffect } from 'react';
import { Tag, Tooltip } from 'antd';
import {
  CheckCircleFilled,
  ClockCircleFilled,
  CloseOutlined,
  ThunderboltFilled,
} from '@ant-design/icons';
import api from '../../api/client';
import { useJourneyStore, type JourneyState } from '../../store/useJourneyStore';

const POLL_MS = 30_000;

export default function JourneyProgressBar() {
  const activeJourneyId = useJourneyStore((s) => s.activeJourneyId);
  const state = useJourneyStore((s) => s.state);
  const dismissed = useJourneyStore((s) => s.dismissed);
  const setState = useJourneyStore((s) => s.setState);
  const dismiss = useJourneyStore((s) => s.dismiss);

  useEffect(() => {
    if (dismissed) return;
    let cancelled = false;
    const fetchState = async () => {
      try {
        const r = await api.get<JourneyState>(
          `/api/ai/q/journey/${activeJourneyId}/state`,
        );
        if (!cancelled) setState(r.data);
      } catch {
        // Silent — bar just doesn't render. Don't spam the user with
        // toasts for a background poll.
      }
    };
    void fetchState();
    const id = setInterval(fetchState, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [activeJourneyId, dismissed, setState]);

  if (dismissed || !state || state.error || state.total_count === 0) {
    return null;
  }

  const currentStep = state.steps[state.current_step_index];

  return (
    <div
      style={{
        background: 'rgba(99, 102, 241, 0.06)',
        border: '1px solid rgba(99, 102, 241, 0.25)',
        borderRadius: 8,
        padding: '8px 12px',
        marginBottom: 10,
        position: 'relative',
      }}
    >
      <button
        type="button"
        onClick={dismiss}
        title="Dismiss for this session"
        style={{
          position: 'absolute',
          top: 4,
          right: 4,
          background: 'transparent',
          border: 'none',
          cursor: 'pointer',
          color: '#94a3b8',
          fontSize: 11,
          padding: 4,
        }}
      >
        <CloseOutlined />
      </button>

      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
        <ThunderboltFilled style={{ color: '#6366f1', fontSize: 12 }} />
        <span style={{ fontSize: 11, fontWeight: 700, color: '#0f172a' }}>
          {state.title}
        </span>
        <Tag color="blue" style={{ margin: 0, fontSize: 10 }}>
          Step {Math.min(state.current_step_index + 1, state.total_count)} of {state.total_count}
        </Tag>
        {state.complete && (
          <Tag color="green" style={{ margin: 0, fontSize: 10 }}>
            ✓ complete
          </Tag>
        )}
      </div>

      {/* Step pips */}
      <div style={{ display: 'flex', gap: 4, marginBottom: 6 }}>
        {state.steps.map((step) => (
          <Tooltip
            key={step.id}
            title={
              <div>
                <div style={{ fontWeight: 700 }}>{step.title}</div>
                <div style={{ fontSize: 11, marginTop: 2 }}>{step.summary}</div>
              </div>
            }
          >
            <div
              style={{
                flex: 1,
                height: 6,
                borderRadius: 3,
                background:
                  step.status === 'done'
                    ? '#22c55e'
                    : step.status === 'in_progress'
                      ? '#6366f1'
                      : 'rgba(15, 23, 42, 0.12)',
                cursor: 'help',
              }}
            />
          </Tooltip>
        ))}
      </div>

      {/* Current step label */}
      {!state.complete && currentStep && (
        <div style={{ fontSize: 11, color: '#475569', display: 'flex', alignItems: 'center', gap: 4 }}>
          <ClockCircleFilled style={{ color: '#6366f1', fontSize: 10 }} />
          <span>Now: <strong>{currentStep.title}</strong></span>
        </div>
      )}
      {state.complete && (
        <div style={{ fontSize: 11, color: '#15803d', display: 'flex', alignItems: 'center', gap: 4 }}>
          <CheckCircleFilled style={{ color: '#22c55e', fontSize: 10 }} />
          <span>All steps complete — your first agent is governed.</span>
        </div>
      )}
    </div>
  );
}
