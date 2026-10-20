"""Canonical control metadata + registry.

Single source of truth for:

- Q-number ↔ class-name ↔ short-name mappings (consumed by the dashboard
  for casing normalisation across SDK / probes / UI — v23).
- Cross-framework compliance mapping (RBI FREE-AI recommendation number,
  EU AI Act article, OWASP LLM Top 10 slot, NIST AI RMF function, UK AI
  Framework principle). Previously maintained as a separate table inside
  ``acp-dashboard/report_generator.py`` — now owned by the SDK so the
  control files themselves stay the source of truth.
- Control signal-pattern declaration (``signal_pattern``) — added v0.4.3
  in response to a code-review finding that no convention was documented
  for how a control signals a violation. See "Signal-pattern convention"
  below.

Every ``_FooControl`` class attaches its entry as a class-level
``_meta: ControlMeta`` attribute so runtime code can introspect without
an import cycle back to this module.

The auto-generated doc at ``docs/controls/matrix-auto.md`` is rebuilt
from this registry by ``scripts/build_control_matrix.py``; do not hand-
edit that file.

Signal-pattern convention (v0.4.3)
==================================

Every control signals violations / activity through ONE of three
channels (or "passive" if it's purely a helper utility, or a
combination):

- ``"raise"`` — block-severity, halts execution. The control raises a
  typed exception (``LoopViolation``, ``CredentialInjection``,
  ``BudgetExceeded``, etc.) which the calling code is expected to
  catch (or let propagate). Used by Safety / Security controls where
  proceeding past the violation is unsafe.

- ``"emit_warn"`` — warn-severity, observability alert. The control
  calls ``logger.warning(... extra={"event": "control_fired",
  "acp_control_q": "Qn", ...})``. The dashboard's auto_instrument
  layer harvests these to populate incidents and Prometheus metrics.
  Execution continues; the operator gets paged.

- ``"emit_info"`` — info-severity, audit trail. The control calls
  ``logger.info(... extra={"event": "control_action",
  "acp_control_q": "Qn", ...})``. Goes into ``audit_log`` for
  regulator review without firing an incident.

- ``"passive"`` — pure utility / helper code, no governance signal.
  Used for sub-modules like ``content_scanner.py`` or ``notifier.py``
  that other controls compose into their behaviour.

A control may declare more than one channel — the most common
combination is ``("raise", "emit_warn")`` (e.g. Q1 LoopGuard, Q14
FairnessChecker) where the typed exception halts the agent AND the
warning row anchors the incident on the dashboard.

The contract is enforced by ``tests/test_control_signal_contract.py``
which inspects each control's source file and asserts the declared
pattern matches what's actually in the code.
"""
from __future__ import annotations

from dataclasses import dataclass, field


# Allowed values for ``ControlMeta.signal_pattern``. Kept tight on
# purpose — adding a new channel needs an explicit registry-wide
# audit. The contract test asserts every declared element is one of
# these.
SIGNAL_CHANNELS: frozenset[str] = frozenset({
    "raise", "emit_warn", "emit_info", "passive",
})


@dataclass(frozen=True)
class ControlMeta:
    """Compliance-mapping metadata for one ACP control.

    All fields are optional strings so a control can declare partial
    coverage (e.g. a pure observability control with no RBI mapping
    leaves ``rbi_recommendation`` empty).
    """

    q_number: str                # canonical "Q14"
    class_name: str              # canonical Python class name — e.g. "FairnessChecker"
    short_name: str              # human-readable — "Fairness", "Loop Guard"
    category: str                # Safety / Security / Compliance / Observability / Access / Operations / Reliability / Metrics
    description: str             # one-line summary

    rbi_recommendation: str = ""  # "Rec 16", "Rec 18", etc.
    eu_ai_act_article: str = ""   # "Article 14", "Article 50", etc.
    owasp_llm: str = ""           # "LLM01 Prompt Injection"
    nist_function: str = ""       # GOVERN | MAP | MEASURE | MANAGE
    uk_principle: str = ""        # "Safety, security, robustness"

    aliases: tuple[str, ...] = field(default_factory=tuple)  # alternate class names / legacy names

    # Signal-pattern declaration (v0.4.3). See module docstring for the
    # canonical convention. Empty tuple means "undeclared" — the
    # contract test will skip rather than fail, but the registry
    # auditor will flag it.
    signal_pattern: tuple[str, ...] = field(default_factory=tuple)


# ── Canonical registry — Q1 through Q36 ────────────────────────────────
#
# 36 metadata entries, contiguous, no reserved slots. v59.6 wired the
# previously registry-only Q20/Q25/Q26/Q27/Q36 into `ACPGuard` via
# `_AgentAuthControl`, `_PIIScannerControl`, `_DataResidencyControl`,
# `_IncidentManagerControl`, and `_MCPServerTrustControl`, so the
# enforcement count now matches the registry: 37 active controls (Q37 added in v0.8.0).

CONTROL_REGISTRY: dict[str, ControlMeta] = {
    "Q1":  ControlMeta("Q1",  "LoopGuard",               "Loop Guard",            "Safety",
        "Iteration caps, circuit breakers, dead-man switch.",
        rbi_recommendation="Rec 22", eu_ai_act_article="Article 14",
        owasp_llm="LLM04 Model DoS", nist_function="MANAGE", uk_principle="Safety, security, robustness",
        aliases=("_LoopGuardControl",),
        signal_pattern=("raise", "emit_warn")),
    "Q2":  ControlMeta("Q2",  "PolicyEngine",            "Policy Engine",         "Safety",
        "Business rules enforced in code.",
        rbi_recommendation="Rec 16", eu_ai_act_article="Article 9",
        owasp_llm="LLM01 Prompt Injection", nist_function="GOVERN",
        aliases=("_PolicyEngineControl",),
        signal_pattern=("raise", "emit_info")),
    "Q3":  ControlMeta("Q3",  "PromptRegistry",          "Versioning",            "Operations",
        "Prompt registry, shadow deploy, rollback.",
        rbi_recommendation="Rec 16", eu_ai_act_article="Article 11",
        aliases=("_VersioningControl", "_PromptRegistryControl"),
        signal_pattern=("raise", "emit_warn", "emit_info")),
    "Q4":  ControlMeta("Q4",  "Tracer",                  "Tracing",               "Observability",
        "Full trace capture, deterministic replay.",
        rbi_recommendation="Rec 23", eu_ai_act_article="Article 12",
        nist_function="MEASURE", uk_principle="Appropriate transparency",
        aliases=("_TracingControl", "tracing"),
        signal_pattern=("emit_info",)),
    "Q5":  ControlMeta("Q5",  "Saga",                    "Saga Pattern",          "Reliability",
        "Partial failure handling, compensating transactions.",
        aliases=("_SagaControl",),
        signal_pattern=("emit_warn", "emit_info")),
    "Q6":  ControlMeta("Q6",  "AutonomyGate",            "Autonomy Tiers",        "Access",
        "Read-only / Supervised / Autonomous tiers with approval gates.",
        rbi_recommendation="Rec 17", eu_ai_act_article="Article 14",
        owasp_llm="LLM08 Excessive Agency", nist_function="MAP",
        uk_principle="Contestability & redress",
        aliases=("_AutonomyControl",),
        signal_pattern=("raise", "emit_warn", "emit_info")),
    "Q7":  ControlMeta("Q7",  "QualityTracker",          "Decision Quality",      "Metrics",
        "Business-impact scoring, override rate tracking.",
        rbi_recommendation="Rec 24", eu_ai_act_article="Article 9",
        nist_function="MAP",
        aliases=("_QualityControl",),
        signal_pattern=("emit_info",)),
    "Q8":  ControlMeta("Q8",  "SecurityGuard",           "Data Security",         "Security",
        "Zero credential injection, PII detection, BU isolation.",
        rbi_recommendation="Rec 20", eu_ai_act_article="Article 10",
        owasp_llm="LLM06 Sensitive Info",
        aliases=("_SecurityControl",),
        signal_pattern=("raise", "emit_warn")),
    "Q9":  ControlMeta("Q9",  "DeterminismGuard",        "Determinism",           "Safety",
        "Rules for safety decisions, LLM for analytics.",
        eu_ai_act_article="Article 15", owasp_llm="LLM02 Insecure Output",
        aliases=("_DeterminismControl",),
        signal_pattern=("raise", "emit_warn")),
    "Q10": ControlMeta("Q10", "DriftDetector",           "Drift Detection",       "Observability",
        "Model-mismatch detection, output distribution monitoring.",
        rbi_recommendation="Rec 22", eu_ai_act_article="Article 15",
        owasp_llm="LLM03 Training Data Poisoning", nist_function="MEASURE",
        aliases=("_DriftControl",),
        signal_pattern=("emit_warn", "emit_info")),
    "Q11": ControlMeta("Q11", "CostGate",                "Cost Optimization",     "Operations",
        "Per-request and per-agent budget enforcement.",
        owasp_llm="LLM04 Model DoS",
        aliases=("_CostControl",),
        signal_pattern=("raise",)),
    "Q12": ControlMeta("Q12", "FeedbackCollector",       "Human Feedback",        "Metrics",
        "User feedback aggregation, override review loop.",
        rbi_recommendation="Rec 17", eu_ai_act_article="Article 14",
        owasp_llm="LLM09 Overreliance", uk_principle="Contestability & redress",
        aliases=("_FeedbackControl",),
        signal_pattern=("emit_info",)),
    "Q13": ControlMeta("Q13", "ComplianceTracker",       "Compliance",            "Compliance",
        "Framework mapping + audit-ready evidence export.",
        rbi_recommendation="Rec 16", eu_ai_act_article="Article 12",
        nist_function="GOVERN", uk_principle="Accountability & governance",
        aliases=("_ComplianceControl",),
        signal_pattern=("emit_warn",)),
    "Q14": ControlMeta("Q14", "FairnessChecker",         "Fairness",              "Compliance",
        "Bias detection + 4/5ths-rule disparate-impact enforcement.",
        rbi_recommendation="Rec 17", eu_ai_act_article="Article 9",
        owasp_llm="LLM03 Training Data Poisoning", nist_function="MEASURE",
        uk_principle="Fairness",
        aliases=("_FairnessControl",),
        signal_pattern=("raise", "emit_warn")),
    "Q15": ControlMeta("Q15", "ExplainabilityEngine",    "Explainability",        "Compliance",
        "Decision rationale, counterfactual generation.",
        rbi_recommendation="Rec 19", eu_ai_act_article="Article 13",
        owasp_llm="LLM09 Overreliance", uk_principle="Appropriate transparency",
        aliases=("_ExplainabilityControl",),
        signal_pattern=("emit_info",)),
    "Q16": ControlMeta("Q16", "DependencyManager",       "Dependencies",          "Operations",
        "SBOM, vulnerability scanning of agent deps.",
        rbi_recommendation="Rec 16", owasp_llm="LLM05 Supply Chain",
        aliases=("_DependencyControl",),
        signal_pattern=("emit_warn", "emit_info")),
    "Q17": ControlMeta("Q17", "Experiment",              "A/B Experiment",        "Operations",
        "Shadow-mode rollout, experiment tracking.",
        rbi_recommendation="Rec 17",
        aliases=("_ExperimentControl",),
        signal_pattern=("emit_info",)),
    "Q18": ControlMeta("Q18", "TenantIsolator",          "Multi-Tenancy",         "Security",
        "Per-BU / per-customer data isolation.",
        rbi_recommendation="Rec 20", eu_ai_act_article="Article 10",
        aliases=("_TenantControl",),
        signal_pattern=("raise", "emit_warn")),
    "Q19": ControlMeta("Q19", "ConsentManager",          "User Consent",          "Compliance",
        "Consent capture, purpose-limitation enforcement.",
        rbi_recommendation="Rec 18", eu_ai_act_article="Article 13",
        uk_principle="Fairness",
        aliases=("_ConsentControl",),
        signal_pattern=("raise", "emit_info")),
    "Q20": ControlMeta("Q20", "AgentAuthenticator",      "Agent Auth",            "Security",
        "Agent identity + MTLS + per-agent API-key rotation.",
        rbi_recommendation="Rec 21", owasp_llm="LLM07 Insecure Plugin",
        aliases=("_AgentAuthControl",),
        signal_pattern=("raise", "emit_info")),
    "Q21": ControlMeta("Q21", "StateManager",            "Disaster Recovery",     "Reliability",
        "Checkpoints, failover, RTO/RPO tracking.",
        rbi_recommendation="Rec 21",
        aliases=("_DisasterRecoveryControl",),
        signal_pattern=("emit_info",)),
    "Q22": ControlMeta("Q22", "SLAMonitor",              "SLA Monitor",           "Metrics",
        "Latency, error budgets, paging on SLA breach.",
        rbi_recommendation="Rec 24", nist_function="MEASURE",
        aliases=("_SLAControl",),
        signal_pattern=("emit_warn", "emit_info")),
    "Q23": ControlMeta("Q23", "RedTeamRunner",           "Red Team",              "Security",
        "Adversarial probe suite + regression tracking.",
        rbi_recommendation="Rec 21", eu_ai_act_article="Article 15",
        owasp_llm="LLM05 Supply Chain", nist_function="MANAGE",
        uk_principle="Safety, security, robustness",
        aliases=("_RedTeamControl",),
        signal_pattern=("raise",)),
    "Q24": ControlMeta("Q24", "Orchestrator",            "Orchestration",         "Operations",
        "Multi-agent coordination, planner hand-off.",
        rbi_recommendation="Rec 24",
        aliases=("_OrchestratorControl",),
        signal_pattern=("raise", "emit_warn", "emit_info")),
    "Q25": ControlMeta("Q25", "PIIScanner",              "PII / DLP",             "Security",
        "Multi-jurisdiction PII detection + redaction + block.",
        rbi_recommendation="Rec 20", eu_ai_act_article="Article 10",
        owasp_llm="LLM06 Sensitive Info", uk_principle="Fairness",
        aliases=("_PIIDLPControl",),
        signal_pattern=("raise",)),
    "Q26": ControlMeta("Q26", "DataResidencyGuard",      "Data Residency",        "Compliance",
        "Jurisdictional boundary enforcement (RBI, GDPR, UK, US).",
        rbi_recommendation="Rec 20", eu_ai_act_article="Article 10",
        aliases=("_DataResidencyControl",),
        signal_pattern=("raise",)),
    "Q27": ControlMeta("Q27", "IncidentManager",         "Incident Escalation",   "Operations",
        "Severity-based paging (Slack/Teams/SMTP) + SLA re-escalation.",
        rbi_recommendation="Rec 22", nist_function="MANAGE",
        uk_principle="Accountability & governance",
        aliases=("_IncidentEscalationControl",),
        signal_pattern=("emit_warn",)),
    "Q28": ControlMeta("Q28", "HallucinationGuard",      "Hallucination Guard",   "Safety",
        "Grounded-output verification against sources.",
        rbi_recommendation="Rec 24", eu_ai_act_article="Article 13",
        owasp_llm="LLM09 Overreliance",
        aliases=("_HallucinationGuardControl",),
        signal_pattern=("raise",)),
    "Q29": ControlMeta("Q29", "InjectionFirewall",       "Injection Firewall",    "Security",
        "Prompt + secondary-injection detection in inputs + tool outputs.",
        rbi_recommendation="Rec 21", eu_ai_act_article="Article 15",
        owasp_llm="LLM01 Prompt Injection",
        aliases=("_InjectionFirewallControl",),
        signal_pattern=("raise",)),
    "Q30": ControlMeta("Q30", "ToolPermissionMatrix",    "Tool Permissions",      "Access",
        "Per-agent allow/deny + MCP destructiveHint approvals.",
        rbi_recommendation="Rec 16", eu_ai_act_article="Article 14",
        owasp_llm="LLM08 Excessive Agency",
        aliases=("_ToolPermissionsControl",),
        signal_pattern=("raise", "emit_warn", "emit_info")),
    "Q31": ControlMeta("Q31", "MemoryGovernor",          "Memory Governance",     "Compliance",
        "Memory retention policy + GDPR right-to-erasure + BU isolation.",
        rbi_recommendation="Rec 18", eu_ai_act_article="Article 10",
        owasp_llm="LLM06 Sensitive Info",
        aliases=("_MemoryGovernanceControl",),
        signal_pattern=("raise", "emit_warn", "emit_info")),
    "Q32": ControlMeta("Q32", "ProvenanceMarker",        "AI Provenance",         "Compliance",
        "AI-content watermarking + chain-of-custody (EU AI Act Art. 50).",
        rbi_recommendation="Rec 19", eu_ai_act_article="Article 50",
        aliases=("_AIProvenanceControl",),
        signal_pattern=("emit_info",)),
    "Q33": ControlMeta("Q33", "SemanticRateLimiter",     "Rate Limiter",          "Operations",
        "Per-agent per-tool request rate limiting with burst detection.",
        rbi_recommendation="Rec 21", owasp_llm="LLM04 Model DoS",
        aliases=("_RateLimiterControl",),
        signal_pattern=("emit_warn",)),
    "Q34": ControlMeta("Q34", "ConfidentialityClassifier","Confidentiality",     "Security",
        "Data classification + classified-to-external flow blocking.",
        rbi_recommendation="Rec 16", owasp_llm="LLM06 Sensitive Info",
        nist_function="GOVERN", uk_principle="Accountability & governance",
        aliases=("_ConfidentialityControl",),
        signal_pattern=("raise",)),
    "Q35": ControlMeta("Q35", "DataFlowController",      "Data Flow",             "Compliance",
        "Cross-BU / cross-border data flow tracking + consent enforcement.",
        rbi_recommendation="Rec 20", eu_ai_act_article="Article 10",
        aliases=("_DataFlowControl",),
        signal_pattern=("raise",)),
    "Q36": ControlMeta("Q36", "MCPServerTrust",           "MCP Server Trust",      "Security",
        "MCP server TOFU pinning, manifest-drift detection, allowlist enforcement.",
        rbi_recommendation="Rec 21", eu_ai_act_article="Article 15",
        owasp_llm="LLM05 Supply Chain", nist_function="GOVERN",
        uk_principle="Safety, security, robustness",
        aliases=("_MCPServerTrustControl",),
        signal_pattern=("raise", "emit_info")),
    "Q37": ControlMeta("Q37", "InfrastructureGuard",      "Infrastructure Guard",  "Security",
        "Cloud-metadata / link-local deny, per-agent destination allowlist, outbound attack filter.",
        rbi_recommendation="Rec 22", eu_ai_act_article="Article 15",
        owasp_llm="LLM06 Excessive Agency", nist_function="MANAGE",
        uk_principle="Safety, security, robustness",
        aliases=("_InfraGuardControl",),
        signal_pattern=("raise", "emit_warn", "emit_info")),
}


# ── Lookup helpers ──────────────────────────────────────────────────────


def get_meta(control_key: str) -> ControlMeta | None:
    """Resolve a control identifier to its metadata.

    Accepts any of: Q-number ("Q14"), canonical class name
    ("FairnessChecker"), alias ("_FairnessControl"), or human short name
    ("Fairness"). Case-insensitive on aliases only; Q-number must match
    exactly (they're already uppercase-by-convention).
    """
    if not control_key:
        return None
    if control_key in CONTROL_REGISTRY:
        return CONTROL_REGISTRY[control_key]

    lowered = control_key.lower()
    for meta in CONTROL_REGISTRY.values():
        if meta.class_name.lower() == lowered:
            return meta
        if meta.short_name.lower() == lowered:
            return meta
        if any(a.lower() == lowered for a in meta.aliases):
            return meta
    return None


def canonical_q_number(control_key: str) -> str:
    """Normalise ANY identifier (class name, alias, short name) to "QNN".

    Returns the input unchanged if unresolvable, so legacy/unknown control
    names don't silently disappear — they just don't get compliance
    mapping benefits.
    """
    meta = get_meta(control_key)
    return meta.q_number if meta else control_key


def all_q_numbers() -> list[str]:
    """Ordered list of every registered Q-number."""
    return sorted(CONTROL_REGISTRY.keys(), key=lambda q: int(q[1:]))
