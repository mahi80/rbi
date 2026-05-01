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
import { useEffect, useState } from 'react';
import { Select, Tag, Tooltip } from 'antd';
import {
  CheckCircleFilled,
  ClockCircleFilled,
  CloseOutlined,
  ThunderboltFilled,
  BulbOutlined,
} from '@ant-design/icons';
import api from '../../api/client';
import { useJourneyStore, type JourneyState } from '../../store/useJourneyStore';

interface JourneySummary {
  id: string;
  title: string;
  description: string;
  step_count: number;
}

interface SuggestedJourney {
  journey_id: string | null;
  reason: string;
}

const POLL_MS = 30_000;

export default function JourneyProgressBar() {
  const activeJourneyId = useJourneyStore((s) => s.activeJourneyId);
  const state = useJourneyStore((s) => s.state);
  const dismissed = useJourneyStore((s) => s.dismissed);
  const setState = useJourneyStore((s) => s.setState);
  const setActiveJourney = useJourneyStore((s) => s.setActiveJourney);
  const dismiss = useJourneyStore((s) => s.dismiss);
  // Phase 5d: full list of journeys + suggested journey for the picker
  // and the inline suggestion nudge.
  const [allJourneys, setAllJourneys] = useState<JourneySummary[]>([]);
  const [suggested, setSuggested] = useState<SuggestedJourney | null>(null);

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

  // Phase 5d: fetch the journey list once + suggested-journey on a
  // slower cadence (only changes when org state shifts substantially).
  useEffect(() => {
    if (dismissed) return;
    let cancelled = false;
    const fetchMeta = async () => {
      try {
        const [list, sugg] = await Promise.all([
          api.get<{ journeys: JourneySummary[] }>('/api/ai/q/journey'),
          api.get<SuggestedJourney>('/api/ai/q/journey/suggest'),
        ]);
        if (cancelled) return;
        setAllJourneys(list.data?.journeys || []);
        setSuggested(sugg.data);
      } catch {
        // Silent
      }
    };
    void fetchMeta();
    const id = setInterval(fetchMeta, 5 * 60 * 1000);  // 5 min
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [dismissed]);

  if (dismissed || !state || state.error || state.total_count === 0) {
    return null;
  }

  const isSuggestionDifferent =
    suggested?.journey_id && suggested.journey_id !== activeJourneyId;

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
        {/* Journey picker — when more than one journey exists, render
            as a Select; otherwise plain title. */}
        {allJourneys.length > 1 ? (
          <Select
            value={activeJourneyId}
            onChange={(v) => setActiveJourney(v)}
            size="small"
            variant="borderless"
            style={{
              fontSize: 11,
              fontWeight: 700,
              color: '#0f172a',
              minWidth: 0,
              padding: 0,
            }}
            popupMatchSelectWidth={false}
            options={allJourneys.map((j) => ({
              value: j.id,
              label: j.title,
            }))}
          />
        ) : (
          <span style={{ fontSize: 11, fontWeight: 700, color: '#0f172a' }}>
            {state.title}
          </span>
        )}
        <Tag color="blue" style={{ margin: 0, fontSize: 10 }}>
          Step {Math.min(state.current_step_index + 1, state.total_count)} of {state.total_count}
        </Tag>
        {state.complete && (
          <Tag color="green" style={{ margin: 0, fontSize: 10 }}>
            ✓ complete
          </Tag>
        )}
      </div>

      {/* Phase 5d: inline suggestion nudge — only shows when Q's
          suggested journey differs from the user's active choice. */}
      {isSuggestionDifferent && suggested?.journey_id && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 4,
            padding: '4px 6px',
            borderRadius: 4,
            background: 'rgba(245, 158, 11, 0.1)',
            border: '1px solid rgba(245, 158, 11, 0.4)',
            marginBottom: 6,
            fontSize: 11,
            cursor: 'pointer',
          }}
          onClick={() => setActiveJourney(suggested.journey_id as string)}
          title={suggested.reason}
        >
          <BulbOutlined style={{ color: '#f59e0b', fontSize: 11 }} />
          <span style={{ color: '#92400e' }}>
            <b>Q suggests:</b>{' '}
            {allJourneys.find((j) => j.id === suggested.journey_id)?.title
              || suggested.journey_id}
            {' '}— {suggested.reason}
          </span>
        </div>
      )}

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
