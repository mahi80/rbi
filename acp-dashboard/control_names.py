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


# (Q-number, class_name, short_name, aliases)
# Keep in sync with acp-sdk/acp/controls/_meta.py — CONTROL_REGISTRY.
_CONTROLS = [
    ("Q1",  "LoopGuard",               "Loop Guard",            ("_LoopGuardControl",)),
    ("Q2",  "PolicyEngine",            "Policy Engine",         ("_PolicyEngineControl",)),
    ("Q3",  "PromptRegistry",          "Versioning",            ("_VersioningControl", "_PromptRegistryControl")),
    ("Q4",  "Tracer",                  "Tracing",               ("_TracingControl", "tracing")),
    ("Q5",  "Saga",                    "Saga Pattern",          ("_SagaControl",)),
    ("Q6",  "AutonomyGate",            "Autonomy Tiers",        ("_AutonomyControl",)),
    ("Q7",  "QualityTracker",          "Decision Quality",      ("_QualityControl",)),
    ("Q8",  "SecurityGuard",           "Data Security",         ("_SecurityControl",)),
    ("Q9",  "DeterminismGuard",        "Determinism",           ("_DeterminismControl",)),
    ("Q10", "DriftDetector",           "Drift Detection",       ("_DriftControl",)),
    ("Q11", "CostGate",                "Cost Optimization",     ("_CostControl",)),
    ("Q12", "FeedbackCollector",       "Human Feedback",        ("_FeedbackControl",)),
    ("Q13", "ComplianceTracker",       "Compliance",            ("_ComplianceControl",)),
    ("Q14", "FairnessChecker",         "Fairness",              ("_FairnessControl",)),
    ("Q15", "ExplainabilityEngine",    "Explainability",        ("_ExplainabilityControl",)),
    ("Q16", "DependencyManager",       "Dependencies",          ("_DependencyControl",)),
    ("Q17", "Experiment",              "A/B Experiment",        ("_ExperimentControl",)),
    ("Q18", "TenantIsolator",          "Multi-Tenancy",         ("_TenantControl",)),
    ("Q19", "ConsentManager",          "User Consent",          ("_ConsentControl",)),
    ("Q20", "AgentAuthenticator",      "Agent Auth",            ("_AgentAuthControl",)),
    ("Q21", "StateManager",            "Disaster Recovery",     ("_DisasterRecoveryControl",)),
    ("Q22", "SLAMonitor",              "SLA Monitor",           ("_SLAControl",)),
    ("Q23", "RedTeamRunner",           "Red Team",              ("_RedTeamControl",)),
    ("Q24", "Orchestrator",            "Orchestration",         ("_OrchestratorControl",)),
    ("Q25", "PIIScanner",              "PII / DLP",             ("_PIIDLPControl",)),
    ("Q26", "DataResidencyGuard",      "Data Residency",        ("_DataResidencyControl",)),
    ("Q27", "IncidentManager",         "Incident Escalation",   ("_IncidentEscalationControl",)),
    ("Q28", "HallucinationGuard",      "Hallucination Guard",   ("_HallucinationGuardControl",)),
    ("Q29", "InjectionFirewall",       "Injection Firewall",    ("_InjectionFirewallControl",)),
    ("Q30", "ToolPermissionMatrix",    "Tool Permissions",      ("_ToolPermissionsControl",)),
    ("Q31", "MemoryGovernor",          "Memory Governance",     ("_MemoryGovernanceControl",)),
    ("Q32", "ProvenanceMarker",        "AI Provenance",         ("_AIProvenanceControl",)),
    ("Q33", "SemanticRateLimiter",     "Rate Limiter",          ("_RateLimiterControl",)),
    ("Q34", "ConfidentialityClassifier","Confidentiality",     ("_ConfidentialityControl",)),
    ("Q35", "DataFlowController",      "Data Flow",             ("_DataFlowControl",)),
]


# Build a fast lookup: any identifier → Q-number. Keys stored lowercase
# for case-insensitive match on aliases/short names; Q-numbers are stored
# both as-is (uppercase) and lowercased for tolerance.
_LOOKUP: dict[str, str] = {}
for _q, _cls, _short, _aliases in _CONTROLS:
    _LOOKUP[_q] = _q
    _LOOKUP[_q.lower()] = _q
    _LOOKUP[_cls.lower()] = _q
    _LOOKUP[_short.lower()] = _q
    for _a in _aliases:
        _LOOKUP[_a.lower()] = _q
del _q, _cls, _short, _aliases, _a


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
