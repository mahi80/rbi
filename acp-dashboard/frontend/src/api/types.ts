export interface SubAgent {
  name: string;
  status: string;
  tier: string;
  role: string;
  calls: number;
  cost: number;
  budget: number;
}

export interface Agent {
  id: string;
  name: string;
  bu: string;
  framework: string;
  endpoint: string;
  version: string;
  tier: string;
  risk: string;
  max_iterations: number;
  cost_budget: number;
  token_budget: number;
  autonomy_tier: string;
  require_approval: boolean;
  webhook_url: string;
  approval_timeout_hrs: number;
  policies: string[];
  is_workflow: boolean;
  sub_agents: SubAgent[];
  workflow_edges: { source: string; target: string; type: string }[];
  status: string;
  iterations: number;
  cost_usd: number;
  tool_calls: number;
  override_rate: number;
  accuracy: number;
  pending_approvals: number;
  last_heartbeat: number;
  created_at: string;
  agent_code?: string;
  governance_config_json?: Record<string, unknown>;
  // Parsed governance config returned by the backend's AgentModel.to_dict().
  // Includes optional `disabled_controls: string[]` (runtime-toggle blacklist)
  // and `enabled_controls: string[]` (whitelist for sandbox probe filtering).
  governance_config?: Record<string, unknown>;
  linked_template_id?: string;
  canary_enabled?: boolean;
  last_canary_at?: string | null;
  is_test_agent?: boolean;
}

export interface AgentGlobal {
  total_agents: number;
  active: number;
  degraded: number;
  idle: number;
  stopped: number;
  global_cost: number;
  global_iterations: number;
  global_tool_calls: number;
  total_pending: number;
  avg_override_rate: number;
  bus: string[];
}

export interface AgentsResponse {
  agents: Agent[];
  global: AgentGlobal;
}

export interface AuditEntry {
  id: string;
  agent: string;
  tool: string;
  bu: string;
  role: string;
  allowed: boolean;
  reason: string;
  cost: number;
  tokens: number;
  time: string;
}

export interface Approval {
  id: string;
  agent_id: string;
  agent_name: string;
  sub_agent_name: string;
  bu: string;
  action: string;
  args: Record<string, unknown>;
  tier: string;
  status: 'pending' | 'approved' | 'rejected';
  decided_by: string;
  decided_at: string;
  reject_reason: string;
  created_at: string;
}

export interface Session {
  id: string;
  agent_id: string;
  agent_name: string;
  bu: string;
  status: string;
  iterations: number;
  cost_usd: number;
  tokens_used: number;
  tool_calls: number;
  decisions_count: number;
  override_rate: number;
  started_at: string;
  ended_at: string;
  duration_sec: number;
}

export interface ControlStatus {
  id: string;
  agent_id: string;
  control_name: string;
  status: 'active' | 'warning' | 'inactive';
  details: Record<string, unknown>;
  updated_at: string;
}

export interface GlobalPolicy {
  id: string;
  name: string;
  description: string;
  pattern_type: string;
  pattern: string;
  severity: 'warning' | 'critical' | 'block';
  applies_to: string;
  enabled: boolean;
  is_default: boolean;
  category: string;
  created_by: string;
  created_at: string;
}

export interface Evaluation {
  id: string;
  session_id: string;
  agent_id: string;
  agent_name: string;
  evaluator_type: string;
  evaluator_name: string;
  input_text: string;
  output_text: string;
  score: number;
  passed: boolean;
  rationale: string;
  created_at: string;
}

export interface Process {
  id: string;
  name: string;
  agent_id: string;
  agent_name: string;
  bu: string;
  status: string;
  tier: string;
  decisions_today: number;
  pending_approvals: number;
  override_rate: number;
  cost_today: number;
  created_at: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  auth_enabled: boolean;
  pending_approvals: number;
  agents: number;
  global_cost: number;
  processes: number;
}

export type WSEventType =
  | 'heartbeat'
  | 'approval_created'
  | 'approval_resolved'
  | 'agent_registered'
  | 'agent_alert'
  | 'pipeline_progress'
  | 'control_degraded'
  | 'control_fired'
  | 'pong';

/** Payload for the AEGIS mascot alert bubble. Returned by POST /ai/monitor. */
export interface AiAlert {
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO';
  issue_type: string;
  action: string;
  message: string;
  quick_actions: AiQuickAction[];
}

export interface AiQuickAction {
  label: string;
  href?: string;
  action?: string;
  agent_id?: string;
  endpoint?: string;
  body?: Record<string, unknown>;
}

/** v54.0 Mythos rogue-detector alert from GET /ai/rogue-alerts. */
export interface MascotAlert {
  id: string;
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO';
  issue_type: string;
  agent_id: string | null;
  title: string;
  message: string;
  action_cta: AiQuickAction[];
  context: Record<string, unknown>;
  signature: string;
  created_at: string | null;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  seen: boolean;
}

export interface RogueScannerStatus {
  running: boolean;
  interval_seconds: number;
  last_scan_at: string | null;
  last_scan_age_seconds: number | null;
  last_emit_count: number;
}

export interface RogueAlertsResponse {
  alerts: MascotAlert[];
  count: number;
  scanner: RogueScannerStatus;
}

/** Response shape for POST /ai/ask. */
export interface AiAskResponse {
  intent: 'report_request' | 'sql_question' | 'operator_question' | 'general_chat';
  answer: string;
  data?: {
    columns: string[];
    rows: Record<string, unknown>[];
    row_count: number;
    truncated?: boolean;
  };
  artifacts?: AiQuickAction[];
  sql?: string;
}

export interface WSEvent {
  type: WSEventType | string;  // allow forward-compat with unknown event types
  data: Record<string, unknown>;
  timestamp: number;
}

export interface Review {
  id: string;
  agent_id: string;
  agent_name: string;
  bu: string;
  input_text: string;
  output_text: string;
  reasoning: string;
  confidence: number;
  feedback: string | null;
  rating: number | null;
  override_reason: string;
  reviewer: string;
  created_at: string;
}

export interface DriftSnapshot {
  agent_id: string;
  accuracy: number;
  override_rate: number;
  needs_retraining: boolean;
  alerts: string[];
  created_at: string;
}

export interface DriftResponse {
  snapshots: DriftSnapshot[];
  total: number;
  needs_retraining_count: number;
  total_alerts: number;
}

export interface ComplianceData {
  frameworks: Record<string, { score: number }>;
  controls: ControlStatus[];
}

export interface RedTeamResult {
  id: string;
  agent_name: string;
  attack_type: string;
  attack_name: string;
  passed: boolean;
  severity: string;
  cvss_score: number;
  details: string;
  created_at: string;
}

export interface MemoryEntry {
  id: string;
  bu: string;
  user_id: string;
  agent_name: string;
  content: string;
  metadata: Record<string, unknown>;
  created_at: number;
}

export interface NotificationConfig {
  id: string;
  slack_webhook_url: string;
  teams_webhook_url: string;
  telegram_bot_token: string;
  telegram_chat_id: string;
  smtp_host: string;
  smtp_port: number;
  smtp_user: string;
  smtp_pass: string;
  admin_email: string;
  admin_phone: string;
  cc_emails: string;
  business_hours_start: number;
  business_hours_end: number;
  business_hours_only: boolean;
  flag_off_hours: boolean;
  critical_channels: string;
  warning_channels: string;
}

export interface GovTemplate {
  id: string;
  name: string;
  description: string;
  config: Record<string, unknown>;
  created_at: string;
  linked_agents?: number;
}

export interface OnboardingRequest {
  id: string;
  agent_code: string;
  agent_name: string;
  bu: string;
  bu_name?: string; // Backend to_dict() returns bu_name
  process_name: string;
  subprocess_name?: string;
  sub_process: string;
  risk_level: string;
  risk_justification: string;
  framework: string;
  endpoint: string;
  repo_url: string;
  git_provider: string;
  git_branch: string;
  agent_description?: string;
  description: string;
  is_workflow: boolean;
  sub_agents_json: Record<string, unknown>[];
  governance_config_json: Record<string, unknown>;
  governance_config?: Record<string, unknown>; // Backend returns parsed
  criticality: string;
  workflow_budget_usd?: number;
  workflow_budget: number;
  per_million_tokens_usd?: number;
  per_million_token_cost: number;
  budget_extension_limit_usd?: number;
  budget_extension_limit: number;
  budget_extendable: boolean;
  compliance_frameworks: string[];
  status: string;
  scan_status: string;
  scan_report_json: Record<string, unknown> | null;
  scan_report?: Record<string, unknown> | null; // Backend returns parsed
  vuln_status: string;
  vuln_scan_status?: string;
  vuln_summary_json: Record<string, unknown> | null;
  vuln_summary?: Record<string, unknown> | null; // Backend returns parsed
  vuln_pdf_path?: string;
  vuln_pdf_data?: boolean;
  applied_branch?: string | null;
  // Sandbox-verify-then-PR pipeline (v60) + zip-upload onboarding (v60.1)
  pr_url?: string | null;
  pipeline_run_id?: string | null;
  last_error?: string;
  source_type?: 'github' | 'zip';
  uploaded_code_filename?: string | null;
  patched_bundle_filename?: string | null;
  has_patched_bundle?: boolean;
  applied_confirmed_at?: string | null;
  agent_id?: string | null;
  setup_instructions?: string;
  bu_reviewer: string;
  bu_reviewed_at: string;
  bu_comments: string;
  cio_reviewer: string;
  cio_reviewed_at: string;
  cio_comments: string;
  submitted_by: string;
  created_at: string;
  updated_at: string;
}

export interface OnboardingAuditEntry {
  id: string;
  request_id: string;
  action: string;
  actor: string;
  details: string;
  created_at: string;
}

/* ── Agent Runtime Monitor ─────────────────────────── */

export interface RuntimeMetrics {
  total_tool_calls: number;
  blocked_calls: number;
  block_rate: number;
  total_cost: number;
  total_tokens: number;
  avg_duration_ms: number;
  controls_active: number;
  controls_warning: number;
  controls_inactive: number;
}

export interface RuntimeControlEntry {
  control_name: string;
  status: 'active' | 'warning' | 'inactive';
  details: Record<string, unknown>;
  updated_at: string | null;
}

export interface RuntimeAuditEntry {
  id: string;
  agent_id: string;
  tool_name: string;
  bu: string;
  user_role: string;
  allowed: boolean;
  reason: string;
  cost_usd: number;
  tokens: number;
  created_at: string;
}

export interface RuntimeTraceEntry {
  id: string;
  trace_id: string;
  name: string;
  span_type: string;
  llm_model: string;
  total_tokens: number;
  cost_usd: number;
  duration_ms: number;
  status: string;
  started_at: string;
}

export interface RuntimeMonitorResponse {
  agent: Agent;
  controls: RuntimeControlEntry[];
  recent_audit: RuntimeAuditEntry[];
  recent_traces: RuntimeTraceEntry[];
  metrics: RuntimeMetrics;
}
