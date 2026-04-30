import { useState, useMemo, useEffect, useRef, useCallback } from 'react';
import {
  Typography, Steps, Card, Form, Input, Select, Radio, InputNumber, Switch,
  Button, Space, Checkbox, Descriptions, Tag, Alert, message, Divider, Tooltip,
  Statistic, Badge, Row, Col, Collapse, Spin, Upload, Modal,
} from 'antd';
import {
  PlusOutlined, MinusCircleOutlined, QuestionCircleOutlined,
  DollarOutlined, RobotOutlined, SafetyCertificateOutlined,
  ThunderboltOutlined, ApiOutlined, InboxOutlined, CloudUploadOutlined,
  GithubOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useSubmitOnboarding, useUploadOnboarding } from '../api/hooks/useOnboarding';
import { useTemplates } from '../api/hooks/useTemplates';
import { useQuery } from '@tanstack/react-query';
import api from '../api/client';
import { riskScore, riskLabel, monthlyCost, type GovernanceConfig, DEFAULT_GOV } from '../components/pipeline/pipelineStore';
import { useOnboardingDraft } from '../store/useOnboardingDraft';
import { useGuideStore } from '../store/useGuideStore';

const { Title, Text } = Typography;

// ── Help tooltips for governance fields ──
const HELP: Record<string, string> = {
  max_iterations: 'Maximum tool calls per session. Too low = agent can\'t complete tasks. Too high = runaway costs.\n\nBanking: 15-25 | Enterprise: 50 | Dev: 100',
  token_budget: 'Maximum tokens per session. 50K ≈ 25 pages of text. Controls LLM API cost.\n\nBanking: 50K | Enterprise: 100K | Dev: 500K',
  cost_budget: 'Maximum USD spend per task.\n\n• 80% → warning alert\n• 100% → approval pause\n• 200% → hard block\n\nBanking: $1 | Enterprise: $5 | Dev: $50',
  autonomy_tier: 'TIER_1: Read-only — agent can only query data.\nTIER_2: Supervised — write operations need human approval.\nTIER_3: Autonomous — agent acts independently.\n\nBanking should always use TIER_2.',
  bias_threshold: 'Maximum allowed bias score (0.0–1.0). Lower = stricter fairness monitoring.\n\n0.05 = Banking grade (very strict)\n0.15 = Standard enterprise\n0.30 = Relaxed (dev only)',
  latency_target_ms: 'P95 response time target in milliseconds. Triggers SLA violation alert (Q22) if exceeded 5x.\n\n5000ms = 5 seconds (standard)\n2000ms = 2 seconds (real-time)',
  cvss_block_threshold: 'Vulnerability severity score (0–10) above which agent is blocked by Red Team (Q23).\n\n7.0 = Block HIGH + CRITICAL vulns\n5.0 = Block MEDIUM+ (stricter, recommended for banking)\n9.0 = Block only CRITICAL',
  pre_deploy_red_team: 'Run OWASP LLM Top 10 attack suite before deployment.\n\nTests: prompt injection, jailbreak, data exfiltration, SQL injection, credential theft.\n\nRecommended for ALL production agents.',
  workflow_budget: 'Total USD budget for the entire workflow (all sub-agents combined). Shared across all nodes.',
  per_million_tokens: 'Cost per million tokens for budget tracking.\n\nClaude Sonnet: ~$3 | GPT-4o: ~$5 | GPT-4: ~$30',
  budget_extension: 'Maximum additional budget that can be extended without full re-approval. BU Manager can extend up to this limit.',
  criticality: 'STANDARD: Normal operations, moderate controls.\nHIGH: Sensitive data, stricter controls.\nCRITICAL: Financial/PII data, maximum controls.\nSUPER_CRITICAL: Regulatory-critical, manual approval for everything.',
  hallucination_threshold: 'Grounding confidence threshold (0.0–1.0). Output below this score is flagged/blocked.\n\n0.8 = Banking (strict, reject ungrounded claims)\n0.7 = Enterprise (standard)\n0.5 = Dev (relaxed)',
  injection_sensitivity: 'Prompt injection detection sensitivity (0.0–1.0). Lower = more alerts.\n\n0.6 = Banking (aggressive detection)\n0.7 = Enterprise (balanced)\n0.8 = Dev (fewer false positives)',
  tool_default_deny: 'If enabled, agent can ONLY use explicitly allowed tools. All others are blocked.\n\nRecommended ON for banking/regulated BUs.',
  memory_pii_mode: 'How agent handles PII in memory:\n• block — refuse to store any PII\n• redact — mask PII before storage\n• allow — store PII as-is (dev only)',
  memory_retention_days: 'Days before agent memory entries auto-expire.\n\n90 = Banking (GDPR minimum)\n180 = Enterprise\n365 = Dev',
  provenance_watermark: 'Embed AI provenance markers in all outputs (EU AI Act Article 50).\n\nRecommended ON for all production agents.',
  rate_limit_global: 'Maximum tool calls per 60-second window. Prevents runaway API consumption.\n\n50 = Banking (strict)\n100 = Enterprise\n500 = Dev',
  default_classification: 'Default data classification level for agent outputs.\n\nPUBLIC — no restrictions\nINTERNAL — internal use only\nCONFIDENTIAL — need-to-know\nRESTRICTED — board/regulatory only',
  cross_bu_consent: 'Require explicit consent for data to flow between business units.\n\nRecommended ON for banking/regulated BUs.',
};

const CRITICALITY_RECOMMENDATIONS: Record<string, { text: string; template: string; color: string }> = {
  STANDARD: { text: 'Recommended: Moderate template — 25 iterations, $5 budget, TIER_2', template: 'moderate', color: '#16a34a' },
  HIGH: { text: 'Recommended: Strict template — 15 iterations, $1 budget, TIER_2, CVSS 7.0', template: 'strict', color: '#ea580c' },
  CRITICAL: { text: 'Recommended: Strict + Pre-deploy Red Team + CVSS 5.0 + bias 0.05', template: 'strict', color: '#dc2626' },
  SUPER_CRITICAL: { text: 'Recommended: Strict + Manual approval for ALL actions + TIER_1 read-only', template: 'strict', color: '#7f1d1d' },
};

import { CONTROL_GROUPS, ALL_CONTROL_IDS, ALWAYS_ON_CONTROLS } from '../constants/controls';

// IDs the form needs to send in `enabled_controls` so the backend's
// sacred-set check passes. Includes the 30 user-toggleable controls
// PLUS the always-on Q6 + Q15 (which have no checkbox but are still
// "active" from the backend's perspective).
const ENABLED_CONTROLS_INITIAL_VALUE: string[] = [
  ...ALL_CONTROL_IDS,
  ...ALWAYS_ON_CONTROLS.map(c => c.id),
];

const COMPLIANCE_FRAMEWORKS = [
  { value: 'eu_ai_act', label: 'EU AI Act' },
  { value: 'gdpr', label: 'GDPR' },
  { value: 'owasp_llm', label: 'OWASP LLM Top 10' },
  { value: 'rbi_free_ai', label: 'RBI FREE-AI' },
  { value: 'nist_ai_rmf', label: 'NIST AI RMF' },
  { value: 'uk_ai_framework', label: 'UK AI Framework' },
];

// Phase 2: shared modal for the EU AI Act wizard handoff. Shown after a
// successful onboarding submit when Q's smart interview flagged the use
// case as Annex III high-risk. Agent isn't created yet (it's in BU/CIO
// review queue), so we can't deep-link to /eu-ai-act/{id}/classify —
// the modal points the user at /eu-ai-act where they'll pick the agent
// once approved.
function showEuWizardModal(
  annexMatch: string | null,
  navigate: (to: string) => void,
) {
  Modal.info({
    title: 'EU AI Act classification recommended',
    width: 520,
    content: (
      <div style={{ marginTop: 8 }}>
        <p style={{ marginBottom: 10 }}>
          Q flagged this onboarding as a potential
          <strong> Annex III high-risk </strong> use case
          {annexMatch ? <> (matched <code>{annexMatch}</code>)</> : null}.
        </p>
        <p style={{ marginBottom: 10 }}>
          Once your BU manager approves the agent, run the
          classification wizard to lock in the formal risk tier and
          unlock the conformity-pack export (Articles 9–15, 17, 43,
          72, 73).
        </p>
        <p style={{ color: '#64748b', fontSize: 12 }}>
          You can do this anytime later from the Compliance &amp;
          Security chapter, or directly at <code>/eu-ai-act</code>.
        </p>
      </div>
    ),
    okText: 'Go to EU AI Act',
    onOk: () => navigate('/eu-ai-act'),
    cancelText: 'Later',
    okCancel: true,
    onCancel: () => navigate('/onboarding'),
  });
}


function HelpLabel({ label, field }: { label: string; field: string }) {
  return (
    <Space size={4}>
      {label}
      {HELP[field] && (
        <Tooltip title={<pre style={{ margin: 0, whiteSpace: 'pre-wrap', fontSize: 11 }}>{HELP[field]}</pre>} overlayStyle={{ maxWidth: 360 }}>
          <QuestionCircleOutlined style={{ color: '#9096ab', cursor: 'help' }} />
        </Tooltip>
      )}
    </Space>
  );
}

export default function OnboardAgent() {
  const [step, setStep] = useState(0);
  const [form] = Form.useForm();
  // Track enabled_controls reactively so the Step 3 panel headers re-render
  // when the master-toggle or Enable-all buttons change the form value.
  const watchedEnabledControls = Form.useWatch('enabled_controls', form);
  const [agentType, setAgentType] = useState('single');
  const [customFw, setCustomFw] = useState('');
  const navigate = useNavigate();
  const submitOnboarding = useSubmitOnboarding();
  // v60.1 — zip-upload onboarding for customers without a GitHub PAT
  const uploadOnboarding = useUploadOnboarding();
  const [sourceType, setSourceType] = useState<'github' | 'zip'>('github');
  const [uploadedZip, setUploadedZip] = useState<File | null>(null);
  const { data: templates } = useTemplates();

  // Enterprise config (BUs, processes, frameworks)
  const { data: entConfig } = useQuery<any>({
    queryKey: ['enterprise-config'],
    queryFn: () => api.get('/api/enterprise/config').then(r => r.data).catch(() => null),
    retry: false,
  });

  const bus = entConfig?.business_units || [];

  // Framework auto-detection state
  const [detectedFramework, setDetectedFramework] = useState<string | null>(null);
  const [fwDetecting, setFwDetecting] = useState(false);

  // Repo browser state
  const [hasToken, setHasToken] = useState(false);
  const [repos, setRepos] = useState<any[] | null>(null);
  const [reposLoading, setReposLoading] = useState(false);
  const [selectedRepo, setSelectedRepo] = useState<string>('');
  const [dirs, setDirs] = useState<any[] | null>(null);
  const [dirsLoading, setDirsLoading] = useState(false);
  const [currentPath, setCurrentPath] = useState('');
  const [branches, setBranches] = useState<any[] | null>(null);

  // Auto-load dirs when path changes
  const loadDirs = async (path: string) => {
    if (!selectedRepo) return;
    setDirsLoading(true);
    try {
      const t = form.getFieldValue('git_access_token');
      const b = form.getFieldValue('git_branch') || 'main';
      // Fix #7 (2026-04-27): token in Authorization header, not URL.
      // Query-string tokens land in nginx logs / browser history / referer.
      const r = await api.get(
        `/api/git/dirs?repo=${encodeURIComponent(selectedRepo)}&branch=${encodeURIComponent(b)}&path=${encodeURIComponent(path)}`,
        { headers: { Authorization: `Bearer ${t}` } },
      );
      setDirs(r.data?.dirs || []);
    } catch { message.error('Failed to browse'); }
    setDirsLoading(false);
  };

  const selectedBU = Form.useWatch('bu', form);
  const selectedProcess = Form.useWatch('process_name', form);
  const selectedCriticality = Form.useWatch('criticality', form);

  // Get processes for selected BU
  const buData = useMemo(() => bus.find((b: any) => b.name === selectedBU), [bus, selectedBU]);
  const processes = buData?.processes || [];
  const processData = useMemo(() => processes.find((p: any) => p.name === selectedProcess), [processes, selectedProcess]);
  const subProcesses = processData?.sub_processes || [];

  // Auto-generate agent code + agent name
  const selectedSubProcess = Form.useWatch('sub_process', form);
  useEffect(() => {
    if (selectedBU && selectedProcess) {
      // Auto code
      api.get(`/api/onboarding/suggest-code?bu=${encodeURIComponent(selectedBU)}&process=${encodeURIComponent(selectedProcess)}`)
        .then(r => {
          if (r.data?.suggested_code) form.setFieldValue('agent_code', r.data.suggested_code);
        }).catch(() => {});
      // Auto name: bu-process-subprocess (lowercase, hyphenated)
      const parts = [selectedBU, selectedProcess, selectedSubProcess].filter(Boolean);
      const autoName = parts.join('-').toLowerCase().replace(/[^a-z0-9-]/g, '-').replace(/-+/g, '-');
      form.setFieldValue('agent_name', autoName);
    }
  }, [selectedBU, selectedProcess, selectedSubProcess, form]);

  // Load recommended template when criticality changes
  const recommendation = CRITICALITY_RECOMMENDATIONS[selectedCriticality || 'STANDARD'];

  // ── Live governance config for pipeline preview & risk score ──
  const watchIter = Form.useWatch('max_iterations', form);
  const watchTokens = Form.useWatch('token_budget', form);
  const watchCost = Form.useWatch('cost_budget', form);
  const watchTier = Form.useWatch('autonomy_tier', form);
  const watchBias = Form.useWatch('bias_threshold', form);
  const watchLatency = Form.useWatch('latency_target_ms', form);
  const watchCvss = Form.useWatch('cvss_block_threshold', form);
  const watchRedTeam = Form.useWatch('pre_deploy_red_team', form);
  const watchHalluc = Form.useWatch('hallucination_threshold', form);
  const watchInject = Form.useWatch('injection_sensitivity', form);
  const watchDenyTools = Form.useWatch('tool_default_deny', form);
  const watchPiiMode = Form.useWatch('memory_pii_mode', form);
  const watchRetention = Form.useWatch('memory_retention_days', form);
  const watchRateLimit = Form.useWatch('rate_limit_global', form);
  const watchClassify = Form.useWatch('default_classification', form);

  const liveGovConfig = useMemo<GovernanceConfig>(() => ({
    max_iterations: watchIter ?? 15,
    token_budget: watchTokens ?? 50000,
    cost_budget: watchCost ?? 1.0,
    autonomy_tier: watchTier ?? 'TIER_2',
    bias_threshold: watchBias ?? 0.15,
    latency_target_ms: watchLatency ?? 5000,
    cvss_block_threshold: watchCvss ?? 7.0,
    pre_deploy_red_team: watchRedTeam ?? false,
    hallucination_threshold: watchHalluc ?? 0.7,
    injection_sensitivity: watchInject ?? 0.7,
    tool_default_deny: watchDenyTools ?? false,
    memory_pii_mode: watchPiiMode ?? 'redact',
    memory_retention_days: watchRetention ?? 90,
    rate_limit_global: watchRateLimit ?? 100,
    default_classification: watchClassify ?? 'INTERNAL',
    criticality: selectedCriticality || 'STANDARD',
  }), [watchIter, watchTokens, watchCost, watchTier, watchBias, watchLatency,
    watchCvss, watchRedTeam, watchHalluc, watchInject, watchDenyTools,
    watchPiiMode, watchRetention, watchRateLimit, watchClassify, selectedCriticality]);

  const liveRisk = useMemo(() => riskScore(liveGovConfig), [liveGovConfig]);
  const liveRiskInfo = useMemo(() => riskLabel(liveRisk), [liveRisk]);
  const liveCost = useMemo(() => monthlyCost(liveGovConfig), [liveGovConfig]);

  // ── v59.0: Q onboarding advisor — Skynet-style real-time guidance ──
  // Debounced 500ms after a meaningful field change. The endpoint runs a
  // deterministic rules engine (no SLM in the hot path) and returns advice
  // cards that render in the right rail.
  type QAdvice = {
    severity: 'block' | 'warn' | 'info';
    field: string; code: string; message: string;
    recommended_change: Record<string, any>;
    evidence: Record<string, any>;
  };
  const [qAdvice, setQAdvice] = useState<QAdvice[]>([]);
  const [qAck, setQAck] = useState<Set<string>>(new Set());
  const [qLoading, setQLoading] = useState(false);
  const [qError, setQError] = useState<string | null>(null);  // v59.2: surface backend failures
  const qDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // v59.2: cleanup any pending debounce on unmount so we don't setState on
  // an unmounted component (the React warning + a small memory leak).
  useEffect(() => () => {
    if (qDebounceRef.current) clearTimeout(qDebounceRef.current);
  }, []);

  const fetchQAdvice = useCallback(async (snapshot: any) => {
    if (!snapshot || (!snapshot.bu && (!snapshot.enabled_controls || snapshot.enabled_controls.length === 0))) {
      // Form just opened or wiped — clear any stale advice and skip.
      setQAdvice([]);
      setQError(null);
      return;
    }
    setQLoading(true);
    try {
      const r = await api.post('/api/ai/q/onboarding-advice', {
        snapshot,
        ack_codes: Array.from(qAck),
        record: false,
      });
      setQAdvice((r.data?.advice as QAdvice[]) || []);
      setQError(null);
    } catch (e: any) {
      // v59.2: surface that Q is offline so the operator doesn't assume
      // a clean form means Q approved. Form still submits — Q is advisory.
      const msg = e?.response?.data?.error || e?.message || 'Q advisor unreachable';
      setQError(msg.slice(0, 200));
    } finally {
      setQLoading(false);
    }
  }, [qAck]);

  // Fields whose changes should trigger Q. Typing the agent name / repo
  // URL doesn't affect any advice rule, so we don't POST on those keystrokes.
  const Q_TRIGGER_FIELDS = useMemo(() => new Set([
    'bu', 'process_name', 'risk_level', 'criticality',
    'autonomy_tier', 'cost_budget', 'memory_pii_mode',
    'memory_retention_days', 'provenance_watermark',
    'cross_bu_consent', 'pre_deploy_red_team',
    'compliance_frameworks', 'enabled_controls',
  ]), []);

  const onFormValuesChange = useCallback((changed: Record<string, any>, all: Record<string, any>) => {
    if (!Object.keys(changed).some(k => Q_TRIGGER_FIELDS.has(k))) return;
    if (qDebounceRef.current) clearTimeout(qDebounceRef.current);
    qDebounceRef.current = setTimeout(() => fetchQAdvice(all), 500);
  }, [fetchQAdvice, Q_TRIGGER_FIELDS]);

  // Re-fetch when ack set changes (so a dismissed card stays gone after the
  // next debounced trigger, AND so applying Q's fix immediately re-evaluates).
  const triggerQRefresh = useCallback(() => {
    if (qDebounceRef.current) clearTimeout(qDebounceRef.current);
    qDebounceRef.current = setTimeout(() => fetchQAdvice(form.getFieldsValue(true)), 200);
  }, [fetchQAdvice, form]);

  // H3 fix (2026-04-27): allowlist of fields Q can auto-apply via
  // ``recommended_change``. Without this, a future server-side rule
  // (or a tampered response) could write to security-relevant fields the
  // operator never explicitly approved (autonomy_tier, cost_budget,
  // memory_pii_mode, enabled_controls). Server-side rules CURRENTLY only
  // emit safe values — defence in depth, plus explicit confirm for the
  // two fields that meaningfully affect blast radius.
  const Q_AUTO_APPLY_ALLOWED_FIELDS = useMemo(() => new Set([
    'compliance_frameworks',
    'pre_deploy_red_team',
    'tool_default_deny',
    'memory_pii_mode',
    'memory_retention_days',
    'cross_bu_consent',
    'provenance_watermark',
    'bias_threshold',
    'hallucination_threshold',
    'injection_sensitivity',
    'rate_limit_global',
    'default_classification',
    'cvss_block_threshold',
    'latency_target_ms',
    'enabled_controls',
  ]), []);
  const Q_AUTO_APPLY_REQUIRES_CONFIRM = useMemo(() => new Set([
    'autonomy_tier',
    'cost_budget',
    'token_budget',
    'max_iterations',
  ]), []);

  const applyQRecommendation = useCallback((rec: Record<string, any>) => {
    // v59.1: special action — navigate to a different page (used by NO_POLICY_EXISTS
    // to send operator to /ai-policy to draft the policy with the board first).
    // v59.2 fix: open in a new tab so the operator's in-progress form state
    // survives. The card message also says "open in a new tab" — match that.
    if (rec._action === 'navigate' && typeof rec.url === 'string') {
      window.open(rec.url, '_blank', 'noopener,noreferrer');
      return;
    }
    const skipped: string[] = [];
    for (const [key, value] of Object.entries(rec)) {
      if (key === '_action' || key === 'url') continue;
      if (key === 'enabled_controls.add') {
        const cur: string[] = form.getFieldValue('enabled_controls') || [];
        if (!cur.includes(value)) form.setFieldValue('enabled_controls', [...cur, value]);
        continue;
      }
      if (Q_AUTO_APPLY_REQUIRES_CONFIRM.has(key)) {
        const ok = window.confirm(
          `Q recommends setting ${key} = ${JSON.stringify(value)}. ` +
          `This is a blast-radius-relevant change. Apply?`,
        );
        if (!ok) { skipped.push(key); continue; }
        form.setFieldValue(key, value);
        continue;
      }
      if (Q_AUTO_APPLY_ALLOWED_FIELDS.has(key)) {
        form.setFieldValue(key, value);
        continue;
      }
      // Unknown field — refuse silently. A future Q rule that needs a new
      // field has to be added to the allowlist explicitly. Logged so we
      // notice when rules drift.
      // eslint-disable-next-line no-console
      console.warn(`[Q] refused to auto-apply field not in allowlist: ${key}`);
      skipped.push(key);
    }
    if (skipped.length) {
      message.info(`Q skipped ${skipped.length} field(s) you didn't approve.`);
    }
    triggerQRefresh();
  }, [form, triggerQRefresh, Q_AUTO_APPLY_ALLOWED_FIELDS, Q_AUTO_APPLY_REQUIRES_CONFIRM]);

  const dismissQAdvice = useCallback(async (code: string, severity: string) => {
    setQAck(prev => {
      const next = new Set(prev);
      next.add(code);
      return next;
    });
    setQAdvice(prev => prev.filter(a => a.code !== code));
    // v59.2 fix: when operator dismisses a BLOCK card, fire one POST that
    // forces an audit row. Without this, the override leaves no trail —
    // a regulator wouldn't see that Q warned and the operator overrode.
    if (severity === 'block') {
      try {
        await api.post('/api/ai/q/onboarding-advice', {
          snapshot: form.getFieldsValue(true),
          ack_codes: [code],
          dismissed_block: code,
        });
      } catch {
        // best-effort; the next debounced call will still try
      }
    }
  }, [form]);

  const qBlockCount = useMemo(() => qAdvice.filter(a => a.severity === 'block').length, [qAdvice]);
  const qWarnCount = useMemo(() => qAdvice.filter(a => a.severity === 'warn').length, [qAdvice]);

  // ── Q smart-interview draft consumer ─────────────────────────────────
  // When the user lands on /onboard from a Q smart interview, the draft
  // store carries the proposed config. Apply it to the form on mount and
  // show a banner the operator can dismiss or re-run.
  const draft = useOnboardingDraft((s) => s.draft);
  const draftReasoning = useOnboardingDraft((s) => s.reasoning);
  const draftProfile = useOnboardingDraft((s) => s.profile);
  const draftNeedsEuWizard = useOnboardingDraft((s) => s.needsEuWizard);
  const clearDraft = useOnboardingDraft((s) => s.clearDraft);
  const [draftApplied, setDraftApplied] = useState(false);

  useEffect(() => {
    if (!draft || draftApplied) return;
    // Apply only the keys present in the draft — don't clobber unrelated
    // form fields (git settings, sub-agents, etc).
    form.setFieldsValue(draft);
    setDraftApplied(true);
    // Banner stays until the user dismisses it; we don't auto-clear so
    // the operator can keep the "Why these?" reasoning visible while
    // editing the form. clearDraft() fires on submit success below.
  }, [draft, form, draftApplied]);

  // Framework auto-detection when repo is selected
  useEffect(() => {
    if (!selectedRepo) return;
    const token = form.getFieldValue('git_access_token');
    const branch = form.getFieldValue('git_branch') || 'main';
    const subdir = form.getFieldValue('repo_subdir') || '';
    if (!token) return;
    setFwDetecting(true);
    api.get(
      `/api/onboarding/detect-framework?repo=${encodeURIComponent(selectedRepo)}&branch=${encodeURIComponent(branch)}&subdir=${encodeURIComponent(subdir)}`,
      { headers: { Authorization: `Bearer ${token}` } },
    )
      .then(r => {
        if (r.data?.framework && r.data.framework !== 'unknown') {
          setDetectedFramework(r.data.framework);
        }
      })
      .catch(() => {})
      .finally(() => setFwDetecting(false));
  }, [selectedRepo, form]);

  const handleTemplateLoad = async (tmplId: string) => {
    if (!tmplId || !templates) return;
    const tmpl = templates.find(t => t.id === tmplId);
    if (tmpl?.config) {
      const c = tmpl.config as Record<string, unknown>;
      form.setFieldsValue({
        max_iterations: c.max_iterations, token_budget: c.token_budget,
        cost_budget: c.cost_budget, autonomy_tier: c.autonomy_tier,
        bias_threshold: c.bias_threshold, latency_target_ms: c.latency_target_ms,
        cvss_block_threshold: c.cvss_block_threshold, pre_deploy_red_team: c.pre_deploy_red_team,
      });
    }
  };

  const handleSubmit = async () => {
    const v = form.getFieldsValue(true);
    const fw = 'auto-detect'; // ACP Scanner detects from repo code
    const payload = {
      bu_name: v.bu, process_name: v.process_name, subprocess_name: v.sub_process || '',
      risk_level: v.risk_level, risk_justification: v.risk_justification || '',
      agent_code: (v.agent_code || '').toUpperCase(), agent_name: v.agent_name,
      framework: fw, endpoint: '',
      repo_url: v.repo_url || '', repo_subdir: v.repo_subdir || '',
      git_branch: v.git_branch || 'main',
      git_token: v.git_access_token || '',
      agent_description: v.description || '', agent_type: agentType,
      is_workflow: agentType === 'workflow',
      sub_agents: agentType === 'workflow' ? (v.sub_agents || []) : [],
      criticality: v.criticality || 'STANDARD',
      governance_config: {
        max_iterations: v.max_iterations || 15, token_budget: v.token_budget || 50000,
        cost_budget: v.cost_budget || 1.0, autonomy_tier: v.autonomy_tier || 'TIER_2',
        bias_threshold: v.bias_threshold || 0.15, latency_target_ms: v.latency_target_ms || 5000,
        cvss_block_threshold: v.cvss_block_threshold || 7.0, pre_deploy_red_team: v.pre_deploy_red_team || false,
        hallucination_guard: { threshold: v.hallucination_threshold || 0.7, strict: false },
        injection_firewall: { sensitivity: v.injection_sensitivity || 0.7, block_on_detection: true },
        tool_permissions: { default_deny: v.tool_default_deny || false },
        memory_governance: { pii_mode: v.memory_pii_mode || 'redact', retention_days: v.memory_retention_days || 90 },
        provenance: { watermark: v.provenance_watermark !== false },
        rate_limiter: { global_limit: v.rate_limit_global || 100 },
        confidentiality: { default_level: v.default_classification || 'INTERNAL' },
        data_flow: { require_consent_for_cross_bu: v.cross_bu_consent !== false },
        enabled_controls: v.enabled_controls || ENABLED_CONTROLS_INITIAL_VALUE,
        disabled_controls: ALL_CONTROL_IDS.filter((id: string) => !(v.enabled_controls || []).includes(id)),
      },
      workflow_budget_usd: v.workflow_budget || 0, per_million_tokens_usd: v.per_million_token_cost || 0,
      budget_extension_limit_usd: v.budget_extension_limit || 0, budget_extendable: v.budget_extendable || false,
      compliance_frameworks: v.compliance_frameworks || [],
      // RAG-specific
      vector_store: agentType === 'rag' ? v.vector_store : undefined,
      embedding_model: agentType === 'rag' ? v.embedding_model : undefined,
    };
    // v60.1 — branch on source. Zip-upload customers don't share a PAT
    // and there's no repo to clone, so we POST multipart with the file
    // bytes + JSON metadata to a separate endpoint.
    if (sourceType === 'zip') {
      if (!uploadedZip) {
        message.error('Please upload a zip file first');
        return;
      }
      // Strip the git fields the upload endpoint will ignore — keeps the
      // metadata payload tight and avoids leaking anything sensitive that
      // happened to land in form state for the github path.
      const { repo_url, repo_subdir, git_branch, git_token, ...uploadMetadata } = payload as any;
      void repo_url; void repo_subdir; void git_branch; void git_token;
      // Capture EU wizard flag BEFORE clearDraft runs in onSuccess.
      const wantsEuWizardZip = useOnboardingDraft.getState().needsEuWizard;
      const annexMatchZip = useOnboardingDraft.getState().annexIiiMatch;
      uploadOnboarding.mutate({ codeZip: uploadedZip, metadata: uploadMetadata }, {
        onSuccess: () => {
          setUploadedZip(null);
          clearDraft();  // Q draft has been consumed
          message.success('Zip uploaded! AEGIS vulnerability scan running on extracted code...');
          if (wantsEuWizardZip) {
            showEuWizardModal(annexMatchZip, navigate);
          } else {
            navigate('/onboarding');
          }
        },
        onError: (err: any) => message.error(err?.response?.data?.error || 'Upload failed'),
      });
      return;
    }

    // Capture EU wizard flag BEFORE clearDraft runs in onSuccess.
    const wantsEuWizard = useOnboardingDraft.getState().needsEuWizard;
    const annexMatch = useOnboardingDraft.getState().annexIiiMatch;

    submitOnboarding.mutate(payload, {
      onSuccess: (data: any) => {
        // H4 fix (2026-04-27): clear the GitHub/GitLab PAT from form
        // state immediately on submit success. Without this the token
        // lingers in React's state for the lifetime of the page; if the
        // user navigates back via browser history, AntD/react-hook-form
        // can re-hydrate the field. Banking context: PATs should never
        // outlive the network call that needed them.
        form.setFieldValue('git_access_token', '');
        clearDraft();  // Q draft has been consumed
        message.success(`Onboarding submitted! AEGIS vulnerability scan running...`);

        if (wantsEuWizard) {
          showEuWizardModal(annexMatch, navigate);
        } else {
          navigate('/onboarding');
        }
      },
      onError: (err: any) => message.error(err?.response?.data?.error || 'Submission failed'),
    });
  };

  const steps = [
    { title: 'Organization' }, { title: 'Agent Details' },
    { title: 'Governance' }, { title: 'Review' },
  ];

  const reviewData = useMemo(() => form.getFieldsValue(true), [step]);

  return (
    <>
      <Title level={3}>Onboard New Agent</Title>

      {/* Q smart-interview draft banner. Renders only when the user landed
          here from the interview flow (draft is non-null). */}
      {draft && draftProfile && (
        <Alert
          type="info"
          showIcon
          style={{
            marginBottom: 16,
            background: 'rgba(99, 102, 241, 0.08)',
            border: '1px solid rgba(99, 102, 241, 0.4)',
          }}
          message={
            <Space>
              <span style={{ fontWeight: 600 }}>
                🪄 Q drafted these values
              </span>
              <Tag color={
                draftProfile === 'strict' ? 'red'
                : draftProfile === 'standard' ? 'orange'
                : 'green'
              } style={{ margin: 0 }}>
                {draftProfile} profile
              </Tag>
              {draftNeedsEuWizard && (
                <Tag color="gold" style={{ margin: 0 }}>
                  EU AI Act wizard recommended after submit
                </Tag>
              )}
            </Space>
          }
          description={
            <div>
              <div style={{ fontSize: 12, color: '#475569', marginBottom: 6 }}>
                Review and submit, or edit any field. {draftReasoning.length > 0
                  && `${draftReasoning.length} reasoning notes from Q below.`}
              </div>
              {draftReasoning.length > 0 && (
                <Collapse
                  size="small"
                  ghost
                  items={[{
                    key: 'why',
                    label: <span style={{ fontSize: 12, color: '#6366f1' }}>Why these settings?</span>,
                    children: (
                      <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, lineHeight: 1.5 }}>
                        {draftReasoning.map((r, i) => (
                          <li key={i} style={{ marginBottom: 4 }}>{r.why}</li>
                        ))}
                      </ul>
                    ),
                  }]}
                />
              )}
              <Space style={{ marginTop: 6 }}>
                <Button
                  size="small"
                  type="link"
                  onClick={() => {
                    clearDraft();
                    useGuideStore.getState().setActiveTab('guide');
                    // Trigger the panel to open via the existing event used by FloatingMascot
                    window.dispatchEvent(new CustomEvent('q:auto-open', { detail: { tab: 'guide' } }));
                  }}
                  style={{ padding: 0 }}
                >
                  🪄 Re-run interview
                </Button>
                <Button
                  size="small"
                  type="link"
                  onClick={clearDraft}
                  style={{ padding: 0, color: '#94a3b8' }}
                >
                  Dismiss banner
                </Button>
              </Space>
            </div>
          }
        />
      )}

      <Steps current={step} items={steps} style={{ marginBottom: 24 }} />

      <Row gutter={24}>
        <Col xs={24} lg={16}>
      <Form form={form} layout="vertical" onValuesChange={onFormValuesChange} initialValues={{
        bu: '', risk_level: 'MEDIUM', framework: 'LangGraph', autonomy_tier: 'TIER_2',
        max_iterations: 15, cost_budget: 1.0, token_budget: 50000, criticality: 'STANDARD',
        bias_threshold: 0.15, latency_target_ms: 5000, cvss_block_threshold: 7.0,
        // Q28-Q35 defaults
        hallucination_threshold: 0.7, injection_sensitivity: 0.7,
        tool_default_deny: false, memory_pii_mode: 'redact', memory_retention_days: 90,
        provenance_watermark: true, rate_limit_global: 100,
        default_classification: 'INTERNAL', cross_bu_consent: true,
        enabled_controls: ENABLED_CONTROLS_INITIAL_VALUE,
      }}>
        {/* ── Step 1: Organization ── */}
        {step === 0 && (
          <Card title="Organization Details">
            <Form.Item name="bu" label="Business Unit" rules={[{ required: true }]}>
              <Select showSearch placeholder="Select Business Unit"
                onChange={(val) => {
                  // Auto-set BU-level defaults
                  const bu = bus.find((b: any) => b.name === val);
                  if (bu) {
                    form.setFieldsValue({
                      process_name: undefined, sub_process: undefined,
                    });
                  }
                }}
                options={bus.length > 0 ? bus.filter((b: any) => b.active !== false).map((b: any) => ({ value: b.name, label: `${b.name} (${b.code})` })) : [{ value: 'default', label: 'Default' }]} />
            </Form.Item>

            {/* BU Info Card — auto-populated */}
            {buData && (
              <Card size="small" style={{ marginBottom: 16, background: '#fafafa', borderLeft: '4px solid #6366f1' }}>
                <Space split={<Divider type="vertical" />} wrap>
                  {buData.cost_center && <Text style={{ fontSize: 12 }}><strong>Cost Center:</strong> {buData.cost_center}</Text>}
                  {buData.annual_budget > 0 && <Text style={{ fontSize: 12 }}><strong>Annual Budget:</strong> {buData.currency || '$'}{buData.annual_budget?.toLocaleString()}</Text>}
                  {buData.region && <Text style={{ fontSize: 12 }}><strong>Data Region:</strong> <Tag style={{ fontSize: 11 }}>{buData.region}</Tag></Text>}
                  {buData.currency && <Text style={{ fontSize: 12 }}><strong>Currency:</strong> {buData.currency}</Text>}
                </Space>
              </Card>
            )}

            <Form.Item name="process_name" label="Process" rules={[{ required: true }]}>
              <Select showSearch placeholder={processes.length > 0 ? "Select Process" : "Type process name"} allowClear
                onChange={(val) => {
                  // Auto-set process-level defaults
                  const proc = processes.find((p: any) => p.name === val);
                  if (proc) {
                    if (proc.risk_default) form.setFieldValue('risk_level', proc.risk_default);
                    if (proc.budget_per_agent) form.setFieldValue('cost_budget', proc.budget_per_agent);
                  }
                }}
                options={processes.filter((p: any) => p.active !== false).map((p: any) => ({ value: p.name, label: `${p.name} (${p.code})` }))}
                {...(processes.length === 0 ? { mode: undefined, showSearch: true } : {})} />
            </Form.Item>

            {/* Process Info Card — auto-populated */}
            {processData && (
              <Card size="small" style={{ marginBottom: 16, background: '#fafafa', borderLeft: '4px solid #16a34a' }}>
                <Space split={<Divider type="vertical" />} wrap>
                  {processData.owner_email && <Text style={{ fontSize: 12 }}><strong>Owner:</strong> {processData.owner_email}</Text>}
                  {processData.budget_per_agent > 0 && <Text style={{ fontSize: 12 }}><strong>Budget/Agent:</strong> ${processData.budget_per_agent}</Text>}
                  {processData.risk_default && <Text style={{ fontSize: 12 }}><strong>Default Risk:</strong> <Tag color={processData.risk_default === 'CRITICAL' ? 'red' : processData.risk_default === 'HIGH' ? 'orange' : 'green'} style={{ fontSize: 11 }}>{processData.risk_default}</Tag></Text>}
                </Space>
              </Card>
            )}

            <Form.Item name="sub_process" label="Sub-Process">
              <Select showSearch placeholder="Select Sub-Process" allowClear
                options={subProcesses.map((sp: string) => ({ value: sp, label: sp }))} />
            </Form.Item>

            <Divider>Risk Assessment</Divider>

            <Form.Item name="risk_level" label={<HelpLabel label="Risk Level" field="criticality" />} rules={[{ required: true }]}
              extra={processData?.risk_default ? `Default from process: ${processData.risk_default}` : undefined}>
              <Radio.Group>
                <Radio.Button value="LOW">LOW</Radio.Button>
                <Radio.Button value="MEDIUM">MEDIUM</Radio.Button>
                <Radio.Button value="HIGH">HIGH</Radio.Button>
                <Radio.Button value="CRITICAL">CRITICAL</Radio.Button>
              </Radio.Group>
            </Form.Item>
            <Form.Item name="risk_justification" label="Risk Justification">
              <Input.TextArea rows={3} placeholder="Explain the risk assessment..." />
            </Form.Item>
          </Card>
        )}

        {/* ── Step 2: Agent Details + Repo Browser ── */}
        {step === 1 && (
          <Card title="Agent Details & Repository">
            <Form.Item name="agent_code" label="Agent Code (auto-generated)" rules={[{ required: true }]}
              extra={`Format: ${(selectedBU || 'BU')?.slice(0, 3).toUpperCase()}-${(selectedProcess || 'PROC')?.slice(0, 3).toUpperCase()}-01`}>
              <Input placeholder="e.g. LND-ADV-01" style={{ textTransform: 'uppercase' }} maxLength={20}
                onChange={e => form.setFieldValue('agent_code', e.target.value.toUpperCase())} />
            </Form.Item>
            <Form.Item name="agent_name" label="Agent Name (auto-generated)" rules={[{ required: true }]}
              extra="Auto-generated from BU + Process + Sub-Process.">
              <Input placeholder="e.g. lending-investment-advisory" />
            </Form.Item>

            <Divider>Connect Source Code</Divider>

            {/* v60.1 — source toggle. Default Git for the existing flow.
                Zip upload exists for buyers who can't share a PAT
                (corporate policy, SAML/SSO friction, air-gapped). */}
            <Form.Item label="Source" extra={
              sourceType === 'zip'
                ? "Upload a .zip of your repo. ACP runs AEGIS + sandbox-verify in an isolated container, then produces a downloadable patch bundle you apply to your repo manually. No PAT required."
                : "Connect to GitHub/GitLab. ACP clones, scans, and (post-CIO approval) opens a PR on your repo with the governance patch."
            }>
              <Radio.Group
                value={sourceType}
                onChange={e => { setSourceType(e.target.value); setUploadedZip(null); setRepos(null); }}
                optionType="button" buttonStyle="solid"
              >
                <Radio.Button value="github"><GithubOutlined /> Connect to Git</Radio.Button>
                <Radio.Button value="zip"><CloudUploadOutlined /> Upload zip file</Radio.Button>
              </Radio.Group>
            </Form.Item>

            {sourceType === 'zip' && (
              <>
                <Form.Item label="Code zip" required extra={
                  uploadedZip
                    ? `${uploadedZip.name} — ${(uploadedZip.size / 1024 / 1024).toFixed(2)} MB`
                    : 'Zip the root of your agent repo. Max 50 MB. Must include a Dockerfile (or we\'ll synthesize a Python/FastAPI default).'
                }>
                  <Upload.Dragger
                    accept=".zip,application/zip,application/x-zip-compressed"
                    maxCount={1}
                    multiple={false}
                    showUploadList={false}
                    beforeUpload={(file) => {
                      const sizeMB = file.size / 1024 / 1024;
                      if (sizeMB > 50) {
                        message.error(`Zip is ${sizeMB.toFixed(1)} MB — exceeds 50 MB cap`);
                        return Upload.LIST_IGNORE;
                      }
                      setUploadedZip(file);
                      return false;  // never auto-upload; we POST it on Submit
                    }}
                  >
                    <p className="ant-upload-drag-icon"><InboxOutlined /></p>
                    <p className="ant-upload-text">
                      {uploadedZip ? `Replace: ${uploadedZip.name}` : 'Click or drag your code .zip here'}
                    </p>
                    <p className="ant-upload-hint" style={{ fontSize: 11 }}>
                      Stays on the dashboard host until CIO approval. Sandbox runs in an isolated Docker container.
                    </p>
                  </Upload.Dragger>
                </Form.Item>

                {/* Framework auto-detection IS available for the zip path —
                    the backend extracts the zip and runs the same ACP scanner
                    on the unpacked code (vuln_scanner._extract_and_scan_zip
                    → UniversalScanner.scan() → primary_framework).
                    The detection result overrides anything the form provides
                    at app.py:5413, so a dropdown here is purely cosmetic.
                    Show the user that auto-detect will fire, on the same
                    /api/onboarding/detect-framework code path the github flow
                    relies on after clone. */}
                <Alert
                  type="info"
                  showIcon
                  icon={<ApiOutlined />}
                  style={{ marginBottom: 16 }}
                  message="Framework auto-detected after upload"
                  description={
                    <span style={{ fontSize: 12 }}>
                      Once you submit, ACP extracts your zip and the scanner
                      identifies the framework (LangGraph, CrewAI, Bedrock
                      AgentCore, Microsoft Agent Framework, OpenAI Agents,
                      MCP, etc.). The detected framework appears on your
                      onboarding request page within seconds of submit and
                      is what the BU and CIO reviewers see.
                    </span>
                  }
                />
              </>
            )}

            {sourceType === 'github' && (
            <Form.Item name="git_access_token" label="Git Access Token" rules={[{ required: true }]}
              extra="Enter your GitHub/GitLab token to browse repos. Stored encrypted.">
              <Input.Password placeholder="ghp_... or glpat-..." onChange={(e) => { setRepos(null); setHasToken(!!e.target.value); }} />
            </Form.Item>
            )}

            {sourceType === 'github' && !repos && hasToken && (
              <Button type="primary" icon={<PlusOutlined />} style={{ marginBottom: 16 }}
                loading={reposLoading}
                onClick={async () => {
                  setReposLoading(true);
                  try {
                    const t = form.getFieldValue('git_access_token');
                    const r = await api.get(
                      `/api/git/repos`,
                      { headers: { Authorization: `Bearer ${t}` } },
                    );
                    setRepos(r.data?.repos || []);
                    if (r.data?.error) message.error(r.data.error);
                  } catch { message.error('Failed to fetch repos'); }
                  setReposLoading(false);
                }}>
                Browse Repositories
              </Button>
            )}

            {sourceType === 'github' && repos && repos.length > 0 && (
              <Form.Item name="repo_url" label={`Select Repository (${repos.length} found)`} rules={[{ required: true }]}>
                <Select showSearch placeholder="Search and select repo..." optionFilterProp="label"
                  onChange={async (val: string) => {
                    const repo = repos.find((r: any) => r.url === val);
                    if (repo) {
                      form.setFieldValue('git_branch', repo.default_branch || 'main');
                      setSelectedRepo(repo.name);
                      setDirs(null);
                      setCurrentPath('');
                      setBranches(null);
                      // Auto-load branches
                      try {
                        const t = form.getFieldValue('git_access_token');
                        const br = await api.get(
                          `/api/git/branches?repo=${encodeURIComponent(repo.name)}`,
                          { headers: { Authorization: `Bearer ${t}` } },
                        );
                        setBranches(br.data?.branches || []);
                      } catch {}
                    }
                  }}
                  options={repos.map((r: any) => ({
                    value: r.url,
                    label: `${r.name} ${r.private ? '🔒' : '🌐'} ${r.language || ''}`,
                  }))} />
              </Form.Item>
            )}

            {sourceType === 'github' && branches && branches.length > 0 && (
              <Form.Item name="git_branch" label={`Branch (${branches.length} found)`}>
                <Select showSearch placeholder="Select branch"
                  onChange={() => { setDirs(null); setCurrentPath(''); }}
                  options={branches.map((b: any) => ({
                    value: b.name,
                    label: `${b.name} ${b.protected ? '🔒' : ''}`,
                  }))} />
              </Form.Item>
            )}

            {sourceType === 'github' && selectedRepo && (
              <Space style={{ marginBottom: 16 }}>
                <Button size="small" loading={dirsLoading} onClick={() => loadDirs(currentPath)}>
                  {dirs ? 'Refresh' : 'Browse Folders'}
                </Button>
                {currentPath && (
                  <Button size="small" onClick={() => {
                    const parent = currentPath.split('/').slice(0, -1).join('/');
                    setCurrentPath(parent);
                    form.setFieldValue('repo_subdir', parent);
                    loadDirs(parent);
                  }}>.. Up</Button>
                )}
                {currentPath && <Tag color="blue">{currentPath}</Tag>}
              </Space>
            )}

            {sourceType === 'github' && dirs && dirs.length > 0 && (
              <div style={{ marginBottom: 16 }}>
                <Space wrap size={4}>
                  {dirs.map((d: any) => (
                    <Button key={d.path} size="small" type={form.getFieldValue('repo_subdir') === d.path ? 'primary' : 'default'}
                      loading={dirsLoading}
                      onClick={() => {
                        form.setFieldValue('repo_subdir', d.path);
                        setCurrentPath(d.path);
                        loadDirs(d.path); // auto-load next level
                      }}>
                      📁 {d.name}
                    </Button>
                  ))}
                </Space>
              </div>
            )}

            {sourceType === 'github' && (
              <Form.Item name="repo_subdir" label="Subdirectory" extra="Selected from browser or type manually">
                <Input placeholder="e.g. clients/nivesh" />
              </Form.Item>
            )}
            {/* git_branch set by branch selector above */}

            <Alert type="info" style={{ marginTop: 8 }}
              message={
                sourceType === 'zip'
                  ? "On submit: zip extracted, AEGIS vulnerability scan + ACP scanner run on extracted code. Post-CIO approval, sandbox-verify produces a downloadable patch bundle."
                  : "On submit: AEGIS vulnerability scan runs immediately. Framework, sub-agents, and protocols auto-detected from code."
              } />

            {/* ── Framework Auto-Detection Badge ── */}
            {sourceType === 'github' && selectedRepo && (
              <Card size="small" style={{
                marginTop: 16, background: '#fafafa',
                borderLeft: `4px solid ${detectedFramework ? '#6366f1' : '#d1d5db'}`,
              }}>
                <Space size={12} align="center">
                  <ApiOutlined style={{ fontSize: 18, color: detectedFramework ? '#6366f1' : '#9ca3af' }} />
                  <div>
                    <Text style={{ fontSize: 12, color: '#6b7280' }}>Framework Detection</Text>
                    <div>
                      {fwDetecting ? (
                        <Tag color="processing">Scanning repository...</Tag>
                      ) : detectedFramework ? (
                        <Space size={8}>
                          <Tag color="purple" style={{ fontSize: 13, fontWeight: 600, padding: '2px 10px' }}>
                            {detectedFramework.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}
                          </Tag>
                          <Text style={{ fontSize: 11, color: '#16a34a' }}>Auto-detected from code</Text>
                        </Space>
                      ) : (
                        <Tag color="default">Auto-detect on submit</Tag>
                      )}
                    </div>
                  </div>
                </Space>
              </Card>
            )}

            <Form.Item name="description" label="Description" style={{ marginTop: 16 }}>
              <Input.TextArea rows={2} placeholder="What does this agent do?" />
            </Form.Item>
          </Card>
        )}

        {/* ── Step 3: Governance ── */}
        {step === 2 && (
          <Card title={<span>Governance Configuration</span>}>
            {/* ── Live Risk Score + Cost Calculator ──
                v33: pipeline-preview panel removed because the wizard
                onboards ANY kind of agent, not only credit-card underwriting.
                These two tiles are framework-agnostic (risk of the config +
                estimated monthly cost) and belong here. The user sees a
                real pipeline for THEIR agent on the Simulation page after
                the agent is registered and heartbeating. */}
            <div style={{
              display: 'flex', gap: 16, marginBottom: 20,
              background: '#fafbfc', borderRadius: 10, padding: 16,
              border: '1px solid #e5e7eb',
              justifyContent: 'flex-start',
            }}>
              {/* Risk Score Gauge */}
              <div style={{
                display: 'flex', flexDirection: 'column', alignItems: 'center',
                minWidth: 140, padding: '8px 16px',
                borderRight: '1px solid #e5e7eb',
              }}>
                <SafetyCertificateOutlined style={{ fontSize: 20, color: liveRiskInfo.color, marginBottom: 6 }} />
                <div style={{ fontSize: 36, fontWeight: 800, color: liveRiskInfo.color, lineHeight: 1 }}>
                  {liveRisk}
                </div>
                <Tag color={liveRiskInfo.color} style={{
                  margin: '6px 0 0', fontSize: 11, fontWeight: 700,
                  borderColor: liveRiskInfo.color, background: `${liveRiskInfo.color}15`,
                }}>
                  {liveRiskInfo.text} RISK
                </Tag>
                <div style={{ fontSize: 10, color: '#9ca3af', marginTop: 6 }}>
                  derived from current config
                </div>
              </div>

              {/* Monthly Cost Calculator */}
              <div style={{
                display: 'flex', flexDirection: 'column', alignItems: 'center',
                minWidth: 160, padding: '8px 16px',
              }}>
                <DollarOutlined style={{ fontSize: 20, color: '#6366f1', marginBottom: 6 }} />
                <div style={{ fontSize: 11, color: '#6b7280', marginBottom: 2, textTransform: 'uppercase', letterSpacing: 0.5, fontWeight: 600 }}>
                  Est. Monthly Cost
                </div>
                <div style={{ fontSize: 30, fontWeight: 700, color: '#111827', lineHeight: 1 }}>
                  ${liveCost.total}
                </div>
                <div style={{ fontSize: 10, color: '#9ca3af', marginTop: 6 }}>
                  Compute: ${liveCost.compute} + Platform: ${liveCost.platform}
                </div>
              </div>
            </div>

            <Form.Item name="criticality" label={<HelpLabel label="Criticality Level" field="criticality" />}>
              <Select options={[
                { value: 'STANDARD', label: 'STANDARD — Normal operations' },
                { value: 'HIGH', label: 'HIGH — Sensitive data' },
                { value: 'CRITICAL', label: 'CRITICAL — Financial/PII data' },
                { value: 'SUPER_CRITICAL', label: 'SUPER_CRITICAL — Regulatory-critical' },
              ]} />
            </Form.Item>

            {recommendation && (
              <Alert type="info" style={{ marginBottom: 16, borderLeft: `4px solid ${recommendation.color}` }}
                message={<Text style={{ color: recommendation.color, fontWeight: 600 }}>{recommendation.text}</Text>} />
            )}

            <Form.Item label="Load from Template">
              <Select placeholder="Select a governance template" allowClear onChange={handleTemplateLoad}
                options={(templates || []).map(t => ({ value: t.id, label: t.name }))} />
            </Form.Item>

            <Divider>Control Parameters</Divider>
            <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
              <Form.Item name="max_iterations" label={<HelpLabel label="Max Iterations" field="max_iterations" />}>
                <InputNumber min={1} max={500} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="token_budget" label={<HelpLabel label="Token Budget" field="token_budget" />}>
                <InputNumber min={0} step={1000} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="cost_budget" label={<HelpLabel label="Cost Budget ($)" field="cost_budget" />}>
                <InputNumber min={0} step={0.1} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="autonomy_tier" label={<HelpLabel label="Autonomy Tier" field="autonomy_tier" />}>
                <Select style={{ width: 160 }} options={[
                  { value: 'TIER_1', label: 'TIER_1 (Read-Only)' },
                  { value: 'TIER_2', label: 'TIER_2 (Supervised)' },
                  { value: 'TIER_3', label: 'TIER_3 (Autonomous)' },
                ]} />
              </Form.Item>
              <Form.Item name="bias_threshold" label={<HelpLabel label="Bias Threshold" field="bias_threshold" />}>
                <InputNumber min={0} max={1} step={0.01} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="latency_target_ms" label={<HelpLabel label="Latency Target (ms)" field="latency_target_ms" />}>
                <InputNumber min={100} step={100} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="cvss_block_threshold" label={<HelpLabel label="CVSS Block Threshold" field="cvss_block_threshold" />}>
                <InputNumber min={0} max={10} step={0.1} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="pre_deploy_red_team" label={<HelpLabel label="Pre-deploy Red Team" field="pre_deploy_red_team" />} valuePropName="checked">
                <Switch />
              </Form.Item>
            </Space>

            <>
                <Divider>Budget</Divider>
                <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
                  <Form.Item name="workflow_budget" label={<HelpLabel label="Total Budget ($)" field="workflow_budget" />}>
                    <InputNumber min={0} step={1} style={{ width: 140 }} />
                  </Form.Item>
                  <Form.Item name="per_million_token_cost" label={<HelpLabel label="Per Million Tokens ($)" field="per_million_tokens" />}>
                    <InputNumber min={0} step={0.01} style={{ width: 160 }} />
                  </Form.Item>
                  <Form.Item name="budget_extension_limit" label={<HelpLabel label="Extension Limit ($)" field="budget_extension" />}>
                    <InputNumber min={0} step={1} style={{ width: 140 }} />
                  </Form.Item>
                  <Form.Item name="budget_extendable" label="Extendable?" valuePropName="checked">
                    <Switch />
                  </Form.Item>
                </Space>
            </>

            <Divider>Compliance Frameworks</Divider>
            <Form.Item name="compliance_frameworks">
              <Checkbox.Group options={COMPLIANCE_FRAMEWORKS} />
            </Form.Item>

            <Divider>Advanced Security Controls (Q28-Q35)</Divider>
            <Space style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
              <Form.Item name="hallucination_threshold" label={<HelpLabel label="Hallucination Threshold" field="hallucination_threshold" />}>
                <InputNumber min={0} max={1} step={0.05} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="injection_sensitivity" label={<HelpLabel label="Injection Sensitivity" field="injection_sensitivity" />}>
                <InputNumber min={0} max={1} step={0.05} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="tool_default_deny" label={<HelpLabel label="Default Deny Tools" field="tool_default_deny" />} valuePropName="checked">
                <Switch />
              </Form.Item>
              <Form.Item name="memory_pii_mode" label={<HelpLabel label="PII Mode" field="memory_pii_mode" />}>
                <Select style={{ width: 140 }} options={[
                  { value: 'redact', label: 'Redact' },
                  { value: 'block', label: 'Block' },
                  { value: 'allow', label: 'Allow' },
                ]} />
              </Form.Item>
              <Form.Item name="memory_retention_days" label={<HelpLabel label="Retention Days" field="memory_retention_days" />}>
                <InputNumber min={1} max={365} style={{ width: 120 }} />
              </Form.Item>
              <Form.Item name="provenance_watermark" label={<HelpLabel label="AI Watermark" field="provenance_watermark" />} valuePropName="checked">
                <Switch />
              </Form.Item>
              <Form.Item name="rate_limit_global" label={<HelpLabel label="Global Rate Limit" field="rate_limit_global" />}>
                <InputNumber min={10} max={10000} style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="default_classification" label={<HelpLabel label="Classification Level" field="default_classification" />}>
                <Select style={{ width: 160 }} options={[
                  { value: 'PUBLIC', label: 'PUBLIC' },
                  { value: 'INTERNAL', label: 'INTERNAL' },
                  { value: 'CONFIDENTIAL', label: 'CONFIDENTIAL' },
                  { value: 'RESTRICTED', label: 'RESTRICTED' },
                ]} />
              </Form.Item>
              <Form.Item name="cross_bu_consent" label={<HelpLabel label="Cross-BU Consent" field="cross_bu_consent" />} valuePropName="checked">
                <Switch />
              </Form.Item>
            </Space>

            <Divider style={{ fontWeight: 700, fontSize: 15 }}>
              Active Controls
            </Divider>

            {/* v31: collapsible category cards. Default collapsed — 5 compact
                group cards instead of 32 checkboxes spilling down the page.
                Each header has a master toggle that sets/clears the whole
                group at once via form.setFieldValue. */}
            {(() => {
              // useWatch subscribes to form changes so master-toggle clicks
              // re-render panel headers with updated counts.
              const selected: string[] = watchedEnabledControls || [];
              const totalIds = CONTROL_GROUPS.flatMap(g => g.controls.map(c => c.id));
              const enabledCount = selected.filter(id => totalIds.includes(id)).length;
              // Q's BLOCK cards that target the `enabled_controls` field —
              // echoed inline here at the top of the panel so the operator
              // sees the warning right next to the controls they need to
              // change. Same advice still appears in the right-rail card
              // for the bird's-eye view; this is a redundancy-on-purpose.
              const enabledControlsBlocks = qAdvice.filter(
                a => a.severity === 'block' && a.field === 'enabled_controls',
              );

              const toggleGroup = (groupIds: string[], checked: boolean) => {
                const current = new Set<string>(form.getFieldValue('enabled_controls') || []);
                if (checked) groupIds.forEach(id => current.add(id));
                // Always-on IDs are NOT in groupIds (they're invisible to
                // the user) so they're never accidentally cleared by
                // toggleGroup. setAll(false) below also preserves them.
                else groupIds.forEach(id => current.delete(id));
                form.setFieldValue('enabled_controls', Array.from(current));
              };
              const setAll = (checked: boolean) => {
                // Always-on controls survive Clear-all — they're forced.
                const alwaysOnIds = ALWAYS_ON_CONTROLS.map(c => c.id);
                form.setFieldValue(
                  'enabled_controls',
                  checked ? [...totalIds, ...alwaysOnIds] : [...alwaysOnIds],
                );
              };

              return (
                <>
                  <div style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                    gap: 12, padding: '10px 14px', marginBottom: 12,
                    background: 'linear-gradient(90deg, #eef2ff 0%, #f5f3ff 100%)',
                    border: '1px solid #e0e7ff', borderRadius: 8,
                  }}>
                    <div>
                      <Text strong style={{ fontSize: 14, color: '#4338ca' }}>
                        {enabledCount} of {totalIds.length} configurable
                        {' '}+ {ALWAYS_ON_CONTROLS.length} always-on
                      </Text>
                      <div style={{ fontSize: 12, color: '#6b7280', marginTop: 2 }}>
                        Click a category to fine-tune — or leave everything on (recommended for banking).
                      </div>
                    </div>
                    <Space>
                      <Button size="small" onClick={() => setAll(true)}>Enable all</Button>
                      <Button size="small" onClick={() => setAll(false)}>Clear all</Button>
                    </Space>
                  </div>

                  {/* Inline BLOCK echo — Q's enabled_controls cards rendered
                      directly above the panel they refer to so the operator
                      doesn't have to triangulate with the right rail. */}
                  {enabledControlsBlocks.map(a => (
                    <Alert
                      key={a.code}
                      type="error"
                      showIcon
                      style={{ marginBottom: 12 }}
                      message={`Q is blocking — ${a.code}`}
                      description={
                        <div>
                          <div style={{ marginBottom: 8 }}>{a.message}</div>
                          {a.recommended_change && (
                            <Space>
                              <Button
                                size="small"
                                type="primary"
                                onClick={() => applyQRecommendation(a.recommended_change as Record<string, any>)}
                              >
                                Apply Q's fix
                              </Button>
                              <Button size="small" onClick={() => dismissQAdvice(a.code, a.severity)}>
                                Dismiss
                              </Button>
                            </Space>
                          )}
                        </div>
                      }
                    />
                  ))}

                  {/* Always-on subsection — Q6 + Q15 are forced by policy
                      and have no toggle. Showing them here (locked) closes
                      the "30 of 30" lie and explains WHY they can't be
                      disabled at onboarding. */}
                  <div style={{
                    padding: '10px 14px', marginBottom: 12,
                    background: '#fafafa', border: '1px solid #e5e7eb',
                    borderLeft: '3px solid #94a3b8', borderRadius: 8,
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                      <span style={{ fontSize: 14 }}>🔒</span>
                      <Text strong style={{ fontSize: 13, color: '#475569' }}>
                        Always-on per policy
                      </Text>
                      <Tooltip title="These run on every agent and can't be disabled at onboarding. The relaxation engine reviews them after 30 calm days.">
                        <QuestionCircleOutlined style={{ color: '#94a3b8', fontSize: 12 }} />
                      </Tooltip>
                    </div>
                    <div style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
                      gap: '4px 16px',
                    }}>
                      {ALWAYS_ON_CONTROLS.map(ctrl => (
                        <Checkbox key={ctrl.id} checked disabled style={{ fontSize: 12, alignItems: 'flex-start' }}>
                          <div>
                            <span style={{ fontWeight: 600, color: '#475569' }}>{ctrl.id}</span>{' '}
                            <span style={{ fontWeight: 500 }}>{ctrl.name}</span>
                          </div>
                          <div style={{ color: '#94a3b8', fontSize: 11 }}>{ctrl.desc}</div>
                        </Checkbox>
                      ))}
                    </div>
                  </div>

                  <Form.Item name="enabled_controls" valuePropName="value" style={{ marginBottom: 0 }}>
                    <Checkbox.Group style={{ width: '100%' }}>
                      <Collapse
                        bordered={false}
                        defaultActiveKey={[]}
                        style={{ background: 'transparent' }}
                        items={CONTROL_GROUPS.map(group => {
                          const groupIds = group.controls.map(c => c.id);
                          const pickedInGroup = groupIds.filter(id => selected.includes(id)).length;
                          const allOn = pickedInGroup === groupIds.length;
                          const someOn = pickedInGroup > 0 && !allOn;
                          return {
                            key: group.title,
                            style: {
                              marginBottom: 8,
                              background: '#fff',
                              border: `1px solid ${group.color}33`,
                              borderLeft: `3px solid ${group.color}`,
                              borderRadius: 8,
                              overflow: 'hidden',
                            },
                            label: (
                              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                                <Checkbox
                                  indeterminate={someOn}
                                  checked={allOn}
                                  onClick={(e) => e.stopPropagation()}
                                  onChange={(e) => toggleGroup(groupIds, e.target.checked)}
                                />
                                <span style={{ fontWeight: 700, fontSize: 14, color: group.color }}>
                                  {group.title}
                                </span>
                                <Tag color={allOn ? 'success' : someOn ? 'warning' : 'default'}
                                     style={{ marginLeft: 'auto', fontWeight: 600 }}>
                                  {pickedInGroup}/{groupIds.length}
                                </Tag>
                              </div>
                            ),
                            children: (
                              <div style={{
                                display: 'grid',
                                gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))',
                                gap: '6px 16px',
                                paddingLeft: 4,
                              }}>
                                {group.controls.map(ctrl => (
                                  <Checkbox key={ctrl.id} value={ctrl.id} style={{ fontSize: 12, alignItems: 'flex-start' }}>
                                    <div>
                                      <span style={{ fontWeight: 600, color: '#6366f1' }}>{ctrl.id}</span>{' '}
                                      <span style={{ fontWeight: 500 }}>{ctrl.name}</span>
                                    </div>
                                    <div style={{ color: '#9ca3af', fontSize: 11, marginLeft: 0 }}>{ctrl.desc}</div>
                                  </Checkbox>
                                ))}
                              </div>
                            ),
                          };
                        })}
                      />
                    </Checkbox.Group>
                  </Form.Item>
                </>
              );
            })()}
          </Card>
        )}

        {/* ── Step 5: Review ── */}
        {step === 3 && (
          <Card title="Review & Submit">
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="Business Unit">{reviewData.bu} {buData?.code ? <Tag color="purple" style={{ fontFamily: 'monospace', marginLeft: 4 }}>{buData.code}</Tag> : null}</Descriptions.Item>
              <Descriptions.Item label="Process">{reviewData.process_name} {processData?.code ? <Tag style={{ fontFamily: 'monospace', marginLeft: 4 }}>{processData.code}</Tag> : null}</Descriptions.Item>
              {buData?.cost_center && <Descriptions.Item label="Cost Center">{buData.cost_center}</Descriptions.Item>}
              {buData?.region && <Descriptions.Item label="Data Region"><Tag>{buData.region}</Tag></Descriptions.Item>}
              {buData?.annual_budget > 0 && <Descriptions.Item label="BU Budget">{buData.currency || '$'}{buData.annual_budget?.toLocaleString()}</Descriptions.Item>}
              {processData?.owner_email && <Descriptions.Item label="Process Owner">{processData.owner_email}</Descriptions.Item>}
              <Descriptions.Item label="Risk Level"><Tag color={
                reviewData.risk_level === 'CRITICAL' ? 'red' : reviewData.risk_level === 'HIGH' ? 'orange' : 'green'
              }>{reviewData.risk_level}</Tag></Descriptions.Item>
              <Descriptions.Item label="Agent Code">
                <Tag color="purple" style={{ fontFamily: 'monospace' }}>{(reviewData.agent_code || '').toUpperCase()}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Agent Name">{reviewData.agent_name}</Descriptions.Item>
              <Descriptions.Item label="Framework"><Tag color="blue">Auto-detect from repo</Tag></Descriptions.Item>
              <Descriptions.Item label="Type"><Tag>Auto-detect from repo</Tag></Descriptions.Item>
              <Descriptions.Item label="Criticality"><Tag color={CRITICALITY_RECOMMENDATIONS[reviewData.criticality]?.color}>{reviewData.criticality}</Tag></Descriptions.Item>
              <Descriptions.Item label="Max Iterations">{reviewData.max_iterations}</Descriptions.Item>
              <Descriptions.Item label="Cost Budget">${reviewData.cost_budget}</Descriptions.Item>
              <Descriptions.Item label="Autonomy Tier">{reviewData.autonomy_tier}</Descriptions.Item>
              <Descriptions.Item label="Token Budget">{reviewData.token_budget?.toLocaleString()}</Descriptions.Item>
              <Descriptions.Item label="Hallucination Threshold">{reviewData.hallucination_threshold || 0.7}</Descriptions.Item>
              <Descriptions.Item label="Injection Sensitivity">{reviewData.injection_sensitivity || 0.7}</Descriptions.Item>
              <Descriptions.Item label="Default Deny Tools">{reviewData.tool_default_deny ? 'Yes' : 'No'}</Descriptions.Item>
              <Descriptions.Item label="PII Mode"><Tag>{reviewData.memory_pii_mode || 'redact'}</Tag></Descriptions.Item>
              <Descriptions.Item label="Retention Days">{reviewData.memory_retention_days || 90}</Descriptions.Item>
              <Descriptions.Item label="AI Watermark">{reviewData.provenance_watermark !== false ? 'Yes' : 'No'}</Descriptions.Item>
              <Descriptions.Item label="Rate Limit">{reviewData.rate_limit_global || 100}/min</Descriptions.Item>
              <Descriptions.Item label="Classification"><Tag>{reviewData.default_classification || 'INTERNAL'}</Tag></Descriptions.Item>
              <Descriptions.Item label="Cross-BU Consent">{reviewData.cross_bu_consent !== false ? 'Required' : 'No'}</Descriptions.Item>
            </Descriptions>

            <Alert type="info" style={{ marginTop: 16 }}
              message="On submit: AEGIS vulnerability scanner runs immediately. BU Head and CIO will review the scan results before approval. ACP governance code is injected only after CIO approves." />
          </Card>
        )}

        {/* Navigation */}
        <Space style={{ marginTop: 24 }}>
          {step > 0 && <Button onClick={() => setStep(s => s - 1)}>Previous</Button>}
          {step < 3 && <Button type="primary" onClick={() => setStep(s => s + 1)}>Next</Button>}
          {step === 3 && (
            <Button type="primary" size="large" onClick={handleSubmit}
              loading={submitOnboarding.isPending || uploadOnboarding.isPending}>
              Submit for BU Head Approval
            </Button>
          )}
        </Space>
      </Form>
        </Col>

        {/* ── v59.0: Q's onboarding guidance rail ── */}
        <Col xs={24} lg={8}>
          <Card
            size="small"
            style={{ position: 'sticky', top: 16, borderLeft: '3px solid #6366f1' }}
            title={
              <Space>
                <RobotOutlined style={{ color: '#6366f1' }} />
                <Text strong>Q's guidance</Text>
                {qLoading && <Spin size="small" />}
                {qBlockCount > 0 && <Tag color="red">{qBlockCount} block</Tag>}
                {qWarnCount > 0 && <Tag color="orange">{qWarnCount} warn</Tag>}
                {qError && !qLoading && <Tag color="default">offline</Tag>}
              </Space>
            }
          >
            {qError && (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 8, fontSize: 12 }}
                message={<Text style={{ fontSize: 12 }}>Q is offline — submit will not be evaluated</Text>}
                description={<Text type="secondary" style={{ fontSize: 11 }}>{qError}</Text>}
              />
            )}
            {qAdvice.length === 0 && !qError ? (
              <Text type="secondary" style={{ fontSize: 12 }}>
                {qLoading
                  ? 'Reviewing your onboarding choices…'
                  : "Looks clean. I'll keep watching as you change fields. Pick a Business Unit to start."}
              </Text>
            ) : qAdvice.length === 0 ? null : (
              <Space direction="vertical" size={8} style={{ width: '100%' }}>
                {qAdvice.map(a => (
                  <Alert
                    key={a.code}
                    type={a.severity === 'block' ? 'error' : a.severity === 'warn' ? 'warning' : 'info'}
                    showIcon
                    message={
                      <Text strong style={{ fontSize: 12 }}>
                        {a.severity === 'block' ? 'BLOCKING' : a.severity === 'warn' ? 'WARNING' : 'INFO'}
                        {' · '}{a.field}
                      </Text>
                    }
                    description={
                      <div style={{ fontSize: 12 }}>
                        <p style={{ margin: '4px 0' }}>{a.message}</p>
                        <Space size={6} wrap>
                          {Object.keys(a.recommended_change || {}).length > 0 && (
                            <Button size="small" type="primary"
                              onClick={() => applyQRecommendation(a.recommended_change)}>
                              {a.recommended_change?._action === 'navigate'
                                ? `Go to ${a.recommended_change.url} →`
                                : "Apply Q's fix"}
                            </Button>
                          )}
                          <Button size="small" type="text"
                            onClick={() => dismissQAdvice(a.code, a.severity)}>
                            Dismiss
                          </Button>
                        </Space>
                      </div>
                    }
                  />
                ))}
              </Space>
            )}
          </Card>
        </Col>
      </Row>
    </>
  );
}
