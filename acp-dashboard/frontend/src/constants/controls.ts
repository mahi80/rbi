/**
 * Governance control groups — shared between onboarding form and agent management.
 *
 * Inventory (matches `acp-sdk/acp/controls/_meta.py`: 37 contiguous Q1-Q37):
 *  - 36 user-configurable controls in CONTROL_GROUPS (toggleable in onboarding).
 *  - 1 always-on display row (ALWAYS_ON_CONTROLS) — Output Scan, an internal
 *    helper that runs unconditionally; rendered as a locked checkbox so the
 *    operator can SEE that it's forced.
 *  - RESERVED_CONTROLS now empty — Q20/Q25/Q26/Q27/Q36 ship in v59.6.
 *
 * Total = 37 active controls (Q1-Q37). Q37 Infrastructure Guard ships in acp-sdk 0.8.0.
 */

export interface ControlDef {
  id: string;
  name: string;
  desc: string;
}

export interface ControlGroup {
  title: string;
  color: string;
  controls: ControlDef[];
}

export const CONTROL_GROUPS: ControlGroup[] = [
  { title: 'Safety & Security', color: '#1890ff', controls: [
    { id: 'Q1', name: 'Loop Guard', desc: 'Prevents infinite loops and runaway cost' },
    { id: 'Q8', name: 'Data Security', desc: 'PII/credential scanning in inputs and outputs' },
    { id: 'Q18', name: 'Multi-Tenancy', desc: 'Cross-BU data isolation' },
    { id: 'Q20', name: 'Agent Auth', desc: 'Per-agent identity + signed-intent verification on tool calls' },
    { id: 'Q23', name: 'Red Team', desc: 'Adversarial defense and prompt injection blocking' },
    { id: 'Q25', name: 'PII / DLP', desc: 'Multi-jurisdiction PII detection on tool outputs (block / redact / log)' },
    { id: 'Q29', name: 'Injection Firewall', desc: 'Semantic prompt injection detection' },
    { id: 'Q33', name: 'Rate Limiter', desc: 'Tool call rate limiting per minute' },
    { id: 'Q34', name: 'Confidentiality', desc: 'Data classification enforcement' },
    { id: 'Q36', name: 'MCP Server Trust', desc: 'Supply-chain pinning for MCP servers (TOFU manifest fingerprint, drift alerts)' },
    { id: 'Q37', name: 'Infrastructure Guard', desc: 'Blocks cloud-metadata / link-local targets, per-agent destination allowlist, outbound attack filter' },
  ]},
  { title: 'Cost & Performance', color: '#52c41a', controls: [
    { id: 'Q11', name: 'Cost Control', desc: '3-tier budget enforcement (soft/approval/hard)' },
    { id: 'Q22', name: 'SLA Monitor', desc: 'Response time tracking and breach alerts' },
    { id: 'Q16', name: 'Dependency Mgr', desc: 'Circuit breaker for downstream services' },
    { id: 'Q10', name: 'Drift Detection', desc: 'Detect silent quality degradation' },
    { id: 'Q7', name: 'Quality', desc: 'Decision quality scoring and thresholds' },
  ]},
  { title: 'Compliance & Audit', color: '#722ed1', controls: [
    { id: 'Q13', name: 'Compliance', desc: 'EU AI Act, GDPR, RBI FREE-AI mapping' },
    { id: 'Q4', name: 'Tracing', desc: 'Full audit trail for every tool call' },
    { id: 'Q15', name: 'Explainability', desc: 'Chain-of-thought logging for regulators' },
    { id: 'Q19', name: 'Consent', desc: 'Data processing consent management' },
    { id: 'Q14', name: 'Fairness', desc: 'Bias detection across demographics' },
    { id: 'Q26', name: 'Data Residency', desc: 'Per-region egress enforcement (RBI / DPDP / GDPR / etc.)' },
    { id: 'Q32', name: 'Provenance', desc: 'AI output watermarking (EU AI Act Art. 50)' },
    { id: 'Q35', name: 'Data Flow', desc: 'Cross-BU data transfer tracking' },
  ]},
  { title: 'Governance & Control', color: '#fa8c16', controls: [
    { id: 'Q2', name: 'Policy Engine', desc: 'Business rule enforcement' },
    { id: 'Q3', name: 'Prompt Registry', desc: 'Prompt version control' },
    { id: 'Q12', name: 'Feedback', desc: 'Continuous learning feedback capture' },
    { id: 'Q21', name: 'Disaster Recovery', desc: 'State checkpointing for recovery' },
    { id: 'Q31', name: 'Memory Governance', desc: 'PII handling in agent memory (GDPR)' },
    { id: 'Q30', name: 'Tool Permissions', desc: 'Allow/deny list for agent tools' },
  ]},
  { title: 'Operations', color: '#13c2c2', controls: [
    { id: 'Q24', name: 'Orchestrator', desc: 'Deadlock detection in multi-agent workflows' },
    { id: 'Q5', name: 'Saga Pattern', desc: 'Transaction rollback on partial failure' },
    { id: 'Q9', name: 'Determinism', desc: 'JSON schema validation for predictable outputs' },
    { id: 'Q17', name: 'Experiments', desc: 'A/B testing and feature flags' },
    { id: 'Q27', name: 'Incident Escalation', desc: 'Auto-page on P1/P2 incidents (Slack/Teams/CERT-In) when other controls block' },
    { id: 'Q28', name: 'Hallucination Guard', desc: 'Grounding check to block fabricated claims' },
  ]},
];

export const ALL_CONTROL_IDS = CONTROL_GROUPS.flatMap(g => g.controls.map(c => c.id));

// Always-on controls — applied to every agent unconditionally, not user-toggleable.
export const ALWAYS_ON_CONTROLS: ControlDef[] = [
  { id: 'Q6',  name: 'Output Scan', desc: 'Output content scanning (PII, secrets, toxicity) — always-on' },
  { id: 'Q15', name: 'Agent Auth',  desc: 'Agent identity + API key verification — always-on' },
];

// v59.6 — RESERVED_CONTROLS now empty. Q20/Q25/Q26/Q27/Q36 (the
// previously-reserved slots) ship as toggleable controls in
// CONTROL_GROUPS above. The constant is kept (rather than removed) for
// backwards compatibility with any consumer that imports the symbol;
// future "real" reservations would live here.
export const RESERVED_CONTROLS: ControlDef[] = [];

// Single source of truth for every Q-slot, Q1 through Q37.
// Used by the Onboarding Approvals modal, Runtime Monitor, and any UI that enumerates controls.
export type ControlStatus = 'toggleable' | 'always_on' | 'reserved';

export interface ControlRef extends ControlDef {
  status: ControlStatus;
}

export const ALL_CONTROLS_BY_ID: Record<string, ControlRef> = (() => {
  const map: Record<string, ControlRef> = {};
  CONTROL_GROUPS.forEach(g => g.controls.forEach(c => {
    map[c.id] = { ...c, status: 'toggleable' };
  }));
  ALWAYS_ON_CONTROLS.forEach(c => { map[c.id] = { ...c, status: 'always_on' }; });
  RESERVED_CONTROLS.forEach(c => { map[c.id] = { ...c, status: 'reserved' }; });
  return map;
})();

// Ordered list Q1..Q37 for display — falls back to a stub if a slot is unknown.
export const ALL_Q_SLOTS: ControlRef[] = Array.from({ length: 37 }, (_, i) => {
  const id = `Q${i + 1}`;
  return ALL_CONTROLS_BY_ID[id] || { id, name: `Reserved (${id})`, desc: 'Reserved slot', status: 'reserved' };
});

// Counts for summary text.
export const CONTROL_COUNTS = {
  toggleable: ALL_CONTROL_IDS.length,
  always_on: ALWAYS_ON_CONTROLS.length,
  reserved: RESERVED_CONTROLS.length,
  active_total: ALL_CONTROL_IDS.length + ALWAYS_ON_CONTROLS.length,
  slot_total: 37,
};
