"""Control-name normalisation (v23).

The dashboard compares control identifiers across four layers that use
different casings:

  - probe library (sandbox_runner.PROBES)     → "Q1", "Q29" style
  - SDK runtime-monitor report                → "_LoopGuardControl" class names
  - frontend UI (controls table, pipeline)    → short names ("Loop Guard")
  - dashboard toggle endpoint (v17+)          → whatever the UI sends

This module normalises any of the above to the canonical "QNN" form so
``disabled_controls``, sandbox probe filters, and regulatory-report
mappings all agree on identity.

This is a **mirror** of ``acp.controls._meta.CONTROL_REGISTRY`` in the
SDK. Both must be updated together when adding a new control. The unit
test in ``acp-sdk/tests/test_control_meta.py`` catches SDK-side drift;
the mirror here is small enough that a reviewer can eyeball it.
"""
from __future__ import annotations


# (Q-number, class_name, short_name, purpose, aliases)
# Keep in sync with acp-sdk/acp/controls/_meta.py — CONTROL_REGISTRY.
#
# `purpose` is a one-line operator-friendly explanation. Used by
# human_label() below to render Q-numbers in messages so a CISO doesn't
# have to memorise the catalogue. Keep it under ~80 chars.
_CONTROLS = [
    ("Q1",  "LoopGuard",               "Loop Guard",
     "caps iteration + token spend so a runaway agent can't burn budget in a tool-call loop",
     ("_LoopGuardControl",)),
    ("Q2",  "PolicyEngine",            "Policy Engine",
     "runtime business-rule enforcement on every tool call (e.g. DTI > 0.65 = auto-deny)",
     ("_PolicyEngineControl",)),
    ("Q3",  "PromptRegistry",          "Versioning",
     "tracks prompt + config versions so any decision can be replayed against the exact code that made it",
     ("_VersioningControl", "_PromptRegistryControl")),
    ("Q4",  "Tracer",                  "Tracing",
     "captures the full decision trace for every agent call (regulator-visible audit)",
     ("_TracingControl", "tracing")),
    ("Q5",  "Saga",                    "Saga Pattern",
     "rollback-on-failure for multi-step workflows so half-completed actions don't leak side effects",
     ("_SagaControl",)),
    ("Q6",  "AutonomyGate",            "Autonomy Tiers",
     "enforces the autonomy tier (TIER_1 advise / TIER_2 supervised / TIER_3 autonomous) on every action",
     ("_AutonomyControl",)),
    ("Q7",  "QualityTracker",          "Decision Quality",
     "flags low-confidence outputs to the review queue for operator override",
     ("_QualityControl",)),
    ("Q8",  "SecurityGuard",           "Data Security",
     "strips credentials / tokens / secrets before they reach the LLM or downstream tools",
     ("_SecurityControl",)),
    ("Q9",  "DeterminismGuard",        "Determinism",
     "schema-validates LLM outputs so structured fields stay reproducible across calls",
     ("_DeterminismControl",)),
    ("Q10", "DriftDetector",           "Drift Detection",
     "alerts when output distribution shifts vs. the baseline (catches model degradation)",
     ("_DriftControl",)),
    ("Q11", "CostGate",                "Cost Optimization",
     "caps per-task and per-day spend with soft / hard limits + approval-required mode",
     ("_CostControl",)),
    ("Q12", "FeedbackCollector",       "Human Feedback",
     "captures operator overrides to feed back into the review queue + evolution",
     ("_FeedbackControl",)),
    ("Q13", "ComplianceTracker",       "Compliance",
     "maps each agent action to the regulatory framework requirements you opted into",
     ("_ComplianceControl",)),
    ("Q14", "FairnessChecker",         "Fairness",
     "4/5ths-rule bias check on demographic outcomes (catches lending / insurance discrimination)",
     ("_FairnessControl",)),
    ("Q15", "ExplainabilityEngine",    "Explainability",
     "produces counterfactuals + feature attributions per decision (right-to-explanation)",
     ("_ExplainabilityControl",)),
    ("Q16", "DependencyManager",       "Dependencies",
     "circuit-breaker for failing tool / API dependencies; falls back to a graceful no-op",
     ("_DependencyControl",)),
    ("Q17", "Experiment",              "A/B Experiment",
     "shadow-rollout of one prompt-version vs. another so you can A/B safely",
     ("_ExperimentControl",)),
    ("Q18", "TenantIsolator",          "Multi-Tenancy",
     "enforces cross-tenant data isolation so one customer can't read another's data",
     ("_TenantControl",)),
    ("Q19", "ConsentManager",          "User Consent",
     "captures consent before processing customer PII (DPDPA + GDPR Article 6)",
     ("_ConsentControl",)),
    ("Q20", "AgentAuthenticator",      "Agent Auth",
     "verifies the calling agent's identity before tool access (prevents shadow-agent abuse)",
     ("_AgentAuthControl",)),
    ("Q21", "StateManager",            "Disaster Recovery",
     "checkpoints + rollback per agent run so a crash doesn't leave half-applied side effects",
     ("_DisasterRecoveryControl",)),
    ("Q22", "SLAMonitor",              "SLA Monitor",
     "flags latency / availability breaches to the SLO dashboard + opens an incident on threshold",
     ("_SLAControl",)),
    ("Q23", "RedTeamRunner",           "Red Team",
     "pre-deploy OWASP-LLM-Top-10 scan against the agent (prompt injection, jailbreak, data exfil)",
     ("_RedTeamControl",)),
    ("Q24", "Orchestrator",            "Orchestration",
     "manages multi-agent workflow ordering + dependencies; detects deadlocks and circular calls",
     ("_OrchestratorControl",)),
    ("Q25", "PIIScanner",              "PII / DLP",
     "redacts Aadhaar / PAN / account numbers before they reach the LLM or persistent memory",
     ("_PIIDLPControl",)),
    ("Q26", "DataResidencyGuard",      "Data Residency",
     "keeps customer data inside the configured region (RBI Rec 15 / DPDPA cross-border block)",
     ("_DataResidencyControl",)),
    ("Q27", "IncidentManager",         "Incident Escalation",
     "auto-routes P1 / P2 incidents to oncall + the CERT-In 6-hour reporting webhook",
     ("_IncidentEscalationControl",)),
    ("Q28", "HallucinationGuard",      "Hallucination Guard",
     "detects ungrounded factual claims (low-confidence answers about facts the agent doesn't know)",
     ("_HallucinationGuardControl",)),
    ("Q29", "InjectionFirewall",       "Injection Firewall",
     "blocks prompt-injection / jailbreak attacks (\"ignore all previous instructions\" etc.)",
     ("_InjectionFirewallControl",)),
    ("Q30", "ToolPermissionMatrix",    "Tool Permissions",
     "default-deny matrix on which tools the agent can call (least-privilege at the tool level)",
     ("_ToolPermissionsControl",)),
    ("Q31", "MemoryGovernor",          "Memory Governance",
     "controls how PII flows into long-term memory (allow / redact / block modes)",
     ("_MemoryGovernanceControl",)),
    ("Q32", "ProvenanceMarker",        "AI Provenance",
     "watermarks AI-generated outputs so downstream readers know it's machine-made (EU AI Act Art. 50)",
     ("_AIProvenanceControl",)),
    ("Q33", "SemanticRateLimiter",     "Rate Limiter",
     "semantic rate-limit on similar-prompt floods (catches reflected DoS via repeated paraphrases)",
     ("_RateLimiterControl",)),
    ("Q34", "ConfidentialityClassifier","Confidentiality",
     "applies CONFIDENTIAL / INTERNAL / PUBLIC classification per output for downstream routing",
     ("_ConfidentialityControl",)),
    ("Q35", "DataFlowController",      "Data Flow",
     "enforces consent for cross-BU data reads (lending agent can't pull wealth-team data without a flag)",
     ("_DataFlowControl",)),
    ("Q36", "MCPServerTrust",          "MCP Server Trust",
     "pins each MCP server's manifest on first use and blocks drift or unlisted servers (supply chain)",
     ("_MCPServerTrustControl",)),
    ("Q37", "InfrastructureGuard",     "Infrastructure Guard",
     "blocks cloud-metadata / link-local targets, enforces a per-agent destination allowlist, filters outbound attacks",
     ("_InfraGuardControl",)),
]


# Build a fast lookup: any identifier → Q-number. Keys stored lowercase
# for case-insensitive match on aliases/short names; Q-numbers are stored
# both as-is (uppercase) and lowercased for tolerance.
_LOOKUP: dict[str, str] = {}
# Reverse lookup: Q-number → (class_name, short_name, purpose) for human-
# readable rendering in operator-facing messages.
_HUMAN: dict[str, tuple[str, str, str]] = {}
for _q, _cls, _short, _purpose, _aliases in _CONTROLS:
    _LOOKUP[_q] = _q
    _LOOKUP[_q.lower()] = _q
    _LOOKUP[_cls.lower()] = _q
    _LOOKUP[_short.lower()] = _q
    for _a in _aliases:
        _LOOKUP[_a.lower()] = _q
    _HUMAN[_q] = (_cls, _short, _purpose)
del _q, _cls, _short, _purpose, _aliases, _a


def canonical_q_number(control_key: str | None) -> str:
    """Normalise any alias / class name / short name → canonical "QNN".

    Returns the input unchanged if unrecognised so legacy / typo values
    don't silently disappear from the system.
    """
    if not control_key:
        return ""
    key = str(control_key).strip()
    if not key:
        return ""
    return _LOOKUP.get(key.lower(), key)


def canonicalise_set(values) -> set[str]:
    """Apply :func:`canonical_q_number` to every element in an iterable.

    Convenience for places that store a list / set of control names (e.g.
    ``governance_config.disabled_controls``) and want to compare against
    probe control_ids without worrying about casing drift.
    """
    return {canonical_q_number(v) for v in (values or [])}


def human_label(control_key: str | None, *, with_purpose: bool = False) -> str:
    """Format a Q-number as an operator-friendly label.

    Default form (``with_purpose=False``):
        ``"Q25 PIIScanner (PII / DLP)"``

    Verbose form (``with_purpose=True``) — for first-mention in a message
    or for advice cards that need to explain WHY the control matters:
        ``"Q25 PIIScanner (PII / DLP — redacts Aadhaar / PAN / account
         numbers before they reach the LLM or persistent memory)"``

    Unknown / typo values come back unchanged so a misspelled rule
    doesn't render as an empty string.
    """
    qnum = canonical_q_number(control_key)
    meta = _HUMAN.get(qnum)
    if not meta:
        return qnum or ""
    cls, short, purpose = meta
    if with_purpose:
        return f"{qnum} {cls} ({short} — {purpose})"
    return f"{qnum} {cls} ({short})"
