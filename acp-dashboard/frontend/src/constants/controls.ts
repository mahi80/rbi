/**
 * Governance control groups — shared between onboarding form and agent management.
 *
 * Active control inventory:
 *  - 30 user-configurable controls (CONTROL_GROUPS below) — toggleable in the
 *    onboarding form's Active Controls panel.
 *  - 2 always-on controls (ALWAYS_ON_CONTROLS) — Q6 OutputScan + Q15 AgentAuth.
 *    Forced on every agent; rendered as locked checkboxes at the top of the
 *    Active Controls panel so the operator can SEE that they're forced.
 *  - 4 reserved slots (RESERVED_CONTROLS) — Q20, Q25, Q26, Q27. Numbered for
 *    future expansion, no implementation yet. NOT included in any sacred set
 *    or in the form's enabled_controls value.
 *
 * Total = 30 user + 2 always-on = 32 active controls. Reserved slots aren't
 * counted as "active" until their control class lands.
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
    { id: 'Q23', name: 'Red Team', desc: 'Adversarial defense and prompt injection blocking' },
    { id: 'Q29', name: 'Injection Firewall', desc: 'Semantic prompt injection detection' },
    { id: 'Q33', name: 'Rate Limiter', desc: 'Tool call rate limiting per minute' },
    { id: 'Q34', name: 'Confidentiality', desc: 'Data classification enforcement' },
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
    { id: 'Q28', name: 'Hallucination Guard', desc: 'Grounding check to block fabricated claims' },
  ]},
];

export const ALL_CONTROL_IDS = CONTROL_GROUPS.flatMap(g => g.controls.map(c => c.id));

// Always-on controls — applied to every agent unconditionally, not user-toggleable.
export const ALWAYS_ON_CONTROLS: ControlDef[] = [
  { id: 'Q6',  name: 'Output Scan', desc: 'Output content scanning (PII, secrets, toxicity) — always-on' },
  { id: 'Q15', name: 'Agent Auth',  desc: 'Agent identity + API key verification — always-on' },
];

// Reserved Q-slots — numbered for future expansion, no implementation yet.
export const RESERVED_CONTROLS: ControlDef[] = [
  { id: 'Q20', name: 'Reserved (Q20)', desc: 'Reserved slot — no implementation yet' },
  { id: 'Q25', name: 'Reserved (Q25)', desc: 'Reserved slot — no implementation yet' },
  { id: 'Q26', name: 'Reserved (Q26)', desc: 'Reserved slot — no implementation yet' },
  { id: 'Q27', name: 'Reserved (Q27)', desc: 'Reserved slot — no implementation yet' },
];

// Single source of truth for every Q-slot, Q1 through Q35.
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

// Ordered list Q1..Q35 for display — falls back to a stub if a slot is unknown.
export const ALL_Q_SLOTS: ControlRef[] = Array.from({ length: 35 }, (_, i) => {
  const id = `Q${i + 1}`;
  return ALL_CONTROLS_BY_ID[id] || { id, name: `Reserved (${id})`, desc: 'Reserved slot', status: 'reserved' };
});

// Counts for summary text.
export const CONTROL_COUNTS = {
  toggleable: ALL_CONTROL_IDS.length,
  always_on: ALWAYS_ON_CONTROLS.length,
  reserved: RESERVED_CONTROLS.length,
  active_total: ALL_CONTROL_IDS.length + ALWAYS_ON_CONTROLS.length,
  slot_total: 35,
};
