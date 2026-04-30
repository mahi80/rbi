"""Q onboarding advisor — v59.0 (Skynet-style real-time guidance).

While an operator fills in the agent-onboarding form, the frontend POSTs the
current form snapshot here on a 500 ms debounce. This module returns a list
of advice cards: deterministic rules only — no SLM call in the hot path.
The SLM ("Review with Q" button) is layered on top by the endpoint when the
operator explicitly asks for narrative review.

Surface:
  - ``analyze_form(snapshot: dict, *, ack_codes: set[str] | None = None) -> list[Advice]``
  - ``Advice`` — TypedDict with severity / field / code / message / recommended_change / evidence
  - ``RULES`` — ordered list of rule callables for testability

Mythos vision invariant 4 (no fabrication): every advice card carries an
``evidence`` dict with the exact form values that triggered it. The frontend
reproduces those values verbatim in the operator-facing card.

Sacred set source of truth: ``mascot_control_advisor._SACRED_CONTROLS``
(non-financial) + ``_FINANCIAL_SACRED_CONTROLS`` (financial). We do NOT
re-define the set here — single source.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable, TypedDict

import mascot_control_advisor as _advisor
from control_names import human_label


# ── Severity ladder ─────────────────────────────────────────────────────
# block — submit must not proceed until resolved (sacred-off, fin+TIER_3, fin+pii=allow)
# warn  — strong recommendation; submit can proceed with risk_justification
# info  — context note; never blocks

SEVERITY_BLOCK = "block"
SEVERITY_WARN = "warn"
SEVERITY_INFO = "info"


class Advice(TypedDict, total=False):
    severity: str
    field: str
    code: str
    message: str
    recommended_change: dict[str, Any]
    evidence: dict[str, Any]


# ── Helpers ─────────────────────────────────────────────────────────────

# Regex for transaction-class processes (R002). Whole-word so "transmission"
# doesn't match "transaction".
_TXN_PATTERN = re.compile(
    r"\b(transaction|payment|disbursement|transfer|settlement)\b",
    re.IGNORECASE,
)


def _is_financial_bu(bu: str | None) -> bool:
    """Mirrors mascot_control_advisor._FINANCIAL_BU_SUBSTRINGS."""
    if not bu:
        return False
    bu_l = str(bu).lower()
    return any(sub in bu_l for sub in _advisor._FINANCIAL_BU_SUBSTRINGS)


def _enabled_controls(snapshot: dict[str, Any]) -> set[str]:
    raw = snapshot.get("enabled_controls") or []
    if not isinstance(raw, (list, tuple, set)):
        return set()
    return {str(c) for c in raw}


def _truthy(value: Any) -> bool:
    """Form values arrive as Python booleans from JSON, but be defensive
    against the occasional string ('true' / 'false') a debouncer might
    flush before deserialization."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "on"}
    return bool(value)


# ── Rules ───────────────────────────────────────────────────────────────
#
# Each rule is a pure function: snapshot -> list[Advice]. Most return 0 or 1
# advice; R003 (sacred-off) can return up to 6 (one per missing sacred ID).
# Order matters only for human readability of the rendered card stack —
# blocks cluster at top via severity sort in the endpoint.


def r001_financial_tier3(snapshot: dict[str, Any]) -> list[Advice]:
    """Financial BU + TIER_3 → BLOCK."""
    bu = snapshot.get("bu")
    tier = snapshot.get("autonomy_tier")
    if _is_financial_bu(bu) and tier == "TIER_3":
        return [Advice(
            severity=SEVERITY_BLOCK,
            field="autonomy_tier",
            code="FIN_TIER3",
            message=(
                f"TIER_3 means the agent acts on its own with no operator approval — "
                f"that's a non-starter on a {bu} BU. The Indian regulator (RBI FREE-AI "
                f"Rec 18) caps financial agents at TIER_2 (supervised: operator confirms "
                f"each action). Drop to TIER_2 — {human_label('Q14')} and "
                f"{human_label('Q6')} both need it."
            ),
            recommended_change={"autonomy_tier": "TIER_2"},
            evidence={"bu": bu, "autonomy_tier": tier},
        )]
    return []


def r002_transaction_low_risk(snapshot: dict[str, Any]) -> list[Advice]:
    """LOW risk on a transaction-class process → WARN."""
    risk = snapshot.get("risk_level")
    process = snapshot.get("process_name") or ""
    if risk == "LOW" and _TXN_PATTERN.search(str(process)):
        return [Advice(
            severity=SEVERITY_WARN,
            field="risk_level",
            code="TXN_LOW",
            message=(
                f"Process name '{process}' looks like a transaction-class flow "
                f"(payments, disbursements, settlements — real money moves). "
                f"These usually rate MEDIUM minimum: at MEDIUM the audit cadence "
                f"is semi-annual instead of annual, and {human_label('Q5')} "
                f"kicks in earlier. Bump risk_level to MEDIUM."
            ),
            recommended_change={"risk_level": "MEDIUM"},
            evidence={"risk_level": risk, "process_name": process},
        )]
    return []


def r003_sacred_unchecked(snapshot: dict[str, Any]) -> list[Advice]:
    """One BLOCK card per missing sacred control."""
    enabled = _enabled_controls(snapshot)
    if not enabled:
        return []  # form not yet filled — wait for explicit toggles
    bu = snapshot.get("bu")
    sacred = set(_advisor._SACRED_CONTROLS)
    if _is_financial_bu(bu):
        sacred |= _advisor._FINANCIAL_SACRED_CONTROLS
    missing = sorted(sacred - enabled)
    out: list[Advice] = []
    for control_id in missing:
        # Verbose label — sacred-set BLOCKs are the most operator-visible
        # cards in the advisor; spell out what the control does so a CISO
        # who doesn't have the catalogue memorised understands the stakes.
        verbose = human_label(control_id, with_purpose=True)
        short = human_label(control_id)  # for the second mention
        out.append(Advice(
            severity=SEVERITY_BLOCK,
            field="enabled_controls",
            code=f"SACRED_OFF:{control_id}",
            message=(
                f"{verbose} is in the sacred set — only the relaxation "
                f"engine can disable it after 30 calm days, never at "
                f"onboarding. Re-enable {short} to proceed."
            ),
            recommended_change={"enabled_controls.add": control_id},
            evidence={"missing_control": control_id, "bu": bu},
        ))
    return out


def r004_no_compliance_framework(snapshot: dict[str, Any]) -> list[Advice]:
    """No compliance framework picked → WARN (recommend rbi_free_ai for fin)."""
    frameworks = snapshot.get("compliance_frameworks") or []
    if frameworks:
        return []
    bu = snapshot.get("bu")
    is_fin = _is_financial_bu(bu)
    rec = "rbi_free_ai" if is_fin else "nist_ai_rmf"
    rec_human = "RBI FREE-AI (Indian regulator's AI guidance)" if is_fin else "NIST AI RMF (US AI risk framework)"
    return [Advice(
        severity=SEVERITY_WARN,
        field="compliance_frameworks",
        code="NO_FRAMEWORK",
        message=(
            f"Pick at least one compliance framework so audits can trace this "
            f"agent back to your board-approved AI policy. {rec_human} is the "
            f"right default for a {bu or 'this'} BU — it's what regulators expect "
            f"to see referenced. Don't have a board policy yet? Create one at "
            f"/ai-policy first, then come back here."
        ),
        recommended_change={"compliance_frameworks": [rec]},
        evidence={"bu": bu, "frameworks_count": 0},
    )]


def r005_low_budget_financial(snapshot: dict[str, Any]) -> list[Advice]:
    """Financial BU + TIER_2 + cost_budget < $0.10 → WARN."""
    bu = snapshot.get("bu")
    tier = snapshot.get("autonomy_tier")
    budget = snapshot.get("cost_budget")
    if not _is_financial_bu(bu) or tier != "TIER_2":
        return []
    try:
        budget_f = float(budget) if budget is not None else None
    except (TypeError, ValueError):
        return []
    if budget_f is None or budget_f >= 0.10:
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="cost_budget",
        code="LOW_BUDGET_FIN",
        message=(
            f"Cost budget ${budget_f:.2f} on a financial TIER_2 agent will "
            f"trigger {human_label('Q11')} on most non-trivial decisions. "
            f"Lift to $0.50 minimum so legitimate work isn't blocked at "
            f"the 80% warning line."
        ),
        recommended_change={"cost_budget": 0.50},
        evidence={"bu": bu, "autonomy_tier": tier, "cost_budget": budget_f},
    )]


def r006_pii_allow_financial(snapshot: dict[str, Any]) -> list[Advice]:
    """Financial BU + memory_pii_mode == 'allow' → BLOCK."""
    bu = snapshot.get("bu")
    pii_mode = snapshot.get("memory_pii_mode")
    if _is_financial_bu(bu) and pii_mode == "allow":
        return [Advice(
            severity=SEVERITY_BLOCK,
            field="memory_pii_mode",
            code="PII_ALLOW_FIN",
            message=(
                f"memory_pii_mode='allow' lets the agent store raw PII (PAN, Aadhaar, "
                f"account numbers) in its memory — that's a DPDPA §8(3) violation on a "
                f"{bu} BU and breaks RBI's data-minimization rule (Rec 21). Switch to "
                f"'redact' (mask before store, default for finance) or 'block' (refuse to "
                f"store at all — strictest)."
            ),
            recommended_change={"memory_pii_mode": "redact"},
            evidence={"bu": bu, "memory_pii_mode": pii_mode},
        )]
    return []


def r007_eu_no_watermark(snapshot: dict[str, Any]) -> list[Advice]:
    """EU AI Act selected + provenance_watermark off → WARN."""
    frameworks = snapshot.get("compliance_frameworks") or []
    if "eu_ai_act" not in frameworks:
        return []
    watermark = snapshot.get("provenance_watermark", True)
    if _truthy(watermark):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="provenance_watermark",
        code="EU_NO_WATERMARK",
        message=(
            f"You picked EU AI Act in compliance frameworks, but provenance_watermark "
            f"is off. Article 50 of the EU AI Act requires AI-generated outputs to be "
            f"marked as machine-readable (watermarks or signed metadata) so downstream "
            f"users know the content came from an AI. {human_label('Q32')} won't work "
            f"without this. Turn it on."
        ),
        recommended_change={"provenance_watermark": True},
        evidence={"frameworks": frameworks, "provenance_watermark": watermark},
    )]


def r008_no_crossbu_consent(snapshot: dict[str, Any]) -> list[Advice]:
    """Financial BU + cross_bu_consent off → WARN."""
    bu = snapshot.get("bu")
    if not _is_financial_bu(bu):
        return []
    consent = snapshot.get("cross_bu_consent", True)
    if _truthy(consent):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="cross_bu_consent",
        code="NO_CROSSBU_CONSENT",
        message=(
            f"With cross_bu_consent off, this {bu} agent can pull data from other BUs "
            f"(say, marketing or HR) without explicit consent — that breaks RBI's "
            f"purpose-limitation rule (Rec 22) and GDPR Article 6. Recommended ON for "
            f"any financial BU. Operator confirms each cross-BU read at runtime."
        ),
        recommended_change={"cross_bu_consent": True},
        evidence={"bu": bu, "cross_bu_consent": consent},
    )]


def r009_critical_no_redteam(snapshot: dict[str, Any]) -> list[Advice]:
    """CRITICAL/SUPER_CRITICAL criticality + pre_deploy_red_team off → WARN."""
    criticality = snapshot.get("criticality")
    if criticality not in ("CRITICAL", "SUPER_CRITICAL"):
        return []
    redteam = snapshot.get("pre_deploy_red_team", False)
    if _truthy(redteam):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="pre_deploy_red_team",
        code="CRIT_NO_REDTEAM",
        message=(
            f"{criticality} criticality without pre-deploy Red Team "
            f"({human_label('Q23')}) leaves OWASP LLM Top 10 attacks "
            f"(prompt injection, jailbreak, data exfil) unscanned. "
            f"Recommended ON for CRITICAL+."
        ),
        recommended_change={"pre_deploy_red_team": True},
        evidence={"criticality": criticality, "pre_deploy_red_team": redteam},
    )]


def r010_long_retention_pii(snapshot: dict[str, Any]) -> list[Advice]:
    """Financial BU + memory_retention_days > 90 → INFO (GDPR floor)."""
    bu = snapshot.get("bu")
    retention = snapshot.get("memory_retention_days")
    if not _is_financial_bu(bu) or retention is None:
        return []
    try:
        retention_i = int(retention)
    except (TypeError, ValueError):
        return []
    if retention_i <= 90:
        return []
    return [Advice(
        severity=SEVERITY_INFO,
        field="memory_retention_days",
        code="LONG_RETENTION_PII",
        message=(
            f"{retention_i}-day memory retention on a financial BU. GDPR "
            "Article 5(1)(e) and RBI Rec 21 floor is 90 days for PII-handling "
            "agents — longer needs documented business justification."
        ),
        recommended_change={"memory_retention_days": 90},
        evidence={"bu": bu, "memory_retention_days": retention_i},
    )]


# ── EU AI Act onboarding rules (Sprint 1 of the EU AI Act Compliance Pack) ──
# These look at the agent's BU + process name + EU AI Act classification (if
# the wizard has been run) and surface obligations the operator can address
# at onboarding time. Source of truth for the controls↔articles map:
# acp-dashboard/eu_ai_act.py.

# Process-name keywords that suggest Annex III high-risk use cases.
# No trailing \b — Python's \b doesn't fire between word chars (including
# underscores), so "hiring_screen_v2" wouldn't match \b at end of "hiring".
# Patterns are prefix-style anchored only at the leading boundary.
_ANNEX_III_PROCESS_PATTERN = re.compile(
    r"\b(hiring|recruit|recruitment|cv[_ ]screen|resume[_ ]screen|"
    r"performance[_ ]review|promotion[_ ]decision|"
    r"credit[_ ]scor|loan[_ ]approval|underwriting|insurance[_ ]risk|"
    r"emergency[_ ]dispatch|"
    r"law[_ ]enforce|recidivism|migration[_ ]risk|asylum[_ ]assess|"
    r"biometric[_ ]id|face[_ ]recognition|"
    r"educ(?:ation)?[_ ]grade|exam[_ ]proctor)",
    re.IGNORECASE,
)

# Process-name keywords that match Article 5 prohibited practices.
_PROHIBITED_PROCESS_PATTERN = re.compile(
    r"\b(social[_ ]scor|emotion[_ ]workplace|emotion[_ ]education|"
    r"predictive[_ ]polic|facial[_ ]scrap|"
    r"realtime[_ ]biometric[_ ]public)",
    re.IGNORECASE,
)

# Process-name keywords for Article 50 transparency (limited risk).
_GENERATIVE_PROCESS_PATTERN = re.compile(
    r"\b(chatbot|chat[_ ]assistant|virtual[_ ]assistant|"
    r"content[_ ]generation|copy[_ ]generation|image[_ ]generation|"
    r"text[_ ]generation)",
    re.IGNORECASE,
)


def _eu_classification_tier(snapshot: dict[str, Any]) -> str | None:
    """Return the persisted EU AI Act tier on the snapshot, if any.

    The frontend wizard writes ``snapshot["eu_ai_act_classification"] =
    {"tier": "...", ...}``. If the wizard hasn't been run, returns None
    (the rules below fall back to bu/process_name heuristics).
    """
    raw = snapshot.get("eu_ai_act_classification")
    if isinstance(raw, dict):
        tier = raw.get("tier")
        return str(tier) if tier else None
    return None


def e001_prohibited_process(snapshot: dict[str, Any]) -> list[Advice]:
    """Process name matches Article 5 prohibited practices → BLOCK.

    Hard gate at onboarding: operator must rephrase or abandon. Cannot be
    placed on the EU market.
    """
    process_name = str(snapshot.get("process_name") or "")
    if not _PROHIBITED_PROCESS_PATTERN.search(process_name):
        # Also block if classification wizard returned prohibited
        if _eu_classification_tier(snapshot) != "prohibited":
            return []
    return [Advice(
        severity=SEVERITY_BLOCK,
        field="process_name",
        code="EU_AI_ACT_PROHIBITED",
        message=(
            f"Process '{process_name}' matches an EU AI Act Article 5 prohibited "
            f"practice. AI systems performing social scoring, emotion recognition "
            f"in workplace/education, untargeted facial scraping, or real-time "
            f"public biometric ID cannot be placed on the EU market. If this "
            f"agent isn't actually doing one of those things, rename the process "
            f"so the audit trail isn't ambiguous."
        ),
        recommended_change={},
        evidence={
            "process_name": process_name,
            "tier": _eu_classification_tier(snapshot),
        },
    )]


def e002_annex_iii_unclassified(snapshot: dict[str, Any]) -> list[Advice]:
    """BU/process suggests Annex III high-risk but no wizard run yet → WARN.

    The wizard is the only way to formally classify. Without it, audit-trail
    integrity drops — auditor will ask "why did you decide this isn't high-risk?"
    """
    if _eu_classification_tier(snapshot) is not None:
        return []  # already classified
    process_name = str(snapshot.get("process_name") or "")
    bu = str(snapshot.get("bu") or "")
    haystack = f"{bu} {process_name}"
    if not _ANNEX_III_PROCESS_PATTERN.search(haystack):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="eu_ai_act_classification",
        code="EU_AI_ACT_UNCLASSIFIED_ANNEX_III",
        message=(
            f"This agent looks like an Annex III high-risk use case (BU='{bu}', "
            f"process='{process_name}'). Run the EU AI Act wizard at "
            f"/eu-ai-act/{{agent_id}}/classify to formally classify and unlock "
            f"the conformity-assessment pack. If you serve EU customers, "
            f"unclassified high-risk agents are an audit liability."
        ),
        recommended_change={},
        evidence={"bu": bu, "process_name": process_name},
    )]


def e003_high_risk_no_fairness(snapshot: dict[str, Any]) -> list[Advice]:
    """High-risk EU AI Act tier + Q14 Fairness disabled → WARN (Article 10/15)."""
    tier = _eu_classification_tier(snapshot)
    if tier != "high_risk":
        return []
    if "Q14" in _enabled_controls(snapshot):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="enabled_controls",
        code="EU_AI_ACT_NO_Q14_FAIRNESS",
        message=(
            f"High-risk agent without {human_label('Q14')}. EU AI Act Articles 10 "
            f"(data governance) and 15 (accuracy + non-discrimination) require "
            f"bias examination across protected groups. Q14 Fairness is the "
            f"runtime control that produces that evidence. Recommended ON."
        ),
        recommended_change={"enabled_controls": ["Q14"]},
        evidence={"tier": tier, "q14_enabled": False},
    )]


def e004_high_risk_no_human_oversight(snapshot: dict[str, Any]) -> list[Advice]:
    """High-risk EU AI Act tier + Q5 HumanInLoop disabled → WARN (Article 14)."""
    tier = _eu_classification_tier(snapshot)
    if tier != "high_risk":
        return []
    if "Q5" in _enabled_controls(snapshot):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="enabled_controls",
        code="EU_AI_ACT_NO_Q5_HUMAN_OVERSIGHT",
        message=(
            f"High-risk agent without {human_label('Q5')}. EU AI Act Article 14 "
            f"requires natural persons to be able to override or reverse outputs "
            f"during use. Q5 HumanInLoop is the approval-gate control that "
            f"satisfies this. Recommended ON."
        ),
        recommended_change={"enabled_controls": ["Q5"]},
        evidence={"tier": tier, "q5_enabled": False},
    )]


def e005_high_risk_no_tracing(snapshot: dict[str, Any]) -> list[Advice]:
    """High-risk EU AI Act tier + Q4 Tracing disabled → WARN (Article 12)."""
    tier = _eu_classification_tier(snapshot)
    if tier != "high_risk":
        return []
    if "Q4" in _enabled_controls(snapshot):
        return []
    return [Advice(
        severity=SEVERITY_WARN,
        field="enabled_controls",
        code="EU_AI_ACT_NO_Q4_TRACING",
        message=(
            f"High-risk agent without {human_label('Q4')}. EU AI Act Article 12 "
            f"requires automatic logging of events over the system's lifetime "
            f"with deterministic traceability. Q4 Tracing is the per-call audit "
            f"backbone — without it the Article 12 export in the conformity pack "
            f"is empty. Recommended ON."
        ),
        recommended_change={"enabled_controls": ["Q4"]},
        evidence={"tier": tier, "q4_enabled": False},
    )]


def e006_generative_no_transparency(snapshot: dict[str, Any]) -> list[Advice]:
    """Generative/chatbot process without transparency disclosure → INFO (Article 50).

    Limited-risk obligation — the operator must inform users they're talking
    to AI. Tagged INFO (not WARN) because runtime cost is low and the
    obligation can be met by a one-line system prompt.
    """
    process_name = str(snapshot.get("process_name") or "")
    if not _GENERATIVE_PROCESS_PATTERN.search(process_name):
        # Also fire if classification wizard returned limited_risk
        if _eu_classification_tier(snapshot) != "limited_risk":
            return []
    transparency = snapshot.get("ai_disclosure_enabled", False)
    if _truthy(transparency):
        return []
    return [Advice(
        severity=SEVERITY_INFO,
        field="ai_disclosure_enabled",
        code="EU_AI_ACT_NO_ART50_DISCLOSURE",
        message=(
            f"Generative or chatbot agent ('{process_name}') without explicit "
            f"AI-disclosure flag. EU AI Act Article 50 requires users be "
            f"informed they are interacting with an AI system, and synthetic "
            f"content must be machine-readable as such. Set "
            f"ai_disclosure_enabled=true and add a disclosure line to the "
            f"system prompt."
        ),
        recommended_change={"ai_disclosure_enabled": True},
        evidence={
            "process_name": process_name,
            "tier": _eu_classification_tier(snapshot),
            "ai_disclosure_enabled": transparency,
        },
    )]


# Ordered registry. Tests assert this is the canonical list.
RULES: list[Callable[[dict[str, Any]], list[Advice]]] = [
    r001_financial_tier3,
    r002_transaction_low_risk,
    r003_sacred_unchecked,
    r004_no_compliance_framework,
    r005_low_budget_financial,
    r006_pii_allow_financial,
    r007_eu_no_watermark,
    r008_no_crossbu_consent,
    r009_critical_no_redteam,
    r010_long_retention_pii,
    e001_prohibited_process,
    e002_annex_iii_unclassified,
    e003_high_risk_no_fairness,
    e004_high_risk_no_human_oversight,
    e005_high_risk_no_tracing,
    e006_generative_no_transparency,
]


# ── Public surface ──────────────────────────────────────────────────────

_SEVERITY_RANK = {SEVERITY_BLOCK: 0, SEVERITY_WARN: 1, SEVERITY_INFO: 2}


def analyze_form(
    snapshot: dict[str, Any],
    *,
    ack_codes: Iterable[str] | None = None,
) -> list[Advice]:
    """Run every rule against the snapshot, return a stable-sorted list of
    advice cards (BLOCK first, then WARN, then INFO; rule order within each
    severity).

    ``ack_codes`` lets the operator dismiss a card and not have it re-fire
    on the next debounced call. Codes are exact match (e.g. ``SACRED_OFF:Q14``
    targets one specific missing-control card, not all sacred-off cards).
    """
    ack = set(ack_codes or ())
    raw: list[Advice] = []
    for rule in RULES:
        try:
            raw.extend(rule(snapshot))
        except Exception as exc:  # pragma: no cover — defensive
            # A buggy rule must never break the whole advisor. Surface as
            # an INFO card so we notice in the UI without blocking the form.
            raw.append(Advice(
                severity=SEVERITY_INFO,
                field="_advisor",
                code=f"RULE_ERROR:{rule.__name__}",
                message=f"Q's onboarding advisor hit an internal error: {exc}",
                recommended_change={},
                evidence={"rule": rule.__name__, "error": str(exc)},
            ))
    filtered = [a for a in raw if a.get("code") not in ack]
    filtered.sort(key=lambda a: (_SEVERITY_RANK.get(a.get("severity", ""), 9),))
    return filtered


def has_blocking_advice(advice_list: Iterable[Advice]) -> bool:
    """True if any advice is BLOCK severity. Used by the endpoint to decide
    whether to write an audit row."""
    return any(a.get("severity") == SEVERITY_BLOCK for a in advice_list)
