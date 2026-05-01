/**
 * NextStepCard — bottom-of-Guide-tab "next action" CTA (Phase 5a).
 *
 * Renders the current journey step with an action button:
 *   - GUIDED   → "Continue: <title>" — navigates with ?q=help&tab=guide so
 *                the chapter pages auto-open Q's Guide tab on the right
 *                chapter, where the user can click 🪄 to run the smart-
 *                interview.
 *   - DIRECTED → "Open <href>" — straight navigation to the page where
 *                the user does the action manually.
 *   - AUTO     → "Run this now" — POSTs to a Q action endpoint (Phase 5b+).
 *                Phase 5a doesn't have any AUTO steps so this is a
 *                placeholder branch.
 *
 * Hidden when journey is complete, when there's no active journey, or
 * when the user has dismissed the journey UI for this session.
 */
import { useNavigate } from 'react-router-dom';
import { Button, Tag, Tooltip } from 'antd';
import {
  ArrowRightOutlined,
  CheckCircleFilled,
  RocketOutlined,
} from '@ant-design/icons';
import { useJourneyStore } from '../../store/useJourneyStore';
import { useGuideStore, type InterviewChapter } from '../../store/useGuideStore';

const INTERVIEW_CHAPTER_VALUES: Set<string> = new Set([
  'onboard', 'organization-setup', 'access-setup',
]);

const TYPE_LABELS: Record<string, string> = {
  guided: 'Q will walk you through',
  directed: 'Open the page to do this',
  auto: 'Q can do this for you',
};

export default function NextStepCard() {
  const navigate = useNavigate();
  const state = useJourneyStore((s) => s.state);
  const dismissed = useJourneyStore((s) => s.dismissed);
  const setActiveTab = useGuideStore((s) => s.setActiveTab);
  const setInterviewChapter = useGuideStore((s) => s.setInterviewChapter);

  if (dismissed || !state || state.error || state.total_count === 0) return null;

  // Journey complete — render a small celebration card instead.
  if (state.complete) {
    return (
      <div
        style={{
          background: 'rgba(34, 197, 94, 0.08)',
          border: '1px solid rgba(34, 197, 94, 0.4)',
          borderRadius: 8,
          padding: 12,
          marginTop: 10,
          textAlign: 'center',
        }}
      >
        <div style={{ fontSize: 18, marginBottom: 4 }}>🎉</div>
        <div style={{ fontSize: 12, fontWeight: 700, color: '#15803d' }}>
          {state.title} — done
        </div>
        <div style={{ fontSize: 11, color: '#475569', marginTop: 4 }}>
          Your first governed AI agent is live. Next journey?
        </div>
      </div>
    );
  }

  const currentStep = state.steps[state.current_step_index];
  if (!currentStep) return null;

  const handleContinue = () => {
    if (currentStep.type === 'guided' && currentStep.interview_chapter) {
      // Phase 5b: open the interview directly inside the Guide tab via
      // useGuideStore.interviewChapter. ChapterPanel reads the store and
      // renders QSmartInterview when it's set, regardless of which
      // chapter card is currently selected. No page navigation — the
      // user stays on whatever page they were on, which keeps context
      // and avoids a flash of unrelated chapter content.
      const ic = currentStep.interview_chapter;
      if (INTERVIEW_CHAPTER_VALUES.has(ic)) {
        setActiveTab('guide');
        setInterviewChapter(ic as InterviewChapter);
      } else {
        // Unknown interview chapter — fall through to navigation.
        navigate(currentStep.href);
      }
    } else {
      // DIRECTED or AUTO without interview: just go to the page.
      navigate(currentStep.href);
    }
  };

  const buttonLabel =
    currentStep.type === 'auto'
      ? `Run: ${currentStep.title}`
      : currentStep.type === 'guided'
        ? `Continue: ${currentStep.title}`
        : `Open ${currentStep.title}`;

  return (
    <div
      style={{
        background: 'rgba(99, 102, 241, 0.06)',
        border: '1px dashed rgba(99, 102, 241, 0.5)',
        borderRadius: 8,
        padding: 12,
        marginTop: 10,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
        <RocketOutlined style={{ color: '#6366f1', fontSize: 12 }} />
        <span style={{ fontSize: 11, fontWeight: 700, color: '#6366f1' }}>
          Next step in your journey
        </span>
        <Tag color="default" style={{ margin: 0, fontSize: 10 }}>
          {currentStep.type}
        </Tag>
        {state.steps.slice(0, state.current_step_index).length > 0 && (
          <Tag
            icon={<CheckCircleFilled />}
            color="green"
            style={{ margin: 0, fontSize: 10 }}
          >
            {state.completed_count} done
          </Tag>
        )}
      </div>

      <div style={{ fontSize: 13, fontWeight: 600, color: '#0f172a', marginBottom: 4 }}>
        {currentStep.title}
      </div>
      <div style={{ fontSize: 11, color: '#475569', lineHeight: 1.5, marginBottom: 8 }}>
        {currentStep.summary}
      </div>

      <Tooltip title={TYPE_LABELS[currentStep.type] || ''}>
        <Button
          type="primary"
          icon={<ArrowRightOutlined />}
          onClick={handleContinue}
          block
          style={{
            background: '#6366f1',
            borderColor: '#6366f1',
            fontWeight: 600,
          }}
        >
          {buttonLabel}
        </Button>
      </Tooltip>
    </div>
  );
}
