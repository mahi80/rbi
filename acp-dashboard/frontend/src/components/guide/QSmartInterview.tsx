/**
 * QSmartInterview — chat-bubble interview that turns 3-5 answers into a
 * complete onboarding draft. Replaces the Onboard chapter's panel content
 * when the user clicks "🪄 Help me configure".
 *
 * Phase 1 flow:
 *   1. POST /api/ai/q/smart-interview with the running turns array.
 *   2. Backend returns either {done:false, question} → render bubble + pills,
 *      or {done:true, result} → render the synthesized profile + Apply button.
 *   3. Apply writes draft to useOnboardingDraft store and navigates to /onboard.
 *
 * The conversation is local React state — backend is stateless beyond the
 * question state machine. A "Skip — I'll fill it myself" escape hatch is
 * always visible so the user is never trapped in the interview.
 */
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, Input, Spin, Tag, message } from 'antd';
import {
  ArrowLeftOutlined,
  CheckCircleFilled,
  SendOutlined,
  StopOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import api from '../../api/client';
import { useOnboardingDraft, type OnboardingDraft, type DraftReason } from '../../store/useOnboardingDraft';
import { useOrgDraft, type OrgDraft } from '../../store/useOrgDraft';
import { useAccessDraft, type AccessDraft } from '../../store/useAccessDraft';
import { useAiPolicyDraft, type AiPolicyDraft } from '../../store/useAiPolicyDraft';
import { useAuth } from '../../api/hooks/useAuth';

interface QuestionOption {
  value: string | boolean;
  label: string;
  hint?: string;
}

interface InterviewQuestion {
  id: string;
  prompt: string;
  placeholder: string | null;
  options: QuestionOption[] | null;
  kind: 'text' | 'pill';
}

interface InterviewTurn {
  question_id: string;
  // string/boolean for user-facing answers; number for swarm subagent_count;
  // string[] used internally for synthetic seed turns (e.g. jurisdictions
  // pulled from the org draft on ai-policy chapter mount).
  answer: string | boolean | number | string[];
}

/** Phase 3: result shape is union — onboarding fields OR org-setup fields,
 *  depending on chapter. The component renders a chapter-specific
 *  ResultCard so the right fields show up.
 *  Phase 4: self_review (residual WARN/INFO from Q's double-check) and
 *  applied_fixes (BLOCKs Q auto-corrected before showing the
 *  recommendation) flow through. */
interface SelfReviewCard {
  severity: 'block' | 'warn' | 'info';
  code: string;
  field: string;
  message: string;
}

interface SynthesizerResult {
  blocked: boolean;
  block_reason: string | null;
  profile: string | null;
  proposed_config: OnboardingDraft & OrgDraft & AccessDraft & AiPolicyDraft;
  reasoning: DraftReason[];
  annex_iii_match: string | null;
  needs_eu_wizard: boolean;
  self_review?: SelfReviewCard[];
  applied_fixes?: SelfReviewCard[];
  error?: string;
}

interface InterviewStep {
  done: boolean;
  question?: InterviewQuestion;
  result?: SynthesizerResult;
}

interface Props {
  /** Called when the user wants to bail out of the interview and go back
   *  to the chapter view (or close the panel). */
  onExit: () => void;
  /** Which chapter the interview drives. Selects the question tree on
   *  the backend and the destination + draft store on Apply. Default
   *  is "onboard" for backward compat. */
  chapter?: 'onboard' | 'organization-setup' | 'access-setup' | 'ai-policy';
}

const PROFILE_COLOR: Record<string, string> = {
  smooth: '#22c55e',
  standard: '#f59e0b',
  strict: '#dc2626',
};

const PROFILE_LABEL: Record<string, string> = {
  smooth: 'Smooth',
  standard: 'Standard',
  strict: 'Strict',
};

export default function QSmartInterview({ onExit, chapter = 'onboard' }: Props) {
  const navigate = useNavigate();
  const setOnboardDraft = useOnboardingDraft((s) => s.setDraft);
  const setOrgDraft = useOrgDraft((s) => s.setDraft);
  const setAccessDraft = useAccessDraft((s) => s.setDraft);
  const setAiPolicyDraft = useAiPolicyDraft((s) => s.setDraft);
  // Phase 5b: pull self_email from auth so the synthesizer can seed
  // the operator as initial admin without asking. useAuth wraps a
  // tanstack query — drill into data.user.email; quietly degrades
  // to empty string if auth context isn't available yet.
  const auth = useAuth();
  const selfEmail = auth?.data?.user?.email || '';
  // Phase 5c: pull org context (name + jurisdictions) from the org
  // draft if available, so the AI Policy interview doesn't have to
  // re-ask information the operator already provided in step 1.
  const orgDraftSnap = useOrgDraft((s) => s.draft);
  const orgName = orgDraftSnap?.organization_name || '';
  const orgJurisdictions = orgDraftSnap?.compliance_frameworks || [];
  const [turns, setTurns] = useState<InterviewTurn[]>([]);
  const [pendingQuestion, setPendingQuestion] = useState<InterviewQuestion | null>(null);
  const [result, setResult] = useState<SynthesizerResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [textInput, setTextInput] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);

  // Kick off the conversation on mount — backend returns Q1.
  // For access-setup we seed self_email; for ai-policy we seed org
  // context (name + jurisdictions) from the org draft if available.
  // Both use synthetic first turns that the state machine ignores —
  // the synthesizer reads them at the end.
  useEffect(() => {
    const initialTurns: InterviewTurn[] = [];
    if (chapter === 'access-setup' && selfEmail) {
      initialTurns.push({ question_id: 'self_email', answer: selfEmail });
    }
    if (chapter === 'ai-policy') {
      if (orgName) {
        initialTurns.push({ question_id: 'organization_name', answer: orgName });
      }
      if (orgJurisdictions.length > 0) {
        // Pass as a synthetic turn — backend's _turns_to_answers will
        // drop it into the answer dict for synthesize_ai_policy(),
        // which accepts list[str] for jurisdictions.
        initialTurns.push({ question_id: 'jurisdictions', answer: orgJurisdictions });
      }
    }
    setTurns(initialTurns);
    void postNext(initialTurns);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chapter]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [turns, result, pendingQuestion]);

  async function postNext(currentTurns: InterviewTurn[]) {
    setLoading(true);
    try {
      const r = await api.post<InterviewStep>('/api/ai/q/smart-interview', {
        turns: currentTurns,
        chapter,
      });
      const step = r.data;
      if (step.done && step.result) {
        setResult(step.result);
        setPendingQuestion(null);
      } else if (step.question) {
        setPendingQuestion(step.question);
        setResult(null);
      }
    } catch {
      message.error("Q's interview engine is offline — try again or fill the form yourself.");
    }
    setLoading(false);
  }

  function answer(value: string | boolean) {
    if (!pendingQuestion) return;
    const newTurns = [...turns, { question_id: pendingQuestion.id, answer: value }];
    setTurns(newTurns);
    setTextInput('');
    void postNext(newTurns);
  }

  function applyDraftAndNavigate() {
    if (!result || result.blocked || !result.profile) return;
    if (chapter === 'organization-setup') {
      setOrgDraft(result.proposed_config as OrgDraft, result.reasoning, result.profile);
      message.success('Q drafted your organisation config. Review and save.');
      // Clear interview state from store so reopening Guide tab shows
      // the chapter view, not a stale interview result.
      onExit();
      navigate('/organization?from=q-interview');
    } else if (chapter === 'access-setup') {
      setAccessDraft(result.proposed_config as AccessDraft, result.reasoning, result.profile);
      message.success("Q drafted your access setup. Review and apply on /admin/users.");
      onExit();
      navigate('/admin/users?from=q-interview');
    } else if (chapter === 'ai-policy') {
      setAiPolicyDraft(result.proposed_config as AiPolicyDraft, result.reasoning, result.profile);
      message.success("Q drafted your AI policy. Review and submit for board approval on /ai-policy.");
      onExit();
      navigate('/ai-policy?from=q-interview');
    } else {
      setOnboardDraft(result.proposed_config as OnboardingDraft, result.reasoning, result.profile, {
        needsEuWizard: result.needs_eu_wizard,
        annexIiiMatch: result.annex_iii_match,
      });
      message.success('Q drafted your config. Review and submit.');
      onExit();
      navigate('/onboard?from=q-interview');
    }
  }

  return (
    <div
      ref={scrollRef}
      style={{
        height: '100%',
        overflowY: 'auto',
        padding: '14px 18px 18px',
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
        background: 'transparent',
      }}
    >
      {/* Header strip */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          paddingBottom: 8,
          borderBottom: '1px solid rgba(15, 23, 42, 0.08)',
        }}
      >
        <Button
          type="text"
          size="small"
          icon={<ArrowLeftOutlined />}
          onClick={onExit}
          style={{ color: '#475569' }}
        >
          Back
        </Button>
        <div style={{ flex: 1, fontSize: 12, fontWeight: 600, color: '#0f172a' }}>
          <ThunderboltOutlined style={{ color: '#6366f1', marginRight: 6 }} />
          Q is configuring your agent
        </div>
      </div>

      {/* Past turns */}
      {turns.map((t, i) => (
        <TurnBubble key={i} turn={t} />
      ))}

      {/* Pending question */}
      {pendingQuestion && (
        <QBubble question={pendingQuestion}>
          {pendingQuestion.kind === 'pill' && pendingQuestion.options && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 10 }}>
              {pendingQuestion.options.map((opt, i) => (
                <Button
                  key={i}
                  block
                  onClick={() => answer(opt.value)}
                  style={{
                    height: 'auto',
                    padding: '8px 12px',
                    textAlign: 'left',
                    whiteSpace: 'normal',
                    border: '1px solid rgba(99, 102, 241, 0.3)',
                    background: 'rgba(99, 102, 241, 0.06)',
                  }}
                  disabled={loading}
                >
                  <div style={{ fontWeight: 600, color: '#0f172a' }}>{opt.label}</div>
                  {opt.hint && (
                    <div style={{ fontSize: 11, color: '#64748b', marginTop: 2 }}>
                      {opt.hint}
                    </div>
                  )}
                </Button>
              ))}
            </div>
          )}
          {pendingQuestion.kind === 'text' && (
            <div style={{ marginTop: 10 }}>
              <Input.TextArea
                value={textInput}
                onChange={(e) => setTextInput(e.target.value)}
                placeholder={pendingQuestion.placeholder || 'Type your answer…'}
                autoSize={{ minRows: 2, maxRows: 4 }}
                onPressEnter={(e) => {
                  if (!e.shiftKey) {
                    e.preventDefault();
                    if (textInput.trim()) answer(textInput.trim());
                  }
                }}
                disabled={loading}
              />
              <Button
                type="primary"
                icon={<SendOutlined />}
                onClick={() => textInput.trim() && answer(textInput.trim())}
                disabled={!textInput.trim() || loading}
                style={{ marginTop: 6 }}
                block
              >
                Send
              </Button>
            </div>
          )}
        </QBubble>
      )}

      {/* Loading */}
      {loading && !pendingQuestion && !result && (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 16 }}>
          <Spin />
        </div>
      )}

      {/* Final synthesis */}
      {result && (
        <ResultCard
          result={result}
          chapter={chapter}
          onApply={applyDraftAndNavigate}
        />
      )}

      {/* Always-visible escape hatch */}
      <div style={{ marginTop: 'auto', paddingTop: 12 }}>
        <Button
          type="text"
          size="small"
          block
          icon={<StopOutlined />}
          onClick={onExit}
          style={{ color: '#94a3b8', fontSize: 11 }}
        >
          Skip — I'll fill the form myself
        </Button>
      </div>
    </div>
  );
}

// ── Sub-components ──────────────────────────────────────────────────────

function QBubble({
  question,
  children,
}: {
  question: InterviewQuestion;
  children?: React.ReactNode;
}) {
  return (
    <div
      style={{
        background: 'rgba(99, 102, 241, 0.08)',
        border: '1px solid rgba(99, 102, 241, 0.25)',
        borderRadius: 10,
        padding: '12px 14px',
        animation: 'qFadeIn 240ms ease-out',
      }}
    >
      <div style={{ fontSize: 11, color: '#6366f1', fontWeight: 700, marginBottom: 4 }}>
        Q asks
      </div>
      <div style={{ color: '#0f172a', fontSize: 13, lineHeight: 1.5 }}>{question.prompt}</div>
      {children}
      <style>{`
        @keyframes qFadeIn {
          from { opacity: 0; transform: translateY(6px); }
          to { opacity: 1; transform: translateY(0); }
        }
      `}</style>
    </div>
  );
}

function TurnBubble({ turn }: { turn: InterviewTurn }) {
  const display =
    typeof turn.answer === 'boolean'
      ? turn.answer
        ? 'Public-facing'
        : 'Internal only'
      : String(turn.answer);
  return (
    <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
      <div
        style={{
          background: '#0f172a',
          color: '#fff',
          padding: '6px 12px',
          borderRadius: 14,
          fontSize: 12,
          maxWidth: '85%',
        }}
      >
        {display}
      </div>
    </div>
  );
}

function ResultCard({
  result,
  chapter,
  onApply,
}: {
  result: SynthesizerResult;
  chapter: 'onboard' | 'organization-setup' | 'access-setup' | 'ai-policy';
  onApply: () => void;
}) {
  if (result.blocked) {
    return (
      <div
        style={{
          background: 'rgba(220, 38, 38, 0.08)',
          border: '1px solid rgba(220, 38, 38, 0.4)',
          borderRadius: 10,
          padding: 14,
        }}
      >
        <div style={{ fontWeight: 700, color: '#dc2626', marginBottom: 6 }}>
          🚫 Q can't recommend a config
        </div>
        <div style={{ fontSize: 12, color: '#0f172a', lineHeight: 1.5 }}>
          {result.block_reason}
        </div>
      </div>
    );
  }

  if (!result.profile) return null;

  const cfg = result.proposed_config;
  const profileColor =
    chapter === 'organization-setup'
    || chapter === 'access-setup'
    || chapter === 'ai-policy'
      ? '#6366f1'
      : (PROFILE_COLOR[result.profile] || '#6366f1');
  const profileLabel =
    chapter === 'organization-setup'
      ? `${result.profile} org`
      : chapter === 'access-setup'
        ? `${result.profile} access`
        : chapter === 'ai-policy'
          ? `${result.profile} policy`
          : (PROFILE_LABEL[result.profile] || result.profile);
  const controlsCount = cfg.enabled_controls?.length ?? 0;

  return (
    <div
      style={{
        background: 'rgba(99, 102, 241, 0.06)',
        border: `2px solid ${profileColor}`,
        borderRadius: 10,
        padding: 14,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <Tag color={profileColor} style={{ fontWeight: 700, margin: 0 }}>
          {profileLabel}{chapter === 'onboard' ? ' profile' : ''}
        </Tag>
        <span style={{ fontSize: 11, color: '#64748b' }}>
          Q's recommendation
        </span>
      </div>

      {/* Headline numbers — chapter-specific. */}
      {chapter === 'onboard' && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 6,
            marginBottom: 10,
            fontSize: 12,
          }}
        >
          <KV label="Tier" value={cfg.autonomy_tier} />
          <KV label="Criticality" value={cfg.criticality} />
          <KV label="Cost / iter" value={cfg.cost_budget != null ? `$${cfg.cost_budget}` : '—'} />
          <KV label="Max iter" value={cfg.max_iterations} />
          <KV label="PII mode" value={cfg.memory_pii_mode} />
          <KV label="Controls" value={`${controlsCount} active`} />
        </div>
      )}

      {chapter === 'organization-setup' && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 6,
            marginBottom: 10,
            fontSize: 12,
          }}
        >
          <KV label="Org" value={cfg.organization_name} />
          <KV label="Industry" value={cfg.industry} />
          <KV label="Regulator" value={cfg.primary_regulator} />
          <KV label="Regions" value={(cfg.regions || []).join(', ') || '—'} />
          <KV label="BUs" value={`${cfg.starter_business_units?.length ?? 0} starter`} />
          <KV
            label="Processes"
            value={
              `${(cfg.starter_business_units || []).reduce(
                (n, b) => n + (b.processes?.length || 0),
                0,
              )} starter`
            }
          />
        </div>
      )}

      {chapter === 'access-setup' && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 6,
            marginBottom: 10,
            fontSize: 12,
          }}
        >
          <KV label="Access model" value={cfg.access_model} />
          <KV label="Role mode" value={cfg.role_mode} />
          <KV
            label="Login allowlist"
            value={`${cfg.login_allowlist_entries?.length ?? 0} entries`}
          />
          <KV
            label="User roles"
            value={`${cfg.user_role_mappings?.length ?? 0} users`}
          />
        </div>
      )}

      {chapter === 'ai-policy' && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 6,
            marginBottom: 10,
            fontSize: 12,
          }}
        >
          <KV label="Title" value={cfg.title} />
          <KV label="Status" value={cfg.status} />
          <KV label="Scope" value={cfg.bu ? `BU: ${cfg.bu}` : 'org-wide'} />
          <KV
            label="TIER_3 policy"
            value={
              cfg.risk_appetite
                ? String((cfg.risk_appetite as Record<string, unknown>).tier3_policy)
                : '—'
            }
          />
          <KV
            label="HITL"
            value={
              cfg.operational_safeguards
                ? String(
                    (cfg.operational_safeguards as Record<string, unknown>).hitl_threshold,
                  )
                : '—'
            }
          />
          <KV
            label="PII default"
            value={
              cfg.operational_safeguards
                ? String(
                    (cfg.operational_safeguards as Record<string, unknown>).pii_default,
                  )
                : '—'
            }
          />
        </div>
      )}

      {chapter === 'access-setup' && cfg.user_role_mappings && cfg.user_role_mappings.length > 0 && (
        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 11, color: '#64748b', marginBottom: 4 }}>
            Drafted role assignments
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
            {cfg.user_role_mappings.slice(0, 8).map((r) => (
              <Tag
                key={r.email}
                color={
                  r.role === 'admin' ? 'purple'
                  : r.role === 'cio' ? 'blue'
                  : r.role === 'bu_head' ? 'gold'
                  : 'default'
                }
                style={{ margin: 0, fontSize: 10 }}
              >
                {r.role}: {r.email}
              </Tag>
            ))}
            {cfg.user_role_mappings.length > 8 && (
              <Tag color="default" style={{ margin: 0, fontSize: 10 }}>
                +{cfg.user_role_mappings.length - 8} more
              </Tag>
            )}
          </div>
        </div>
      )}

      {/* Frameworks (onboarding/org) or Jurisdictions (ai-policy). Same
          UI, different field name in the proposed_config. */}
      {(() => {
        const list =
          chapter === 'ai-policy'
            ? cfg.jurisdictions
            : cfg.compliance_frameworks;
        const label = chapter === 'ai-policy' ? 'Jurisdictions' : 'Frameworks';
        if (!list || list.length === 0) return null;
        return (
          <div style={{ marginBottom: 10 }}>
            <div style={{ fontSize: 11, color: '#64748b', marginBottom: 4 }}>
              {label}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {list.map((f) => (
                <Tag key={f} color="blue" style={{ margin: 0, fontSize: 10 }}>
                  {f}
                </Tag>
              ))}
            </div>
          </div>
        );
      })()}

      {/* Starter BU list — org-setup only */}
      {chapter === 'organization-setup' && cfg.starter_business_units && (
        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 11, color: '#64748b', marginBottom: 4 }}>
            Starter business units
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
            {cfg.starter_business_units.map((bu) => (
              <Tag key={bu.code} color="purple" style={{ margin: 0, fontSize: 10 }}>
                {bu.name} ({bu.processes?.length || 0})
              </Tag>
            ))}
          </div>
        </div>
      )}

      {/* Reasoning — collapsed by default would be nicer, but Phase 1
          keeps it visible so the user understands the why. */}
      {result.reasoning.length > 0 && (
        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 11, color: '#64748b', marginBottom: 4 }}>Why these?</div>
          <ul style={{ margin: 0, paddingLeft: 16, fontSize: 11, lineHeight: 1.5, color: '#475569' }}>
            {result.reasoning.map((r, i) => (
              <li key={i} style={{ marginBottom: 4 }}>
                {/* Render markdown-style **bold** with a simple split */}
                {renderInlineBold(r.why)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Phase 4: Q's self-review badge + collapsible notes. Only renders
          when there's something to show — silent on the green path. */}
      {((result.applied_fixes && result.applied_fixes.length > 0) ||
        (result.self_review && result.self_review.length > 0)) && (
        <div
          style={{
            background: 'rgba(34, 197, 94, 0.06)',
            border: '1px solid rgba(34, 197, 94, 0.3)',
            borderRadius: 6,
            padding: 8,
            marginBottom: 10,
            fontSize: 11,
            color: '#0f172a',
          }}
        >
          <div style={{ fontWeight: 700, marginBottom: 4, color: '#15803d' }}>
            ✓ Q double-checked this draft
          </div>
          {result.applied_fixes && result.applied_fixes.length > 0 && (
            <div style={{ marginBottom: 4 }}>
              Auto-corrected{' '}
              <strong>{result.applied_fixes.length}</strong>{' '}
              issue(s) before showing the recommendation:{' '}
              <span style={{ color: '#475569' }}>
                {result.applied_fixes.map((f) => f.code).join(', ')}
              </span>
            </div>
          )}
          {result.self_review && result.self_review.length > 0 && (
            <details style={{ marginTop: 4 }}>
              <summary style={{ cursor: 'pointer', color: '#15803d' }}>
                {result.self_review.length} note(s) Q wants you to know
              </summary>
              <ul style={{ margin: '6px 0 0 0', paddingLeft: 18, fontSize: 11, lineHeight: 1.5 }}>
                {result.self_review.map((r, i) => (
                  <li key={i} style={{ marginBottom: 3, color: '#475569' }}>
                    <Tag
                      color={r.severity === 'warn' ? 'orange' : 'blue'}
                      style={{ margin: 0, marginRight: 4, fontSize: 9 }}
                    >
                      {r.severity}
                    </Tag>
                    {r.message}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {/* Annex III nudge */}
      {result.needs_eu_wizard && (
        <div
          style={{
            background: 'rgba(245, 158, 11, 0.1)',
            border: '1px solid rgba(245, 158, 11, 0.4)',
            borderRadius: 6,
            padding: 8,
            fontSize: 11,
            color: '#92400e',
            marginBottom: 10,
          }}
        >
          🇪🇺 Looks like an EU AI Act high-risk use case
          {result.annex_iii_match ? ` ("${result.annex_iii_match}")` : ''} —
          after applying this draft, run the classification wizard to lock in the formal risk tier.
        </div>
      )}

      <Button
        type="primary"
        block
        icon={<CheckCircleFilled />}
        onClick={onApply}
        style={{
          background: profileColor,
          borderColor: profileColor,
          fontWeight: 600,
        }}
      >
        Apply this config
      </Button>
    </div>
  );
}

function KV({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div style={{ fontSize: 10, color: '#94a3b8', textTransform: 'uppercase', letterSpacing: 0.5 }}>
        {label}
      </div>
      <div style={{ fontWeight: 600, color: '#0f172a' }}>{value ?? '—'}</div>
    </div>
  );
}

/** Tiny inline markdown — splits on `**bold**` and renders <strong>. */
function renderInlineBold(text: string): React.ReactNode {
  const parts = text.split(/\*\*([^*]+)\*\*/g);
  return parts.map((p, i) => (i % 2 === 1 ? <strong key={i}>{p}</strong> : <span key={i}>{p}</span>));
}
