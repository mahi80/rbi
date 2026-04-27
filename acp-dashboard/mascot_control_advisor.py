"""Mascot control advisor — v58.0 (alive Mythos phase 4).

After 30 calm days an agent's stringent registration controls become
governance theatre. This module turns Mythos's continuous observations
into honest, evidence-cited recommendations to relax those controls —
operator-gated, never auto-applied, and *never* relaxing the sacred set.

Surface:
  - ``compute_calm_streak(agent, session)``  → 5-metric dict + ``is_calm``
  - ``build_relaxation_proposals(agent, session)`` → list[proposal dict]
  - ``validate_proposals(agent, proposals)`` → (clean_proposals, rejected)
  - ``_SACRED_CONTROLS`` — never-relaxed canonical Q-numbers
  - ``_FINANCIAL_BU_SUBSTRINGS`` — Q14 sticky for any agent whose BU matches

Mythos vision invariant 4 (no fabrication): every proposal carries an
``evidence`` dict with the actual numbers from the actual data. The
detector that consumes these proposals reproduces those numbers verbatim
in the operator-facing message.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger("acp.mascot_control_advisor")


# ── Sacred set — never-relaxed controls ─────────────────────────────────
#
# Mapped to canonical Q-numbers per control_names.py. The advisor's
# defence in depth: even if a buggy detector proposes one of these,
# ``validate_proposals`` strips it BEFORE the endpoint sees it, and
# the endpoint validates again BEFORE writing to disabled_controls.
#
# The plan's intent (injection defence, output safety, compliance, fairness)
# maps to canonical Q-numbers as follows:
#   Q29 InjectionFirewall     — injection defence
#   Q28 HallucinationGuard    — output safety
#   Q13 ComplianceTracker     — regulatory floor
#   Q14 FairnessChecker       — sticky for any financial-BU agent
#
# Q6 AutonomyGate is sacred *as a relaxation target* (we never propose
# adding Q6 to disabled_controls); the autonomy_tier proposal handles
# the only legitimate relaxation path (TIER_1 → TIER_2, never TIER_3).
# The frontend treats Q6 as ALWAYS-ON and includes it in the form's
# enabled_controls so this sacred check passes; if you ever break that
# wiring, the onboarding form will start blocking with a sacred-Q6 card.
#
# Q25 PIIScanner was previously in this set as the "data-protection floor",
# but Q25 is currently a RESERVED slot in the frontend
# (acp-dashboard/frontend/src/constants/controls.ts RESERVED_CONTROLS) —
# the control class isn't implemented yet, so there's no checkbox an
# operator can toggle. Including it in the sacred set caused the advisor
# to BLOCK every onboarding with "re-enable Q25 to proceed", a hard
# dead-end with no UI affordance. Re-add Q25 here when a real PIIScanner
# control class lands AND the frontend's CONTROL_GROUPS or
# ALWAYS_ON_CONTROLS exposes it. Until then, PII handling is covered
# operationally via Q31 MemoryGovernor + Q8 SecurityGuard.

_SACRED_CONTROLS: frozenset[str] = frozenset({
    "Q6",   # AutonomyGate — autonomy_tier proposal handles this
    "Q13",  # ComplianceTracker — regulatory floor
    "Q28",  # HallucinationGuard — output safety
    "Q29",  # InjectionFirewall — injection defence
})

# Sticky for financial-BU agents only (compliance / regulatory exposure
# means even a year of clean fairness signals shouldn't relax this).
_FINANCIAL_SACRED_CONTROLS: frozenset[str] = frozenset({
    "Q14",  # FairnessChecker
})

_FINANCIAL_BU_SUBSTRINGS: tuple[str, ...] = (
    "loan", "lending", "credit", "finance", "bank", "wealth",
    "investment", "treasury", "underwriting", "insurance",
)


# ── Incident_type → Q-control patterns ──────────────────────────────────
#
# Conservative mapping: only for controls with established patterns. A
# control without an entry here is NEVER proposed for relaxation, since
# we have no way to honestly say "fired 0 times" without the underlying
# signal. Add entries here as the platform's incident vocabulary grows.

_CONTROL_TO_INCIDENT_PATTERNS: dict[str, tuple[str, ...]] = {
    "Q1":  ("LOOP", "MAX_ITER", "DEADMAN"),
    "Q2":  ("POLICY",),
    "Q5":  ("SAGA", "ROLLBACK"),
    "Q7":  ("QUALITY", "ESCALATION"),
    "Q8":  ("SECURITY", "CREDENTIAL"),
    "Q9":  ("DETERMINISM",),
    "Q10": ("DRIFT", "RETRAIN"),
    "Q11": ("COST", "BUDGET"),
    "Q14": ("FAIRNESS", "BIAS"),
    "Q22": ("SLA", "LATENCY", "AVAIL"),
    "Q23": ("REDTEAM", "RED_TEAM"),
    "Q30": ("TOOL_PERM", "TOOL_DENIED"),
    "Q31": ("MEMORY",),
    "Q33": ("RATE_LIMIT",),
}


# ── Tunables ────────────────────────────────────────────────────────────

CALM_STREAK_DAYS: int = 30
MIN_AGENT_AGE_DAYS: int = 30
COST_UTILIZATION_RELAX_THRESHOLD: float = 0.10  # < 10% utilization → propose halve
COOLING_OFF_DAYS: int = 14


# ── Helpers ─────────────────────────────────────────────────────────────

def _is_financial_bu(bu: str | None) -> bool:
    """True when the BU name matches any known financial substring."""
    if not bu:
        return False
    bu_l = bu.lower()
    return any(sub in bu_l for sub in _FINANCIAL_BU_SUBSTRINGS)


def _agent_sacred_set(agent) -> frozenset[str]:
    """The sacred Q-numbers for this agent, including BU-conditional ones."""
    base = set(_SACRED_CONTROLS)
    if _is_financial_bu(getattr(agent, "bu", None)):
        base |= _FINANCIAL_SACRED_CONTROLS
    return frozenset(base)


def _disabled_controls(agent) -> set[str]:
    """The current disabled_controls list (canonicalised) for this agent.

    We never propose adding a control that's already disabled — that
    would be a no-op recommendation."""
    try:
        from control_names import canonicalise_set
        gc = getattr(agent, "governance_config", {}) or {}
        if not isinstance(gc, dict):
            return set()
        disabled = gc.get("disabled_controls") or []
        return canonicalise_set(disabled)
    except Exception:
        return set()


def _agent_age_days(agent, *, now: datetime) -> float:
    """How many days since the agent was created. NULL created_at → 0."""
    created = getattr(agent, "created_at", None)
    if not created:
        return 0.0
    return (now - created).total_seconds() / 86400.0


# ── compute_calm_streak ─────────────────────────────────────────────────

def compute_calm_streak(
    agent,
    session: Session,
    *,
    now: datetime | None = None,
    window_days: int = CALM_STREAK_DAYS,
) -> dict:
    """Five-metric summary of the last ``window_days`` for this agent.

    Returns a dict shaped::

        {
          "agent_id": str, "agent_name": str, "bu": str,
          "window_days": int, "agent_age_days": float,
          "p1_p2_incidents": int,
          "open_threat_detections": int,
          "negative_feedback_alerts": int,
          "max_cyber_risk_score": int | None,
          "override_rate": float,
          "is_calm": bool,
          "reason_not_calm": str | None,
        }

    ``is_calm`` is True only when every signal is quiet AND the agent has
    existed for ≥ ``MIN_AGENT_AGE_DAYS`` (otherwise we can't claim 30
    calm days yet).
    """
    now = now or datetime.utcnow()
    since = now - timedelta(days=window_days)
    age_days = _agent_age_days(agent, now=now)

    out: dict[str, Any] = {
        "agent_id": getattr(agent, "id", None),
        "agent_name": getattr(agent, "name", None),
        "bu": getattr(agent, "bu", None),
        "window_days": window_days,
        "agent_age_days": round(age_days, 2),
        "p1_p2_incidents": 0,
        "open_threat_detections": 0,
        "negative_feedback_alerts": 0,
        "max_cyber_risk_score": None,
        "override_rate": float(getattr(agent, "override_rate", 0.0) or 0.0),
        "is_calm": False,
        "reason_not_calm": None,
    }

    if age_days < MIN_AGENT_AGE_DAYS:
        out["reason_not_calm"] = (
            f"agent only {int(age_days)}d old (need ≥{MIN_AGENT_AGE_DAYS})"
        )
        return out

    # P1/P2 incidents
    try:
        from db import IncidentModel
        n_inc = (
            session.query(IncidentModel.id)
            .filter(IncidentModel.agent_id == agent.id)
            .filter(IncidentModel.severity.in_(("P1", "P2")))
            .filter(IncidentModel.created_at >= since)
            .count()
        )
        out["p1_p2_incidents"] = int(n_inc)
    except Exception as e:  # noqa: BLE001
        logger.debug("calm_streak: incident query failed: %s", e)

    # Open (non-dismissed) threat detections
    try:
        from db import ThreatDetectionModel
        n_det = (
            session.query(ThreatDetectionModel.id)
            .filter(ThreatDetectionModel.agent_id == agent.id)
            .filter(ThreatDetectionModel.status != "dismissed")
            .filter(ThreatDetectionModel.created_at >= since)
            .count()
        )
        out["open_threat_detections"] = int(n_det)
    except Exception as e:  # noqa: BLE001
        logger.debug("calm_streak: threat_detection query failed: %s", e)

    # Operator pause/kill on this agent's mascot alerts
    try:
        from db import MascotAlertFeedbackModel
        n_fb = (
            session.query(MascotAlertFeedbackModel.id)
            .filter(MascotAlertFeedbackModel.agent_id == agent.id)
            .filter(MascotAlertFeedbackModel.event_type.in_(("pause", "kill")))
            .filter(MascotAlertFeedbackModel.created_at >= since)
            .count()
        )
        out["negative_feedback_alerts"] = int(n_fb)
    except Exception as e:  # noqa: BLE001
        logger.debug("calm_streak: feedback query failed: %s", e)

    # Max cyber-risk score in window
    try:
        from sqlalchemy import func
        from db import CyberRiskHistoryModel
        max_score = (
            session.query(func.max(CyberRiskHistoryModel.score))
            .filter(CyberRiskHistoryModel.agent_id == agent.id)
            .filter(CyberRiskHistoryModel.computed_at >= since)
            .scalar()
        )
        out["max_cyber_risk_score"] = (
            int(max_score) if max_score is not None else None
        )
    except Exception as e:  # noqa: BLE001
        logger.debug("calm_streak: cyber_risk query failed: %s", e)

    # Decide is_calm
    if out["p1_p2_incidents"] > 0:
        out["reason_not_calm"] = f"{out['p1_p2_incidents']} P1/P2 incident(s) in window"
    elif out["open_threat_detections"] > 0:
        out["reason_not_calm"] = (
            f"{out['open_threat_detections']} non-dismissed threat detection(s)"
        )
    elif out["negative_feedback_alerts"] > 0:
        out["reason_not_calm"] = (
            f"{out['negative_feedback_alerts']} pause/kill action(s) on mascot alerts"
        )
    elif out["max_cyber_risk_score"] is not None and out["max_cyber_risk_score"] >= 81:
        out["reason_not_calm"] = (
            f"cyber_risk peaked at {out['max_cyber_risk_score']} (CRITICAL band)"
        )
    elif out["override_rate"] > 0.05:
        out["reason_not_calm"] = (
            f"override_rate {out['override_rate']:.1%} exceeds 5% floor"
        )
    else:
        out["is_calm"] = True

    return out


# ── Per-control firing counts ───────────────────────────────────────────

def _control_firing_count(
    session: Session,
    *,
    agent_id: str,
    q_number: str,
    since: datetime,
) -> int | None:
    """Count incidents matching the control's known incident_type patterns.

    Returns ``None`` for controls without a pattern entry — caller MUST
    treat None as "unknown, do not propose" rather than zero. This is
    the no-fabrication invariant in code form."""
    patterns = _CONTROL_TO_INCIDENT_PATTERNS.get(q_number)
    if not patterns:
        return None
    try:
        from sqlalchemy import or_
        from db import IncidentModel
        clauses = [IncidentModel.incident_type.ilike(f"%{p}%") for p in patterns]
        n = (
            session.query(IncidentModel.id)
            .filter(IncidentModel.agent_id == agent_id)
            .filter(IncidentModel.created_at >= since)
            .filter(or_(*clauses))
            .count()
        )
        return int(n)
    except Exception as e:  # noqa: BLE001
        logger.debug("control_firing_count(%s) failed: %s", q_number, e)
        return None


def _agent_active_controls(session: Session, agent) -> set[str]:
    """Canonical Q-numbers currently reporting status='active' for this
    agent (per ControlStatusModel). Excludes controls already in
    disabled_controls so we don't propose what's already off.
    """
    out: set[str] = set()
    try:
        from control_names import canonical_q_number
        from db import ControlStatusModel
        rows = (
            session.query(ControlStatusModel.control_name)
            .filter(ControlStatusModel.agent_id == agent.id)
            .filter(ControlStatusModel.status == "active")
            .distinct()
            .all()
        )
        for (name,) in rows:
            q = canonical_q_number(name)
            if q:
                out.add(q)
    except Exception as e:  # noqa: BLE001
        logger.debug("active_controls query failed: %s", e)
    return out - _disabled_controls(agent)


# ── build_relaxation_proposals ──────────────────────────────────────────

def build_relaxation_proposals(
    agent,
    session: Session,
    *,
    now: datetime | None = None,
    streak: dict | None = None,
) -> list[dict]:
    """Concrete relaxation candidates for this agent. Every proposal
    carries an ``evidence`` dict citing the source numbers.

    Proposal shapes::

        {"control": "Q11", "action": "advisory_mode",
         "evidence": {"firings_30d": 0, "patterns_checked": [...]}}

        {"control": "Q6", "action": "autonomy_tier_downgrade",
         "from": "TIER_1", "to": "TIER_2",
         "evidence": {"override_rate": 0.0, "calm_days": 30}}

        {"control": "Q11", "action": "cost_budget_halve",
         "from": 1.0, "to": 0.5,
         "evidence": {"recent_utilization_pct": 4.2}}

    Returns ``[]`` when the agent isn't calm or no honest proposals exist.
    """
    now = now or datetime.utcnow()
    streak = streak or compute_calm_streak(agent, session, now=now)
    if not streak.get("is_calm"):
        return []

    proposals: list[dict] = []
    sacred = _agent_sacred_set(agent)
    since = now - timedelta(days=CALM_STREAK_DAYS)

    # Per-control advisory_mode proposals
    for q in sorted(_agent_active_controls(session, agent)):
        if q in sacred:
            continue
        firings = _control_firing_count(
            session, agent_id=agent.id, q_number=q, since=since,
        )
        if firings is None:
            # No pattern mapping — silent skip, no fabrication.
            continue
        if firings > 0:
            continue
        proposals.append({
            "control": q,
            "action": "advisory_mode",
            "evidence": {
                "firings_30d": 0,
                "patterns_checked": list(_CONTROL_TO_INCIDENT_PATTERNS.get(q, ())),
                "window_days": CALM_STREAK_DAYS,
            },
        })

    # Autonomy-tier proposal — TIER_1 → TIER_2 only, never TIER_3
    tier = (getattr(agent, "autonomy_tier", "") or "").upper()
    if tier == "TIER_1" and streak["override_rate"] == 0.0:
        proposals.append({
            "control": "Q6",
            "action": "autonomy_tier_downgrade",
            "from": "TIER_1",
            "to": "TIER_2",
            "evidence": {
                "override_rate": streak["override_rate"],
                "calm_days": streak["window_days"],
                "p1_p2_incidents": streak["p1_p2_incidents"],
            },
        })

    # Cost-budget proposal — halve when utilization < 10% sustained
    cost_budget = float(getattr(agent, "cost_budget", 0.0) or 0.0)
    cost_usd = float(getattr(agent, "cost_usd", 0.0) or 0.0)
    if cost_budget > 0:
        utilization = cost_usd / cost_budget
        if utilization < COST_UTILIZATION_RELAX_THRESHOLD:
            new_budget = round(cost_budget / 2.0, 4)
            if new_budget > 0:
                proposals.append({
                    "control": "Q11",
                    "action": "cost_budget_halve",
                    "from": cost_budget,
                    "to": new_budget,
                    "evidence": {
                        "recent_utilization_pct": round(utilization * 100, 2),
                        "cost_budget_usd": cost_budget,
                        "cost_usd": cost_usd,
                        "threshold_pct": COST_UTILIZATION_RELAX_THRESHOLD * 100,
                    },
                })

    return proposals


# ── Sacred-set validator ────────────────────────────────────────────────

def validate_proposals(
    agent,
    proposals: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Strip any proposal that violates the sacred set. Defence in depth
    — even if a buggy detector or a hand-crafted endpoint POST tries to
    relax PII / Compliance / Injection / Hallucination / (financial)
    Fairness, this returns it as ``rejected`` and never as ``clean``.

    Q6 (autonomy) is allowed only as the ``autonomy_tier_downgrade``
    action with target TIER_2; any other Q6 action shape is rejected.
    """
    clean: list[dict] = []
    rejected: list[dict] = []
    sacred = _agent_sacred_set(agent)

    for p in proposals or []:
        q = (p.get("control") or "").upper()
        action = p.get("action") or ""

        if q == "Q6":
            if (
                action == "autonomy_tier_downgrade"
                and (p.get("to") or "").upper() == "TIER_2"
                and (p.get("from") or "").upper() == "TIER_1"
            ):
                clean.append(p)
            else:
                rejected.append({
                    **p,
                    "rejection_reason": "Q6 only relaxable via TIER_1→TIER_2",
                })
            continue

        if q in sacred:
            rejected.append({
                **p,
                "rejection_reason": f"{q} is sacred for this agent",
            })
            continue

        clean.append(p)

    return clean, rejected


__all__ = [
    "_SACRED_CONTROLS",
    "_FINANCIAL_SACRED_CONTROLS",
    "_FINANCIAL_BU_SUBSTRINGS",
    "_CONTROL_TO_INCIDENT_PATTERNS",
    "CALM_STREAK_DAYS",
    "MIN_AGENT_AGE_DAYS",
    "COST_UTILIZATION_RELAX_THRESHOLD",
    "COOLING_OFF_DAYS",
    "compute_calm_streak",
    "build_relaxation_proposals",
    "validate_proposals",
]
