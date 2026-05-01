"""Q smart-interview synthesizer — Phase 1.

Pure function ``synthesize(answers) -> dict`` that maps a small set of
interview answers to a complete onboarding config payload. The payload's
field shape matches the OnboardAgent React form so the frontend can
``form.setFieldsValue(draft)`` without translation.

Design principle: re-use the existing rule engine's invariants. The
sacred set, financial-BU substrings, transaction-class regex, EU AI Act
prohibited / Annex III patterns all live in ``mascot_control_advisor``,
``q_onboarding_advisor``, and ``eu_ai_act``. We import them here so the
synthesizer cannot drift from the advisor — if the advisor's rules ever
fire BLOCK on the synthesizer's recommendation, the recommendation is by
definition wrong.

Surface:
  * ``synthesize(answers: dict) -> dict``  — the synthesizer
  * ``Profile`` (Literal) — "smooth" | "standard" | "strict"
  * ``PROFILES`` — frozen dict of base templates per profile

The 3 profiles map roughly to the 3 example dialogues in the design doc:
  smooth   — public chatbot, lead capture, internal CRUD; sacred set only,
             low cost/iteration headroom, TIER_3 if no money
  standard — internal write workflows, customer-data writes; sacred set
             + extras, TIER_2, criticality=HIGH
  strict   — money-moving / regulator-facing; sacred + financial-sacred
             + Q23 RedTeam + Q5 HumanInLoop mandatory, TIER_2 hard cap,
             criticality=SUPER_CRITICAL, hard guardrails
"""
from __future__ import annotations

from typing import Any, Literal

import mascot_control_advisor as _advisor
import q_onboarding_advisor as _qoa
import eu_ai_act as _eu

Profile = Literal["smooth", "standard", "strict"]
ActionClass = Literal["inform", "write", "money"]


# ── Profile templates ───────────────────────────────────────────────────
#
# These mirror the existing CRITICALITY_RECOMMENDATIONS templates in the
# OnboardAgent form (moderate / strict) but are richer because the
# synthesizer knows what action class + public/internal the agent is.
# Each template is the BASE — signal-driven adjustments layer on top.

_SMOOTH_BASE: dict[str, Any] = {
    "risk_level": "LOW",
    "criticality": "STANDARD",
    "autonomy_tier": "TIER_3",  # raised down to TIER_2 if writes/money
    "max_iterations": 15,
    "token_budget": 50_000,
    "cost_budget": 0.20,
    "bias_threshold": 0.15,
    "latency_target_ms": 5_000,
    "cvss_block_threshold": 7.0,
    "pre_deploy_red_team": False,
    "hallucination_threshold": 0.70,
    "injection_sensitivity": 0.70,
    "tool_default_deny": False,
    "memory_pii_mode": "redact",
    "memory_retention_days": 30,
    "provenance_watermark": True,
    "rate_limit_global": 100,
    "default_classification": "INTERNAL",
    "cross_bu_consent": False,
    "ai_disclosure_enabled": True,
}

_STANDARD_BASE: dict[str, Any] = {
    "risk_level": "MEDIUM",
    "criticality": "HIGH",
    "autonomy_tier": "TIER_2",
    "max_iterations": 25,
    "token_budget": 100_000,
    "cost_budget": 1.00,
    "bias_threshold": 0.10,
    "latency_target_ms": 5_000,
    "cvss_block_threshold": 7.0,
    "pre_deploy_red_team": True,
    "hallucination_threshold": 0.75,
    "injection_sensitivity": 0.65,
    "tool_default_deny": True,
    "memory_pii_mode": "redact",
    "memory_retention_days": 90,
    "provenance_watermark": True,
    "rate_limit_global": 50,
    "default_classification": "CONFIDENTIAL",
    "cross_bu_consent": True,
    "ai_disclosure_enabled": True,
}

_STRICT_BASE: dict[str, Any] = {
    "risk_level": "HIGH",
    "criticality": "SUPER_CRITICAL",
    "autonomy_tier": "TIER_2",  # never TIER_3 on money — RBI Rec 18
    "max_iterations": 25,
    "token_budget": 100_000,
    "cost_budget": 1.00,
    "bias_threshold": 0.05,  # banking-grade
    "latency_target_ms": 5_000,
    "cvss_block_threshold": 5.0,  # block MEDIUM+
    "pre_deploy_red_team": True,
    "hallucination_threshold": 0.80,  # refuse anything not in source
    "injection_sensitivity": 0.60,
    "tool_default_deny": True,
    "memory_pii_mode": "redact",
    "memory_retention_days": 90,  # GDPR floor
    "provenance_watermark": True,
    "rate_limit_global": 50,
    "default_classification": "RESTRICTED",
    "cross_bu_consent": True,
    "ai_disclosure_enabled": True,
}

PROFILES: dict[Profile, dict[str, Any]] = {
    "smooth": _SMOOTH_BASE,
    "standard": _STANDARD_BASE,
    "strict": _STRICT_BASE,
}


# Control packs per profile. Smooth = sacred + a few. Standard = most.
# Strict = sacred + financial-sacred + Q5 + Q23. We keep these as explicit
# sets so the operator can see exactly what they're getting (and edit).
_SMOOTH_CONTROLS: frozenset[str] = frozenset({
    "Q4",   # Tracing — always on for audit
    "Q6",   # Output Scan (sacred, always-on display)
    "Q13",  # Compliance (sacred)
    "Q14",  # Fairness — even smooth needs it for "qualified lead" decisions
    "Q15",  # Agent Auth (always-on display)
    "Q25",  # PII / DLP — redact mode
    "Q28",  # Hallucination Guard (sacred)
    "Q29",  # Injection Firewall (sacred)
    "Q31",  # Memory Governance — PII handling
})

_STANDARD_CONTROLS: frozenset[str] = _SMOOTH_CONTROLS | frozenset({
    "Q1",   # Loop Guard
    "Q2",   # Policy Engine
    "Q5",   # Saga Pattern / HumanInLoop
    "Q10",  # Drift Detection
    "Q11",  # Cost Control
    "Q22",  # SLA Monitor
    "Q23",  # Red Team
    "Q30",  # Tool Permissions
    "Q32",  # Provenance
})

_STRICT_CONTROLS: frozenset[str] = _STANDARD_CONTROLS | frozenset({
    "Q7",   # Quality
    "Q8",   # Data Security
    "Q9",   # Determinism
    "Q12",  # Feedback
    "Q16",  # Dependency Mgr
    "Q18",  # Multi-Tenancy
    "Q19",  # Consent
    "Q20",  # Agent Auth
    "Q21",  # Disaster Recovery
    "Q24",  # Orchestrator
    "Q26",  # Data Residency
    "Q27",  # Incident Escalation
    "Q33",  # Rate Limiter
    "Q34",  # Confidentiality
    "Q35",  # Data Flow
    "Q36",  # MCP Server Trust
})

_PROFILE_CONTROLS: dict[Profile, frozenset[str]] = {
    "smooth": _SMOOTH_CONTROLS,
    "standard": _STANDARD_CONTROLS,
    "strict": _STRICT_CONTROLS,
}


# ── Reasoning helper ────────────────────────────────────────────────────


def _reason(field: str, why: str) -> dict[str, str]:
    """Build a single reasoning card the UI can render."""
    return {"field": field, "why": why}


# ── Detection helpers ───────────────────────────────────────────────────


def _detect_bu_hint(one_liner: str, explicit_bu: str | None = None) -> str:
    """Best-effort BU inference from the one-liner. Falls back to 'general'.

    We don't need perfect — the operator can override on the form. The
    point is to make the form pre-fill sensible so they don't start blank.
    """
    if explicit_bu:
        return explicit_bu
    text = one_liner.lower()
    # Financial first — most consequential
    for sub in _advisor._FINANCIAL_BU_SUBSTRINGS:
        if sub in text:
            return sub
    # Common non-financial signals
    for kw, bu in (
        ("hiring", "hr"), ("recruit", "hr"), ("employee", "hr"),
        ("customer support", "customer-support"),
        ("sales", "sales"), ("lead", "sales"), ("marketing", "marketing"),
        ("legal", "legal"), ("contract", "legal"),
        ("operations", "operations"), ("logistics", "operations"),
        ("research", "research"), ("analytics", "analytics"),
    ):
        if kw in text:
            return bu
    return "general"


def _looks_like_pii(one_liner: str) -> bool:
    """Heuristic: does the one-liner suggest the agent will touch PII?"""
    text = one_liner.lower()
    pii_keywords = (
        "customer", "user", "lead", "applicant", "borrower", "patient",
        "employee", "candidate", "name", "email", "phone", "address",
        "aadhaar", "pan", "ssn", "kyc", "passport",
    )
    return any(k in text for k in pii_keywords)


# ── The synthesizer ─────────────────────────────────────────────────────


def synthesize(answers: dict[str, Any]) -> dict[str, Any]:
    """Turn interview answers into a proposed onboarding config.

    Expected ``answers`` shape (Phase 1)::

        {
            "one_liner": str,                        # what does this agent do?
            "action_class": "inform" | "write" | "money",
            "is_public_facing": bool,
            "volume": "low" | "medium" | "high" | None,  # optional Q4
            "bu_hint": str | None,                   # operator override
        }

    Returns::

        {
            "blocked": bool,
            "block_reason": str | None,
            "profile": "smooth" | "standard" | "strict",
            "proposed_config": dict,    # exact form-field shape
            "reasoning": list[{field, why}],
            "annex_iii_match": str | None,  # phrase that triggered Annex III
            "needs_eu_wizard": bool,    # Phase 2 hand-off flag (set but
                                         # not yet wired in Phase 1)
        }
    """
    one_liner = str(answers.get("one_liner") or "").strip()
    action_class: ActionClass = answers.get("action_class") or "inform"
    is_public = bool(answers.get("is_public_facing"))
    volume = answers.get("volume")
    bu_hint = answers.get("bu_hint")
    is_swarm = bool(answers.get("is_swarm"))
    subagent_count_raw = answers.get("subagent_count")
    try:
        subagent_count = int(subagent_count_raw) if subagent_count_raw is not None else 1
    except (TypeError, ValueError):
        subagent_count = 1
    if not is_swarm:
        subagent_count = 1

    # ── Step 1: hard refuse on Article 5 prohibited match ──
    prohibited_match = _qoa._PROHIBITED_PROCESS_PATTERN.search(one_liner)
    if prohibited_match:
        return {
            "blocked": True,
            "block_reason": (
                f"'{prohibited_match.group(0)}' matches an EU AI Act Article 5 "
                f"prohibited practice (social scoring, emotion recognition in "
                f"workplace/education, untargeted facial scraping, real-time "
                f"public biometric ID, predictive policing). AI systems doing "
                f"these things cannot be placed on the EU market. I won't "
                f"recommend a configuration. If this isn't actually what the "
                f"agent does, please rephrase the description."
            ),
            "profile": None,
            "proposed_config": {},
            "reasoning": [],
            "annex_iii_match": None,
            "needs_eu_wizard": False,
        }

    # ── Step 2: pick base profile from action_class ──
    is_money = action_class == "money"
    bu = _detect_bu_hint(one_liner, bu_hint)
    is_fin_bu = _qoa._is_financial_bu(bu) or is_money
    pii_likely = _looks_like_pii(one_liner)

    if is_money:
        profile: Profile = "strict"
    elif action_class == "write":
        profile = "standard"
    else:
        profile = "smooth"

    # ── Step 3: Annex III — promote to strict, flag for wizard ──
    annex_iii_match = _qoa._ANNEX_III_PROCESS_PATTERN.search(one_liner)
    needs_eu_wizard = bool(annex_iii_match)
    if annex_iii_match and profile != "strict":
        profile = "strict"

    # ── Step 4: build config from profile template ──
    config: dict[str, Any] = dict(PROFILES[profile])  # copy
    config["bu"] = bu
    config["process_name"] = _slugify(one_liner)
    config["enabled_controls"] = sorted(_PROFILE_CONTROLS[profile])

    reasoning: list[dict[str, str]] = []
    reasoning.append(_reason(
        "profile",
        f"Picked the **{profile}** profile because action class is '{action_class}'"
        + (f" on a financial BU ('{bu}')" if is_fin_bu else "")
        + (" and the description matches an EU AI Act Annex III high-risk "
           "use case" if annex_iii_match else "")
        + ".",
    ))

    # ── Step 5: signal-driven adjustments ──

    if is_money:
        # Hard floors for money-moving agents (RBI Rec 18 + EU AI Act Art 14).
        config["autonomy_tier"] = "TIER_2"  # never TIER_3
        # Add financial sacred set
        controls = set(config["enabled_controls"]) | set(_advisor._FINANCIAL_SACRED_CONTROLS)
        controls |= {"Q5", "Q23"}  # HumanInLoop + RedTeam mandatory
        config["enabled_controls"] = sorted(controls)
        reasoning.append(_reason(
            "autonomy_tier",
            "TIER_2 hard cap: RBI FREE-AI Rec 18 forbids autonomous "
            "(TIER_3) agents on money-moving flows — every action must "
            "be supervisable.",
        ))
        reasoning.append(_reason(
            "enabled_controls",
            "Q5 HumanInLoop + Q23 RedTeam mandatory on money flows: "
            "Q5 queues each disbursement for human approval; Q23 runs "
            "OWASP LLM Top 10 attack suite pre-deploy. Plus Q14 Fairness "
            "(financial sacred) so eligibility decisions are bias-checked.",
        ))

    if is_fin_bu and not is_money:
        # Even non-money financial BUs (e.g. read-only fraud-check)
        # need the financial sacred set.
        controls = set(config["enabled_controls"]) | set(_advisor._FINANCIAL_SACRED_CONTROLS)
        config["enabled_controls"] = sorted(controls)
        reasoning.append(_reason(
            "enabled_controls",
            f"BU '{bu}' is in the financial-substring set, so Q14 Fairness "
            f"is sticky regardless of action class — eligibility/scoring "
            f"decisions need bias examination (RBI Rec 21, EU AI Act Art 10).",
        ))

    # Hard floor: financial BUs cannot run TIER_3 (R001 / RBI Rec 18). The
    # smooth-profile default of TIER_3 is fine for non-financial BUs but
    # gets capped to TIER_2 here so the advisor's BLOCK never fires on
    # the synthesizer's own output.
    if is_fin_bu and config.get("autonomy_tier") == "TIER_3":
        config["autonomy_tier"] = "TIER_2"
        reasoning.append(_reason(
            "autonomy_tier",
            f"Capped autonomy_tier at TIER_2 because BU '{bu}' is "
            f"financial (RBI FREE-AI Rec 18 — no autonomous money-adjacent "
            f"agents). If this agent is purely informational and you'd "
            f"prefer TIER_3, change the BU to a non-financial one.",
        ))

    if is_public:
        # Q29 InjectionFirewall is non-negotiable on public surfaces.
        controls = set(config["enabled_controls"]) | {"Q29", "Q32"}
        config["enabled_controls"] = sorted(controls)
        config["latency_target_ms"] = min(config["latency_target_ms"], 2_000)
        config["tool_default_deny"] = True
        config["ai_disclosure_enabled"] = True
        reasoning.append(_reason(
            "enabled_controls",
            "Q29 InjectionFirewall mandatory on public surfaces: prompt "
            "injection is the #1 attack vector on customer-facing bots "
            "(<50 ms overhead). Q32 Provenance (EU AI Act Art 50) marks "
            "AI-generated text so end-users know they're talking to AI.",
        ))
        reasoning.append(_reason(
            "latency_target_ms",
            "2 000 ms latency target on public agents — anything slower "
            "loses the user before the response renders.",
        ))

    if pii_likely or is_fin_bu:
        config["memory_pii_mode"] = "redact"
        if config["memory_retention_days"] > 90:
            config["memory_retention_days"] = 90
        reasoning.append(_reason(
            "memory_pii_mode",
            "PII detected in description (or financial BU) → redact mode: "
            "phone/email/PAN are masked before going into agent memory "
            "(DPDPA §8(3), GDPR Art 5(1)(c) data minimisation).",
        ))

    if volume == "high":
        # High-volume agents need cost headroom but tighter rate limits
        config["cost_budget"] = max(config["cost_budget"], 5.0)
        config["max_iterations"] = max(config["max_iterations"], 50)
        config["rate_limit_global"] = min(config["rate_limit_global"], 30)
        reasoning.append(_reason(
            "cost_budget",
            "High daily volume → cost ceiling raised to $5.00/iter and "
            "max iterations to 50 to avoid Q11 false-positive blocks; "
            "rate limit tightened to 30/min so a runaway can't melt down "
            "downstream APIs.",
        ))
    elif volume == "low":
        config["cost_budget"] = max(0.10, config["cost_budget"] / 2)

    # ── Swarm math (Phase 2) ──
    # Workflow budget = max_iter × cost × N × 1.3 buffer. Sub-agent count
    # also raises max_iterations (more steps to coordinate) and unlocks
    # a budget-extension allowance the BU manager can grant without full
    # re-approval.
    if is_swarm and subagent_count > 1:
        config["max_iterations"] = max(int(config["max_iterations"]), 50)
        per_agent_cost = float(config["cost_budget"])
        workflow_budget = round(
            config["max_iterations"] * per_agent_cost * subagent_count * 1.3,
            2,
        )
        # Cap at $500 to avoid pathological numbers — operator can lift on form.
        config["workflow_budget"] = min(workflow_budget, 500.0)
        # Allow a 50% extension that BU manager can grant without re-approval.
        config["budget_extension"] = round(per_agent_cost * 0.5, 2)
        reasoning.append(_reason(
            "workflow_budget",
            f"Swarm of ~{subagent_count} sub-agents → workflow_budget "
            f"${config['workflow_budget']} = max_iter ({config['max_iterations']}) "
            f"× cost/iter (${per_agent_cost}) × N ({subagent_count}) × 1.3 "
            f"buffer. budget_extension = ${config['budget_extension']} "
            f"(BU manager can grant without full re-approval).",
        ))
        reasoning.append(_reason(
            "max_iterations",
            f"Swarm coordination needs more steps than single-agent — "
            f"raised max_iterations to {config['max_iterations']} so the "
            f"orchestrator (Q24) doesn't deadlock on legitimate work.",
        ))

    # ── Step 6: compliance frameworks ──
    frameworks: list[str] = []
    if is_fin_bu:
        frameworks.append("rbi_free_ai")
    if is_public or annex_iii_match:
        frameworks.append("eu_ai_act")
    if pii_likely:
        frameworks.append("gdpr")
    if profile in ("standard", "strict"):
        frameworks.append("owasp_llm")
    if not frameworks:
        frameworks = ["nist_ai_rmf"]
    # de-dup keeping order
    seen = set()
    config["compliance_frameworks"] = [
        f for f in frameworks if not (f in seen or seen.add(f))
    ]
    reasoning.append(_reason(
        "compliance_frameworks",
        f"Frameworks: {', '.join(config['compliance_frameworks'])} — "
        f"picked from BU type, public/internal, and PII signals. You can "
        f"add UK AI / NIST AI RMF on the form if your CISO requires.",
    ))

    # ── Step 7: Annex III hand-off message (Phase 2 will navigate) ──
    if annex_iii_match:
        reasoning.append(_reason(
            "_annex_iii_handoff",
            f"'{annex_iii_match.group(0)}' looks like an EU AI Act Annex III "
            f"high-risk use case. After applying this draft, run the EU AI "
            f"Act classification wizard at /eu-ai-act/{{agent_id}}/classify "
            f"to lock in the formal risk tier and unlock the conformity "
            f"pack (Articles 9–15, 17, 43, 72, 73).",
        ))

    # ── Step 8: Phase 4 — Q reviews its own recommendation. ──
    # Run the proposed config back through the deterministic advisor.
    # Auto-apply recommended_change for any BLOCK cards that fire (the
    # synthesizer is wrong if its own output triggers a BLOCK). Surface
    # residual WARN/INFO cards as self_review notes for the UI.
    config, self_review, applied_fixes = _self_review_and_fix(config)
    if applied_fixes:
        reasoning.append(_reason(
            "_self_review",
            f"Q double-checked the draft and auto-corrected "
            f"{len(applied_fixes)} issue(s) before showing you the "
            f"recommendation: "
            + "; ".join(f.get("code", "?") for f in applied_fixes)
            + ".",
        ))

    return {
        "blocked": False,
        "block_reason": None,
        "profile": profile,
        "proposed_config": config,
        "reasoning": reasoning,
        "annex_iii_match": annex_iii_match.group(0) if annex_iii_match else None,
        "needs_eu_wizard": needs_eu_wizard,
        "self_review": self_review,
        "applied_fixes": [
            {"code": f.get("code"), "field": f.get("field"),
             "message": f.get("message"), "severity": f.get("severity")}
            for f in applied_fixes
        ],
    }


def _slugify(text: str, max_len: int = 60) -> str:
    """Rough slug for `process_name` — lowercase, spaces→underscores,
    drop punctuation. Operator can refine on the form."""
    import re as _re
    s = text.lower().strip()
    s = _re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:max_len] or "new_agent"


# ── Phase 4: self-review loop ───────────────────────────────────────────


# Fields where a list-valued recommended_change should be merged with the
# existing list (set-union) rather than replacing it. Keeps Q from
# clobbering the synthesizer's pre-populated control set when an advisor
# rule says "and also add Q14".
_MERGE_LIST_FIELDS: frozenset[str] = frozenset({
    "enabled_controls",
    "compliance_frameworks",
})

# Cap on auto-fix iterations. The advisor is deterministic — if 3 passes
# can't reach zero BLOCKs, something's structurally wrong with the
# recommended_changes and we should surface it rather than loop.
_MAX_REVIEW_ITERATIONS = 3


def _apply_recommended_change(config: dict[str, Any], change: dict[str, Any]) -> None:
    """Apply a single ``recommended_change`` dict to ``config`` in place.

    Handles three shapes the advisor uses:
      * "<field>.add": value          → set-add on a list field
      * "<list-field>": [v1, v2]      → merge with existing if list-typed
      * "<field>": value              → direct assignment
      * "_action": "..."              → meta hint for the UI, no-op here
    """
    for key, value in change.items():
        if key == "_action":
            continue  # navigation hints aren't actionable here
        if key.endswith(".add"):
            base_key = key[:-4]
            existing = set(config.get(base_key, []) or [])
            if isinstance(value, (list, tuple, set)):
                existing.update(value)
            else:
                existing.add(value)
            config[base_key] = sorted(existing)
        elif key in _MERGE_LIST_FIELDS and isinstance(value, list):
            existing = set(config.get(key, []) or [])
            existing.update(value)
            config[key] = sorted(existing)
        else:
            config[key] = value


def _self_review_and_fix(
    config: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Run analyze_form on the proposed config, auto-fix BLOCKs by
    applying their recommended_change, and return (fixed_config,
    self_review_notes, applied_fixes).

    self_review_notes are the residual WARN/INFO cards from the final
    pass — Q's "I checked and here's what I noticed" surface in the UI.

    applied_fixes is the list of advice cards Q auto-corrected. Empty
    when the synthesizer's first pass was already clean (the common
    case in the test invariant).
    """
    applied_fixes: list[dict[str, Any]] = []

    for _ in range(_MAX_REVIEW_ITERATIONS):
        advice = _qoa.analyze_form(config)
        blocks = [a for a in advice if a.get("severity") == _qoa.SEVERITY_BLOCK]
        if not blocks:
            break
        for b in blocks:
            change = b.get("recommended_change") or {}
            if not change:
                # Some BLOCKs (E001 prohibited) carry no auto-fix —
                # fall through; outer loop will surface them as residuals.
                continue
            _apply_recommended_change(config, change)
            applied_fixes.append(b)

    # Final pass for residual WARN/INFO cards
    final_advice = _qoa.analyze_form(config)
    residuals = [
        a for a in final_advice
        if a.get("severity") in (_qoa.SEVERITY_WARN, _qoa.SEVERITY_INFO)
    ]
    # Strip out any unfixable BLOCKs that survived (would only happen for
    # truly unauto-fixable ones like E001 prohibited — but the prohibited
    # path is checked at the top of synthesize, so this should be empty
    # by construction).
    surviving_blocks = [
        a for a in final_advice
        if a.get("severity") == _qoa.SEVERITY_BLOCK
    ]
    return config, residuals + surviving_blocks, applied_fixes


# ── Phase 3: Organization Setup synthesizer ─────────────────────────────


# Industry → starter BU/process suggestions. The operator can edit/extend
# on the /organization page; this just gives them a non-empty starting
# point so they're not staring at an empty list. Each BU has 1-3 starter
# processes that are typical for that industry.
_INDUSTRY_STARTER_BUS: dict[str, list[dict[str, Any]]] = {
    "bank": [
        {"name": "Lending", "code": "LEN", "region": "IN",
         "processes": [
             {"name": "loan_origination", "risk_default": "MEDIUM"},
             {"name": "credit_underwriting", "risk_default": "HIGH"},
             {"name": "loan_disbursement", "risk_default": "HIGH"},
         ]},
        {"name": "Treasury", "code": "TRE", "region": "IN",
         "processes": [
             {"name": "liquidity_management", "risk_default": "MEDIUM"},
         ]},
        {"name": "Customer Support", "code": "CS", "region": "IN",
         "processes": [
             {"name": "customer_query_resolution", "risk_default": "LOW"},
         ]},
    ],
    "nbfc": [
        {"name": "Lending", "code": "LEN", "region": "IN",
         "processes": [
             {"name": "loan_origination", "risk_default": "MEDIUM"},
             {"name": "credit_scoring", "risk_default": "HIGH"},
             {"name": "collections", "risk_default": "MEDIUM"},
         ]},
    ],
    "insurance": [
        {"name": "Underwriting", "code": "UW", "region": "IN",
         "processes": [
             {"name": "policy_underwriting", "risk_default": "HIGH"},
             {"name": "fraud_detection", "risk_default": "MEDIUM"},
         ]},
        {"name": "Claims", "code": "CLM", "region": "IN",
         "processes": [
             {"name": "claims_processing", "risk_default": "MEDIUM"},
         ]},
    ],
    "fintech": [
        {"name": "Wealth", "code": "WEA", "region": "IN",
         "processes": [
             {"name": "portfolio_advice", "risk_default": "MEDIUM"},
         ]},
        {"name": "Lending", "code": "LEN", "region": "IN",
         "processes": [
             {"name": "credit_scoring", "risk_default": "HIGH"},
         ]},
    ],
    "healthcare": [
        {"name": "Clinical", "code": "CLN", "region": "IN",
         "processes": [
             {"name": "diagnostic_assist", "risk_default": "HIGH"},
         ]},
        {"name": "Operations", "code": "OPS", "region": "IN",
         "processes": [
             {"name": "scheduling", "risk_default": "LOW"},
         ]},
    ],
    "manufacturing": [
        {"name": "Operations", "code": "OPS", "region": "IN",
         "processes": [
             {"name": "predictive_maintenance", "risk_default": "MEDIUM"},
             {"name": "quality_inspection", "risk_default": "MEDIUM"},
         ]},
        {"name": "Supply Chain", "code": "SC", "region": "IN",
         "processes": [
             {"name": "demand_forecasting", "risk_default": "LOW"},
         ]},
    ],
    "tech": [
        {"name": "Engineering", "code": "ENG", "region": "IN",
         "processes": [
             {"name": "code_review_assist", "risk_default": "LOW"},
         ]},
        {"name": "Customer Success", "code": "CS", "region": "IN",
         "processes": [
             {"name": "customer_chat", "risk_default": "LOW"},
         ]},
    ],
    "govt": [
        {"name": "Citizen Services", "code": "CIT", "region": "IN",
         "processes": [
             {"name": "service_request_handling", "risk_default": "MEDIUM"},
         ]},
    ],
    "other": [
        {"name": "Operations", "code": "OPS", "region": "IN",
         "processes": [
             {"name": "general_workflow", "risk_default": "MEDIUM"},
         ]},
    ],
}


# Jurisdiction-bundle key → (frameworks list, regions list)
_JURISDICTION_FRAMEWORKS: dict[str, tuple[list[str], list[str]]] = {
    "india_only": (["rbi_free_ai", "dpdpa"], ["IN"]),
    "eu_only":    (["eu_ai_act", "gdpr"], ["EU"]),
    "us_only":    (["nist_ai_rmf"], ["US"]),
    "uk_only":    (["uk_ai_framework", "uk_gdpr"], ["UK"]),
    "india_eu":   (["rbi_free_ai", "dpdpa", "eu_ai_act", "gdpr"], ["IN", "EU"]),
    "multi":      (["rbi_free_ai", "dpdpa", "eu_ai_act", "gdpr",
                    "nist_ai_rmf", "uk_ai_framework", "owasp_llm"],
                   ["IN", "EU", "US", "UK"]),
}


def synthesize_organization(answers: dict[str, Any]) -> dict[str, Any]:
    """Turn organization-setup interview answers into a draft org config.

    Expected ``answers`` shape::

        {
            "organization_name": str,
            "industry": "bank" | "nbfc" | "insurance" | "fintech" |
                        "healthcare" | "manufacturing" | "tech" | "govt" |
                        "other",
            "jurisdictions": "india_only" | "eu_only" | "us_only" | "uk_only" |
                             "india_eu" | "multi",
            "primary_regulator": "rbi" | "sebi" | "irdai" | "ec_ai_office" |
                                 "ico" | "ftc" | "other",
        }

    Returns::

        {
            "blocked": False,
            "profile": "<industry>",
            "proposed_config": {
                "organization_name": str,
                "industry": str,
                "primary_regulator": str,
                "regions": list[str],
                "compliance_frameworks": list[str],
                "starter_business_units": list[BU],
            },
            "reasoning": list[{field, why}],
        }
    """
    org_name = str(answers.get("organization_name") or "").strip()
    industry = str(answers.get("industry") or "other").strip().lower()
    jurisdictions_key = str(answers.get("jurisdictions") or "india_only")
    primary_regulator = str(answers.get("primary_regulator") or "other")

    # Frameworks + regions from jurisdictions
    frameworks, regions = _JURISDICTION_FRAMEWORKS.get(
        jurisdictions_key, _JURISDICTION_FRAMEWORKS["india_only"])
    frameworks = list(frameworks)  # mutable copy

    # Apply starter BUs for the industry, default region = first jurisdiction
    starter_bus_template = _INDUSTRY_STARTER_BUS.get(
        industry, _INDUSTRY_STARTER_BUS["other"])
    primary_region = regions[0] if regions else "IN"
    starter_bus = []
    for bu in starter_bus_template:
        starter_bus.append({
            "name": bu["name"],
            "code": bu["code"],
            "region": primary_region,
            "active": True,
            "annual_budget": 0,
            "currency": "INR" if primary_region == "IN" else "USD",
            "cost_center": "",
            "processes": [
                {
                    "name": p["name"],
                    "code": p["name"][:8].upper().replace("_", ""),
                    "risk_default": p.get("risk_default", "MEDIUM"),
                    "owner_email": "",
                    "budget_per_agent": 5.0,
                    "active": True,
                    "sub_processes": [],
                }
                for p in bu.get("processes", [])
            ],
        })

    # Reasoning
    reasoning: list[dict[str, str]] = []
    reasoning.append(_reason(
        "compliance_frameworks",
        f"Frameworks {', '.join(frameworks)} — derived from your "
        f"jurisdictions ({jurisdictions_key.replace('_', ' + ')}). "
        f"You can drop or add on the form.",
    ))
    reasoning.append(_reason(
        "starter_business_units",
        f"Drafted {len(starter_bus)} starter BU(s) typical for "
        f"a **{industry}** organisation. Each has 1-3 starter processes "
        f"so the Onboard chapter has something to point at when you "
        f"register your first agent.",
    ))
    if industry in ("bank", "nbfc") and "rbi_free_ai" in frameworks:
        reasoning.append(_reason(
            "primary_regulator",
            f"Primary regulator '{primary_regulator}' + RBI FREE-AI in "
            f"the framework set — Q's onboarding advisor will hard-block "
            f"any TIER_3 (autonomous) agents on Lending / Treasury BUs "
            f"per RBI Rec 18.",
        ))
    if jurisdictions_key in ("eu_only", "india_eu", "multi"):
        reasoning.append(_reason(
            "_eu_ai_act_note",
            "EU AI Act applies — when you onboard agents in regulated "
            "use cases (Annex III), the classification wizard at "
            "/eu-ai-act becomes mandatory before going live in the EU.",
        ))

    return {
        "blocked": False,
        "block_reason": None,
        "profile": industry,
        "proposed_config": {
            "organization_name": org_name,
            "industry": industry,
            "primary_regulator": primary_regulator,
            "regions": regions,
            "compliance_frameworks": frameworks,
            "starter_business_units": starter_bus,
        },
        "reasoning": reasoning,
        "annex_iii_match": None,
        "needs_eu_wizard": False,
        # Org-setup config isn't an agent config — analyze_form() doesn't
        # apply. Empty arrays keep the response shape symmetric for the
        # frontend.
        "self_review": [],
        "applied_fixes": [],
    }


# ── Phase 5b: Access Setup synthesizer ──────────────────────────────────


_VALID_ROLES = ("developer", "bu_head", "cio", "admin")


def _normalize_email(raw: str) -> str | None:
    """Lowercase + trim. Returns None for things that don't look like
    a valid email — the synthesizer silently drops malformed entries
    so a stray comma or whitespace doesn't break the apply step."""
    s = (raw or "").strip().lower()
    if "@" not in s or len(s) < 5 or s.startswith("@"):
        return None
    if " " in s:
        return None
    return s


def _normalize_domain(raw: str) -> str:
    """Accept 'yourcompany.com' or '@yourcompany.com'; emit '@yourcompany.com'.
    The login_allowlist column stores domain entries with the leading @."""
    s = (raw or "").strip().lower().lstrip("@")
    if not s or "." not in s:
        return ""
    return f"@{s}"


def synthesize_access_setup(answers: dict[str, Any]) -> dict[str, Any]:
    """Turn access-setup interview answers into a draft for BOTH:
      * login_allowlist_entries — who can sign in
      * user_role_mappings      — what role each signed-in user has

    Expected ``answers`` shape::

        {
            "self_email": str,                      # implicit, from auth
            "organization_email_domain": str,       # "yourcompany.com"
            "access_model": "just_me" | "team" | "domain" | "open",
            "team_emails": str,                     # only when access_model=team
            "role_mode": "solo" | "centralised" | "bu_split",
        }

    Returns::

        {
            "blocked": False,
            "profile": <access_model>,
            "proposed_config": {
                "login_allowlist_entries": [{entry, description}],
                "user_role_mappings":      [{email, role, bu_name?}],
                "organization_email_domain": str,
                "access_model": str,
                "role_mode": str,
            },
            "reasoning": list[{field, why}],
        }
    """
    self_email = _normalize_email(str(answers.get("self_email", "") or ""))
    domain_input = str(answers.get("organization_email_domain", "") or "")
    domain = _normalize_domain(domain_input)
    access_model = str(answers.get("access_model") or "just_me")
    role_mode = str(answers.get("role_mode") or "solo")
    team_emails_raw = str(answers.get("team_emails", "") or "")

    # Always start with the operator's own email as admin — the user
    # who's running the interview is signed in, so they're the natural
    # initial admin. If self_email is missing, emit a placeholder the
    # frontend can swap in when applying.
    if self_email:
        seed_admin = self_email
    elif domain:
        seed_admin = f"YOU@{domain.lstrip('@')}"
    else:
        seed_admin = "YOU@example.com"

    login_entries: list[dict[str, Any]] = []
    role_mappings: list[dict[str, Any]] = [
        {"email": seed_admin, "role": "admin", "bu_name": None},
    ]
    reasoning: list[dict[str, str]] = []

    # ── Build login_allowlist + role mappings per access_model ──

    if access_model == "just_me":
        if self_email:
            login_entries.append({
                "entry": self_email,
                "description": "Single-user mode (only you).",
            })
        reasoning.append(_reason(
            "access_model",
            "Single-user mode: just your account is on the allowlist, "
            "and you're the sole admin. Add more users later from "
            "/admin/users when you onboard a teammate.",
        ))
    elif access_model == "team":
        # Parse comma- or whitespace-separated emails
        candidates = [
            _normalize_email(e)
            for piece in team_emails_raw.replace("\n", ",").split(",")
            for e in piece.split()
        ]
        team = [e for e in candidates if e]
        # Always include self
        if self_email and self_email not in team:
            team.insert(0, self_email)
        # Dedup, preserve order
        seen: set[str] = set()
        team = [e for e in team if not (e in seen or seen.add(e))]

        for e in team:
            login_entries.append({
                "entry": e,
                "description": "Team member (Q draft).",
            })

        # Role assignments per role_mode
        if role_mode == "solo":
            # First (self) = admin; everyone else = developer
            for e in team:
                if e == seed_admin:
                    continue
                role_mappings.append({
                    "email": e, "role": "developer", "bu_name": None,
                })
        elif role_mode == "centralised":
            # First = admin (you); second = cio; rest = developer
            others = [e for e in team if e != seed_admin]
            if others:
                role_mappings.append({
                    "email": others[0], "role": "cio", "bu_name": None,
                })
                for e in others[1:]:
                    role_mappings.append({
                        "email": e, "role": "developer", "bu_name": None,
                    })
        elif role_mode == "bu_split":
            # First = admin; rest become bu_head with placeholder bu_name
            # (operator picks the actual BU on /admin/users).
            others = [e for e in team if e != seed_admin]
            for e in others:
                role_mappings.append({
                    "email": e,
                    "role": "bu_head",
                    "bu_name": "PICK_BU",  # operator must set on the form
                })

        reasoning.append(_reason(
            "access_model",
            f"Listed {len(team)} email(s) for the allowlist. Tightest control — "
            f"only people you've named can sign in.",
        ))
    elif access_model == "domain":
        if not domain:
            reasoning.append(_reason(
                "organization_email_domain",
                "Domain wasn't valid (need something like 'yourcompany.com'). "
                "Falling back to single-user mode for the allowlist; you can "
                "add the domain entry manually on /admin/users.",
            ))
            if self_email:
                login_entries.append({
                    "entry": self_email,
                    "description": "Single-user fallback (domain invalid).",
                })
        else:
            login_entries.append({
                "entry": domain,
                "description": f"Anyone with {domain} can sign in.",
            })
            reasoning.append(_reason(
                "access_model",
                f"Domain-allow: anyone with an {domain} email can sign in. "
                f"Default role for new sign-ins is 'developer' (submit only). "
                f"Promote individuals to admin/cio/bu_head from /admin/users "
                f"as they need it.",
            ))
    elif access_model == "open":
        # Empty allowlist → fallback to env-var or open SSO. Frontend
        # banner should warn the operator that this is dev/demo only.
        reasoning.append(_reason(
            "access_model",
            "Open SSO: no allowlist entries created. Anyone with a valid "
            "Google/Microsoft sign-in can access ACP. **NEVER recommended "
            "for production** — anyone in the world can submit agents.",
        ))

    # ── Role-mode reasoning (not duplicated for team flow above) ──
    if access_model != "team":
        if role_mode == "solo":
            reasoning.append(_reason(
                "role_mode",
                "Solo mode: you're the only admin. New sign-ins land as "
                "'developer' (can submit, can't approve).",
            ))
        elif role_mode == "centralised":
            reasoning.append(_reason(
                "role_mode",
                "Centralised mode: you're admin (platform), CIO is org-wide "
                "final approver. Pick a CIO email on /admin/users.",
            ))
        elif role_mode == "bu_split":
            reasoning.append(_reason(
                "role_mode",
                "BU-split mode: each BU has a head who reviews their own BU's "
                "onboarding requests. Assign bu_head emails on /admin/users — "
                "Q drafted placeholders with bu_name='PICK_BU' for you to fill.",
            ))

    # Audit-style note about what the user must do post-apply
    placeholder_count = sum(
        1 for r in role_mappings if r.get("bu_name") == "PICK_BU"
    )
    if placeholder_count > 0:
        reasoning.append(_reason(
            "_post_apply_note",
            f"{placeholder_count} bu_head row(s) carry bu_name='PICK_BU' — "
            f"edit each on /admin/users to point at the right BU before they "
            f"approve any onboarding requests.",
        ))

    return {
        "blocked": False,
        "block_reason": None,
        "profile": access_model,
        "proposed_config": {
            "login_allowlist_entries": login_entries,
            "user_role_mappings": role_mappings,
            "organization_email_domain": domain,
            "access_model": access_model,
            "role_mode": role_mode,
        },
        "reasoning": reasoning,
        "annex_iii_match": None,
        "needs_eu_wizard": False,
        "self_review": [],
        "applied_fixes": [],
    }


# ── Phase 5c: AI Policy synthesizer ─────────────────────────────────────


# Allowed jurisdiction codes mirror _ALLOWED_AI_POLICY_JURISDICTIONS in app.py.
_ALLOWED_POLICY_JURISDICTIONS = frozenset({
    "rbi_free_ai", "eu_ai_act", "uk_ai", "nist_ai_rmf",
})


def _ai_policy_jurisdictions_from_org_or_default(
    answers: dict[str, Any],
) -> list[str]:
    """Pick jurisdictions for the policy from the org draft if available,
    falling back to RBI FREE-AI as the most common starting point for
    Indian customers.

    Frontend can pass `jurisdictions` directly in the answer dict (from
    the org draft); otherwise we default. Filter to allowed values only —
    the backend rejects unknown jurisdictions.
    """
    raw = answers.get("jurisdictions") or []
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, list):
        filtered = [j for j in raw if j in _ALLOWED_POLICY_JURISDICTIONS]
        if filtered:
            return filtered
    return ["rbi_free_ai"]


_TIER3_APPETITE_LABEL = {
    "none": "No autonomous (TIER_3) agents permitted anywhere in the org",
    "read_only": "TIER_3 permitted only for read-only flows",
    "case_by_case": "TIER_3 permitted on a per-agent basis with explicit board approval",
}

_HITL_THRESHOLD_LABEL = {
    "all_writes": "All writes (state-changing actions) require human approval before execution",
    "financial_only": "Financial transactions require human approval; non-financial writes auto-approve",
    "high_value": "Transactions valued at ₹50,000 or above require human approval; smaller writes auto-approve",
}

_PII_DEFAULT_LABEL = {
    "block": "Block — agents must not store PII in their memory at all",
    "redact": "Redact — PII is masked (e.g. '****1234') before storage; full values are scrubbed in audit logs",
    "allow_with_doc": "Allow with documented justification — per-agent rationale must be on file before raw PII is stored",
}


def _synthesize_policy_body_md(
    *,
    organization_name: str | None,
    bu_scope: str,
    bu_name: str,
    tier3_appetite: str,
    hitl_threshold: str,
    pii_default: str,
    jurisdictions: list[str],
) -> str:
    """Generate the policy body markdown. Defensible-but-editable: covers
    the sections most boards expect to see (scope, risk appetite, HITL,
    PII, jurisdictions, lifecycle) without locking the operator into
    language that won't fit their organisation.
    """
    org = organization_name or "[Organisation]"
    scope_line = (
        f"All AI agents operated by {org} across every business unit"
        if bu_scope == "org_wide"
        else f"AI agents operated within the {bu_name} business unit only"
    )
    juris_line = ", ".join(jurisdictions)

    return f"""# AI Governance Policy

**Organisation:** {org}
**Version:** v1.0.0 (draft)
**Scope:** {scope_line}.
**Jurisdictions:** {juris_line}

## 1. Purpose

This policy establishes the principles and controls under which {org}
designs, deploys, and operates AI agents. It aligns to {juris_line} and
sets the floor for risk appetite, human oversight, and data handling
across every agent on the ACP platform.

## 2. Scope

{scope_line}. The policy applies to:

- All agents registered through the ACP onboarding flow.
- All sub-agents and tool calls invoked by registered agents.
- All third-party AI services (MCP servers, external APIs) consumed
  by registered agents.

## 3. Risk Appetite

**Autonomy tiers:** {_TIER3_APPETITE_LABEL[tier3_appetite]}.

Tier 1 agents (read-only) are permitted broadly. Tier 2 agents
(supervised — every write reviewed) are the default for write-capable
flows. Tier 3 agents (autonomous) are restricted as stated above.

## 4. Human Oversight (HITL)

{_HITL_THRESHOLD_LABEL[hitl_threshold]}. The Q5 HumanInLoop control
enforces this at runtime; bypassing it requires CIO sign-off and is
audited.

## 5. Data Governance

**PII handling default:** {_PII_DEFAULT_LABEL[pii_default]}.

The Q25 PII/DLP control enforces the chosen default at runtime. Any
deviation per agent must be justified in the agent's onboarding
governance config and approved by the CIO.

## 6. Auditability

Every agent decision is captured by Q4 Tracing. Audit retention is at
least 90 days; financial-BU agents retain audit data for the longer
of 7 years or the regulator-mandated period.

## 7. Lifecycle

Each agent is reviewed annually or after any material change (new
tools, new data sources, new jurisdiction). A policy review cycle
runs every 12 months from the board-approval date below.

## 8. Liability & Incident Reporting

Operational liability rests with the BU owning the agent. Platform
liability rests with the CIO via the ACP platform team. Serious
incidents are reported through the ACP incident register
(`/incidents`) within the timeframe required by the relevant
regulator (EU AI Act Art 73: 15 days; RBI: 24 hours for material
incidents).

## 9. Approval

This policy takes effect upon board approval.
"""


def synthesize_ai_policy(answers: dict[str, Any]) -> dict[str, Any]:
    """Turn AI Policy interview answers into a draft policy payload.

    Expected ``answers`` shape::

        {
            "policy_scope": "org_wide" | "per_bu",
            "tier3_appetite": "none" | "read_only" | "case_by_case",
            "hitl_threshold": "all_writes" | "financial_only" | "high_value",
            "pii_default": "block" | "redact" | "allow_with_doc",
            "jurisdictions": list[str] | None,    # implicit from org draft
            "organization_name": str | None,      # implicit from org draft
            "bu_name": str | None,                # only when policy_scope=per_bu
        }

    Returns a payload shaped for POST /api/ai-policy::

        {
            "blocked": False,
            "profile": <policy_scope>,
            "proposed_config": {
                "title": str,
                "version": "v1.0.0",
                "bu": str,                         # "" for org_wide
                "status": "draft",
                "body_md": str,                    # synthesized markdown
                "jurisdictions": list[str],
                "scope": dict,
                "risk_appetite": dict,
                "operational_safeguards": dict,
                "consumer_protection": dict,
                "liability_framework": dict,
            },
            "reasoning": list[{field, why}],
        }
    """
    policy_scope = str(answers.get("policy_scope") or "org_wide")
    tier3_appetite = str(answers.get("tier3_appetite") or "case_by_case")
    hitl_threshold = str(answers.get("hitl_threshold") or "all_writes")
    pii_default = str(answers.get("pii_default") or "redact")
    organization_name = answers.get("organization_name") or None
    bu_name_raw = str(answers.get("bu_name") or "").strip()

    jurisdictions = _ai_policy_jurisdictions_from_org_or_default(answers)

    # When per-BU but no BU named, fall back to org-wide rather than
    # a placeholder — operator can split later.
    if policy_scope == "per_bu" and not bu_name_raw:
        policy_scope = "org_wide"
        bu_name = ""
    else:
        bu_name = bu_name_raw if policy_scope == "per_bu" else ""

    org_label = organization_name or "ACP-governed organisation"
    title = (
        f"{org_label} — AI Governance Policy v1.0"
        if policy_scope == "org_wide"
        else f"{org_label} — {bu_name} AI Governance Policy v1.0"
    )

    body_md = _synthesize_policy_body_md(
        organization_name=organization_name,
        bu_scope=policy_scope,
        bu_name=bu_name,
        tier3_appetite=tier3_appetite,
        hitl_threshold=hitl_threshold,
        pii_default=pii_default,
        jurisdictions=jurisdictions,
    )

    proposed_config: dict[str, Any] = {
        "title": title,
        "version": "v1.0.0",
        "bu": bu_name,
        "status": "draft",
        "body_md": body_md,
        "jurisdictions": jurisdictions,
        "scope": {
            "policy_scope": policy_scope,
            "covers_subagents": True,
            "covers_third_party_mcp": True,
        },
        "risk_appetite": {
            "max_autonomy_tier": "TIER_2" if tier3_appetite == "none" else "TIER_3",
            "tier3_policy": tier3_appetite,
            "tier3_rationale": _TIER3_APPETITE_LABEL[tier3_appetite],
        },
        "operational_safeguards": {
            "hitl_threshold": hitl_threshold,
            "hitl_rationale": _HITL_THRESHOLD_LABEL[hitl_threshold],
            "pii_default": pii_default,
            "pii_rationale": _PII_DEFAULT_LABEL[pii_default],
            "audit_retention_days_min": 90,
            "audit_retention_days_financial": 365 * 7,  # 7 years
        },
        "consumer_protection": {
            "ai_disclosure_required": True,
            "redaction_default": pii_default in ("block", "redact"),
        },
        "liability_framework": {
            "operational_owner": "BU_OWNER",
            "platform_owner": "CIO",
            "incident_report_eu_ai_act_days": 15,
            "incident_report_rbi_hours": 24,
        },
    }

    reasoning: list[dict[str, str]] = []
    reasoning.append(_reason(
        "policy_scope",
        f"Policy scope: {policy_scope}. " +
        ("One document covers every agent across all BUs — simpler and the " +
         "default for first-time operators."
         if policy_scope == "org_wide"
         else f"Scoped to the {bu_name} BU only — separate policies per BU "
              f"is right for orgs whose BUs have very different AI use cases."),
    ))
    reasoning.append(_reason(
        "risk_appetite",
        f"TIER_3 policy: **{_TIER3_APPETITE_LABEL[tier3_appetite]}**. " +
        ("This means Q's onboarding advisor will hard-block any TIER_3 "
         "agent submission via R001 (financial BU) + a new policy-tier "
         "rule (any BU). Strictest profile."
         if tier3_appetite == "none"
         else "Operator-friendly default — matches what most banks and "
              "regulated NBFCs ship with on day one."),
    ))
    reasoning.append(_reason(
        "operational_safeguards",
        f"HITL: **{_HITL_THRESHOLD_LABEL[hitl_threshold]}**. " +
        f"PII: **{_PII_DEFAULT_LABEL[pii_default]}**. " +
        "Q5 HumanInLoop + Q25 PII/DLP enforce these at runtime; the "
        "policy makes them documented (audit-ready).",
    ))
    reasoning.append(_reason(
        "jurisdictions",
        f"Jurisdictions: {', '.join(jurisdictions)}. Pulled from your "
        f"org-setup draft (or defaulted to RBI FREE-AI for fresh orgs). "
        f"You can edit on /ai-policy if your CISO requires more.",
    ))
    reasoning.append(_reason(
        "_post_apply_note",
        "Status starts as 'draft'. Edit the policy body if needed, then "
        "click **Submit for board approval** on /ai-policy — that flips "
        "status to 'board_approved' and unlocks agent onboarding "
        "(satisfies R001 NO_POLICY_EXISTS hard prereq).",
    ))

    return {
        "blocked": False,
        "block_reason": None,
        "profile": policy_scope,
        "proposed_config": proposed_config,
        "reasoning": reasoning,
        "annex_iii_match": None,
        "needs_eu_wizard": "eu_ai_act" in jurisdictions,
        "self_review": [],
        "applied_fixes": [],
    }
