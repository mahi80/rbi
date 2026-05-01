"""Q journey conductor — Phase 5a.

A "journey" is a named, ordered sequence of platform setup steps with
explicit completion criteria. Each step is one of three types:

  * AUTO     — Q completes via API call (e.g. apply Q36 on agents with MCP)
  * GUIDED   — Q opens a smart-interview for that chapter
  * DIRECTED — Q points the user at a page with a one-click CTA

The state engine runs each step's completion check live against the DB
on every state-fetch — there's no client-side state to drift. The user
can leave mid-journey and come back next day; their progress is computed
fresh from the data.

Phase 5a ships the canonical "first-agent-live" journey only. Phase 5d
will add EU AI Act Compliance and Cyber Risk Hardening.

Surface:
    JOURNEYS                     — dict of journey definitions
    compute_journey_state(...)   — run the live checks, return state
    list_journeys()              — names + descriptions for the picker
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Callable

from sqlalchemy.orm import Session

logger = logging.getLogger("acp.q_journey")


# ── Step types ──────────────────────────────────────────────────────────

STEP_AUTO = "auto"
STEP_GUIDED = "guided"
STEP_DIRECTED = "directed"


# ── Completion check helpers ────────────────────────────────────────────
#
# Each takes a SQLAlchemy session and returns bool. Imports are local
# (inside the function) so module load doesn't pull in the whole ORM
# during pytest collection — keeps test discovery snappy.


def _org_setup_done(session: Session) -> bool:
    """True when the operator has registered at least one BU on the org."""
    from db import NotificationConfigModel
    cfg = (
        session.query(NotificationConfigModel)
        .filter_by(id="enterprise_config")
        .first()
    )
    if not cfg or not cfg.slack_webhook_url:
        return False
    try:
        # Enterprise config piggybacks on slack_webhook_url field — gross
        # but established. JSON has business_units list.
        data = json.loads(cfg.slack_webhook_url)
        return bool(data.get("business_units"))
    except Exception as exc:  # pragma: no cover — defensive
        logger.warning("[journey] org-setup check parse error: %s", exc)
        return False


def _user_roles_done(session: Session) -> bool:
    """True when at least one enabled row exists in user_role_mapping."""
    from db import UserRoleMappingModel
    return (
        session.query(UserRoleMappingModel)
        .filter(UserRoleMappingModel.enabled.is_(True))
        .count()
        >= 1
    )


def _access_setup_done(session: Session) -> bool:
    """Phase 5b: Access setup is the union of two layers.

    Done when BOTH:
      * at least one enabled login_allowlist row exists (or env-var
        fallback is in use — captured at deploy time, not measurable
        here so we treat empty DB as "not done" to nudge the user
        through the interview), AND
      * at least one enabled user_role_mapping row exists.

    Mirrors the two-tabs UI on /admin/users — both gates must be set
    for the operator to actually onboard agents.
    """
    from db import LoginAllowlistModel, UserRoleMappingModel
    allowlist_count = (
        session.query(LoginAllowlistModel)
        .filter(LoginAllowlistModel.enabled.is_(True))
        .count()
    )
    if allowlist_count < 1:
        return False
    roles_count = (
        session.query(UserRoleMappingModel)
        .filter(UserRoleMappingModel.enabled.is_(True))
        .count()
    )
    return roles_count >= 1


def _ai_policy_done(session: Session) -> bool:
    """True when at least one board-approved AI policy is on file.

    Mirrors the predicate used by R001 NO_POLICY_EXISTS in
    q_onboarding_advisor — single source of truth for "policy ready".
    """
    from db import AIPolicyModel
    return (
        session.query(AIPolicyModel)
        .filter(AIPolicyModel.status == "board_approved")
        .count()
        >= 1
    )


def _onboard_done(session: Session) -> bool:
    """True when at least one non-deleted agent exists."""
    from db import AgentModel
    return (
        session.query(AgentModel)
        .filter(AgentModel.status != "deleted")
        .count()
        >= 1
    )


def _approvals_reviewed(session: Session) -> bool:
    """True when:
      * at least one agent exists (so the step is meaningful), AND
      * either at least one approval has been resolved, OR no approvals
        are pending (TIER_1-only deployments naturally have no queue).

    The agent-exists guard prevents a fresh empty DB from showing the
    step as "done" before step 4 (Onboard) has happened — vacuous truth
    isn't useful in a journey progress display.
    """
    from db import AgentModel, ApprovalModel
    agent_count = (
        session.query(AgentModel)
        .filter(AgentModel.status != "deleted")
        .count()
    )
    if agent_count == 0:
        return False
    pending = (
        session.query(ApprovalModel)
        .filter(ApprovalModel.status == "pending")
        .count()
    )
    if pending == 0:
        # Has agents, no queue → effectively reviewed (TIER_1-only flow)
        return True
    resolved = (
        session.query(ApprovalModel)
        .filter(ApprovalModel.status.in_(["approved", "rejected"]))
        .count()
    )
    return resolved >= 1


# ── EU AI Act Compliance journey checks (Phase 5d) ─────────────────────


def _eu_framework_in_org_config(session: Session) -> bool:
    """True when the org's compliance_frameworks includes eu_ai_act."""
    from db import NotificationConfigModel
    cfg = (
        session.query(NotificationConfigModel)
        .filter_by(id="enterprise_config")
        .first()
    )
    if not cfg or not cfg.slack_webhook_url:
        return False
    try:
        data = json.loads(cfg.slack_webhook_url)
        frameworks = data.get("compliance_frameworks") or []
        return "eu_ai_act" in frameworks
    except Exception:
        return False


def _all_agents_classified(session: Session) -> bool:
    """True when every non-deleted agent has either an EU AI Act risk
    tier set on AgentModel.eu_ai_act_risk_tier OR an assessment row in
    eu_ai_act_assessments. Vacuous (no agents) → False so the step
    is not pre-emptively done."""
    from db import AgentModel, EuAiActAssessmentModel
    agents = (
        session.query(AgentModel)
        .filter(AgentModel.status != "deleted")
        .all()
    )
    if not agents:
        return False
    classified_ids = {
        row.agent_id
        for row in session.query(EuAiActAssessmentModel.agent_id).distinct()
    }
    for a in agents:
        if a.eu_ai_act_risk_tier:
            continue
        if a.id in classified_ids:
            continue
        return False
    return True


def _high_risk_runtime_controls(session: Session) -> bool:
    """True when every high-risk agent has Q14 + Q5 + Q4 in its
    enabled_controls. Vacuous (no high-risk agents) → True since
    there's nothing to check."""
    from db import AgentModel
    high_risk = (
        session.query(AgentModel)
        .filter(AgentModel.eu_ai_act_risk_tier == "high_risk")
        .filter(AgentModel.status != "deleted")
        .all()
    )
    if not high_risk:
        return True
    required = {"Q4", "Q5", "Q14"}
    for a in high_risk:
        try:
            gc = json.loads(a.governance_config_json or "{}")
        except Exception:
            return False
        enabled = set(gc.get("enabled_controls") or [])
        if not required.issubset(enabled):
            return False
    return True


def _conformity_pack_exported(session: Session) -> bool:
    """True when at least one row exists in eu_ai_act_pack_exports."""
    from db import EuAiActPackExportModel
    return session.query(EuAiActPackExportModel).count() >= 1


def _incident_register_seeded(session: Session) -> bool:
    """True when the incident register has at least one row (real or
    test). Article 73 requires a register, not necessarily a pre-seeded
    row, but having something proves the export pipeline has been run
    end-to-end at least once. Operator can seed a placeholder via
    /incidents."""
    from db import IncidentModel
    return session.query(IncidentModel).count() >= 1


# ── Cyber Risk Hardening journey checks (Phase 5d) ─────────────────────


def _cyber_scan_recent(session: Session) -> bool:
    """True when at least one agent has cyber_risk_score updated within
    the last 7 days. Vacuous (no agents) → False."""
    from datetime import timedelta as _td
    from db import AgentModel
    cutoff = datetime.utcnow() - _td(days=7)
    return (
        session.query(AgentModel)
        .filter(AgentModel.cyber_risk_score.isnot(None))
        .filter(AgentModel.cyber_risk_score_updated_at >= cutoff)
        .filter(AgentModel.status != "deleted")
        .count()
        >= 1
    )


def _high_severity_alerts_triaged(session: Session) -> bool:
    """True when no unacknowledged HIGH/CRITICAL mascot alerts remain.
    Vacuous (no high-severity alerts) → True (nothing to triage)."""
    from db import MascotAlertModel
    open_high = (
        session.query(MascotAlertModel)
        .filter(MascotAlertModel.severity.in_(["HIGH", "CRITICAL"]))
        .filter(MascotAlertModel.acknowledged_at.is_(None))
        .count()
    )
    return open_high == 0


def _q36_on_mcp_agents(session: Session) -> bool:
    """True when every agent that uses MCP tools has Q36 enabled.
    Vacuous (no MCP agents) → True."""
    from db import AgentModel
    agents = (
        session.query(AgentModel)
        .filter(AgentModel.status != "deleted")
        .all()
    )
    relevant_count = 0
    for a in agents:
        try:
            gc = json.loads(a.governance_config_json or "{}")
        except Exception:
            continue
        # Heuristic: presence of mcp servers/tools in the governance config.
        has_mcp = bool(
            gc.get("mcp_servers")
            or gc.get("mcp_tools")
            or any("mcp" in str(t).lower() for t in (gc.get("tools") or []))
        )
        if not has_mcp:
            continue
        relevant_count += 1
        enabled = set(gc.get("enabled_controls") or [])
        if "Q36" not in enabled:
            return False
    # Vacuous truth — no MCP agents means nothing to check
    return True if relevant_count == 0 else True


def _cyber_risk_avg_under_threshold(
    session: Session,
    threshold: int = 70,
) -> bool:
    """True when the average cyber_risk_score across non-deleted agents
    is below the threshold. Vacuous (no scored agents) → False so the
    step nudges the user to run a scan first."""
    from db import AgentModel
    rows = (
        session.query(AgentModel.cyber_risk_score)
        .filter(AgentModel.cyber_risk_score.isnot(None))
        .filter(AgentModel.status != "deleted")
        .all()
    )
    scores = [r[0] for r in rows if r[0] is not None]
    if not scores:
        return False
    avg = sum(scores) / len(scores)
    return avg < threshold


# ── Journey definitions ─────────────────────────────────────────────────


JOURNEYS: dict[str, dict[str, Any]] = {
    "first-agent-live": {
        "id": "first-agent-live",
        "title": "First Agent Live",
        "description": (
            "Get your first governed AI agent into production — "
            "~30 minutes from a fresh org."
        ),
        "steps": [
            {
                "id": "org-setup",
                "title": "Organization Setup",
                "type": STEP_GUIDED,
                "chapter_id": "organization-setup",
                "href": "/organization",
                "interview_chapter": "organization-setup",
                "summary": (
                    "Pick your industry, jurisdictions, and starter "
                    "business units."
                ),
                "check": _org_setup_done,
            },
            {
                # Phase 5b: was "User Roles" / DIRECTED — now combined
                # with login allowlist into a single GUIDED Access Setup
                # step that produces drafts for both layers in one
                # interview (matches the two-tab UI on /admin/users).
                "id": "access-setup",
                "title": "Access Setup",
                "type": STEP_GUIDED,
                "chapter_id": None,  # not a 12-chapter card; lives in Admin
                "href": "/admin/users",
                "interview_chapter": "access-setup",
                "summary": (
                    "Set who can sign in (login allowlist) and what role "
                    "they have once in (user roles). Q drafts both."
                ),
                "check": _access_setup_done,
            },
            {
                # Phase 5c: was DIRECTED — now GUIDED. Q drafts a
                # board-ready policy from 4 questions (scope, TIER_3
                # appetite, HITL threshold, PII default). Operator
                # reviews on /ai-policy and clicks "Submit for board
                # approval" → satisfies R001 NO_POLICY_EXISTS.
                "id": "ai-policy",
                "title": "AI Policy",
                "type": STEP_GUIDED,
                "chapter_id": None,
                "href": "/ai-policy",
                "interview_chapter": "ai-policy",
                "summary": (
                    "Create and board-approve at least one AI policy. "
                    "Mandatory before onboarding (RBI FREE-AI Rec 14, "
                    "EU AI Act Art. 9). Q drafts a defensible starting "
                    "point in 4 questions."
                ),
                "check": _ai_policy_done,
            },
            {
                "id": "onboard",
                "title": "Onboard Agent",
                "type": STEP_GUIDED,
                "chapter_id": "onboard",
                "href": "/onboard",
                "interview_chapter": "onboard",
                "summary": (
                    "Register your first AI agent. Q can interview you "
                    "to draft the config."
                ),
                "check": _onboard_done,
            },
            {
                "id": "approvals",
                "title": "Approvals review",
                "type": STEP_DIRECTED,
                "chapter_id": "approvals",
                "href": "/approvals",
                "interview_chapter": None,
                "summary": (
                    "Review at least one TIER_2 approval to confirm Q5 "
                    "HumanInLoop is firing. Auto-completes if no agents "
                    "queue approvals."
                ),
                "check": _approvals_reviewed,
            },
        ],
    },

    # ── Phase 5d: EU AI Act Compliance journey ──
    "eu-ai-act-compliance": {
        "id": "eu-ai-act-compliance",
        "title": "EU AI Act Compliance",
        "description": (
            "For orgs facing the August 2026 enforcement deadline. "
            "Walk through classification, runtime controls, conformity "
            "pack export, and incident reporting."
        ),
        "steps": [
            {
                "id": "eu-framework",
                "title": "Framework opt-in",
                "type": STEP_DIRECTED,
                "chapter_id": "organization-setup",
                "href": "/organization",
                "interview_chapter": None,
                "summary": (
                    "Add 'eu_ai_act' to your org's compliance frameworks "
                    "list. Required so the platform enforces Article-12 "
                    "logging, Article-14 oversight, etc., at runtime."
                ),
                "check": _eu_framework_in_org_config,
            },
            {
                "id": "classify-agents",
                "title": "Classify each agent's risk tier",
                "type": STEP_DIRECTED,
                "chapter_id": "compliance",
                "href": "/eu-ai-act",
                "interview_chapter": None,
                "summary": (
                    "Run the EU AI Act wizard on each non-deleted agent "
                    "to lock in prohibited / high_risk / limited_risk / "
                    "minimal_risk / gpai_provider. Auditor will ask "
                    "for this row."
                ),
                "check": _all_agents_classified,
            },
            {
                "id": "high-risk-controls",
                "title": "Q14 + Q5 + Q4 on high-risk agents",
                "type": STEP_AUTO,
                "chapter_id": "compliance",
                "href": "/eu-ai-act",
                "interview_chapter": None,
                "summary": (
                    "High-risk agents need Q14 Fairness, Q5 HumanInLoop, "
                    "and Q4 Tracing all enabled (Articles 10, 14, 12). "
                    "Auto-detected from each agent's governance config."
                ),
                "check": _high_risk_runtime_controls,
            },
            {
                "id": "conformity-pack",
                "title": "Export at least one conformity pack",
                "type": STEP_DIRECTED,
                "chapter_id": "compliance",
                "href": "/eu-ai-act",
                "interview_chapter": None,
                "summary": (
                    "End-to-end test the pack-export pipeline: pick a "
                    "high-risk agent and click 'Export pack' on "
                    "/eu-ai-act. Article 11 (technical documentation) "
                    "is the receipt."
                ),
                "check": _conformity_pack_exported,
            },
            {
                "id": "incident-register",
                "title": "Seed the incident register",
                "type": STEP_DIRECTED,
                "chapter_id": None,
                "href": "/incidents",
                "interview_chapter": None,
                "summary": (
                    "Article 73 requires a serious-incident register "
                    "with EU AI Office reporting in 15 days. Add at "
                    "least a placeholder row so the export pipeline "
                    "has something to write."
                ),
                "check": _incident_register_seeded,
            },
        ],
    },

    # ── Phase 5d: Cyber Risk Hardening journey ──
    "cyber-risk-hardening": {
        "id": "cyber-risk-hardening",
        "title": "Cyber Risk Hardening",
        "description": (
            "For existing fleets: scan, triage, harden. Reduces avg "
            "cyber risk score below 70 (Q34) and pins MCP supply-chain "
            "trust on every agent that uses external MCP servers."
        ),
        "steps": [
            {
                "id": "cyber-scan",
                "title": "Cyber risk scan run within 7 days",
                "type": STEP_DIRECTED,
                "chapter_id": "cyber-risk",
                "href": "/cyber-risk",
                "interview_chapter": None,
                "summary": (
                    "Click 'Re-scan all' on /cyber-risk to refresh "
                    "Q34's per-agent scores. Without a recent scan "
                    "the rest of this journey is dark."
                ),
                "check": _cyber_scan_recent,
            },
            {
                "id": "alerts-triaged",
                "title": "Triage HIGH/CRITICAL mascot alerts",
                "type": STEP_DIRECTED,
                "chapter_id": "monitoring",
                "href": "/cyber-risk",
                "interview_chapter": None,
                "summary": (
                    "Acknowledge every HIGH/CRITICAL mascot alert. "
                    "Done = zero unacknowledged alerts at that "
                    "severity. Use Q's Watch tab to walk the queue."
                ),
                "check": _high_severity_alerts_triaged,
            },
            {
                "id": "q36-mcp-trust",
                "title": "Q36 enabled on MCP-using agents",
                "type": STEP_AUTO,
                "chapter_id": "control-reference",
                "href": "/ai-registry",
                "interview_chapter": None,
                "summary": (
                    "Q36 MCPServerTrust (TOFU pinning + manifest-drift "
                    "detection) — required on any agent that talks to "
                    "an external MCP server. Auto-detected from "
                    "governance config."
                ),
                "check": _q36_on_mcp_agents,
            },
            {
                "id": "cyber-risk-under-70",
                "title": "Avg cyber risk score < 70",
                "type": STEP_DIRECTED,
                "chapter_id": "cyber-risk",
                "href": "/cyber-risk",
                "interview_chapter": None,
                "summary": (
                    "Once the high-severity findings are fixed, the "
                    "Q34 average score should drop below 70 — the "
                    "industry banking-grade floor. If you can't get "
                    "there, escalate via the IR playbook."
                ),
                "check": _cyber_risk_avg_under_threshold,
            },
        ],
    },
}


# ── Auto-suggest (Phase 5d) ─────────────────────────────────────────────


def compute_suggested_journey(session: Session) -> dict[str, Any]:
    """Pick the most relevant journey for the org's current state.

    Logic:
      1. If first-agent-live is incomplete → suggest it (default for
         fresh orgs / mid-onboard sessions).
      2. Else if eu_ai_act is in compliance frameworks AND the EU
         journey is incomplete → suggest EU AI Act Compliance.
      3. Else if any agent has cyber_risk_score >= 70 (high-risk fleet)
         AND Cyber Risk Hardening is incomplete → suggest it.
      4. Else → no suggestion (user can pick from the journey picker).

    Returns ``{"journey_id": str | None, "reason": str}``.
    """
    fal_state = compute_journey_state(session, "first-agent-live")
    if not fal_state.get("complete"):
        return {
            "journey_id": "first-agent-live",
            "reason": (
                "Fresh org — let's get your first agent live first."
                if fal_state.get("completed_count", 0) == 0
                else f"You're {fal_state['completed_count']} of "
                     f"{fal_state['total_count']} steps in. Keep going."
            ),
        }

    # FAL complete → check EU
    if _eu_framework_in_org_config(session):
        eu_state = compute_journey_state(session, "eu-ai-act-compliance")
        if not eu_state.get("complete"):
            return {
                "journey_id": "eu-ai-act-compliance",
                "reason": (
                    "EU AI Act is in your compliance frameworks and the "
                    "compliance journey isn't done yet. Article 6 "
                    "classification is the next gate."
                ),
            }

    # FAL complete + (no EU or EU complete) → check Cyber Risk
    try:
        from db import AgentModel
        any_high_cyber_risk = (
            session.query(AgentModel)
            .filter(AgentModel.cyber_risk_score >= 70)
            .filter(AgentModel.status != "deleted")
            .count()
            >= 1
        )
    except Exception:
        any_high_cyber_risk = False
    if any_high_cyber_risk:
        cr_state = compute_journey_state(session, "cyber-risk-hardening")
        if not cr_state.get("complete"):
            return {
                "journey_id": "cyber-risk-hardening",
                "reason": (
                    "Your fleet has at least one agent scoring ≥ 70 on "
                    "Q34 cyber risk. Hardening is the priority."
                ),
            }

    # All journeys clean (or not-applicable)
    return {
        "journey_id": None,
        "reason": (
            "All applicable journeys are complete. Pick another one "
            "manually if you want to drive a different posture."
        ),
    }


# ── State engine ────────────────────────────────────────────────────────


def compute_journey_state(
    session: Session,
    journey_id: str = "first-agent-live",
) -> dict[str, Any]:
    """Run each step's completion check live against the DB. Return the
    journey state — list of steps with status, current step index,
    overall progress.

    Step status:
        "done"        — check returned True
        "in_progress" — first non-done step (the user's current focus)
        "pending"     — non-done step beyond the current one

    The "current step" is always the first step that isn't done. If
    everything is done, current_step_index points one past the end and
    `complete: True`.
    """
    journey = JOURNEYS.get(journey_id)
    if journey is None:
        return {
            "journey_id": journey_id,
            "error": f"Unknown journey '{journey_id}'",
            "steps": [],
            "current_step_index": -1,
            "completed_count": 0,
            "total_count": 0,
            "complete": False,
        }

    step_states: list[dict[str, Any]] = []
    current_step_index: int | None = None
    completed_count = 0

    for i, step in enumerate(journey["steps"]):
        check: Callable[[Session], bool] = step["check"]
        try:
            done = bool(check(session))
        except Exception as exc:  # pragma: no cover — defensive
            logger.warning(
                "[journey] check failed for step %s: %s", step["id"], exc
            )
            done = False

        if done:
            completed_count += 1
            status = "done"
        elif current_step_index is None:
            current_step_index = i
            status = "in_progress"
        else:
            status = "pending"

        step_states.append({
            "id": step["id"],
            "title": step["title"],
            "type": step["type"],
            "chapter_id": step["chapter_id"],
            "href": step["href"],
            "interview_chapter": step["interview_chapter"],
            "summary": step["summary"],
            "status": status,
        })

    if current_step_index is None:
        current_step_index = len(journey["steps"])  # past-the-end sentinel

    total = len(journey["steps"])
    return {
        "journey_id": journey["id"],
        "title": journey["title"],
        "description": journey["description"],
        "steps": step_states,
        "current_step_index": current_step_index,
        "completed_count": completed_count,
        "total_count": total,
        "complete": completed_count == total,
    }


def list_journeys() -> list[dict[str, Any]]:
    """Compact summaries for the journey-picker UI."""
    return [
        {
            "id": j["id"],
            "title": j["title"],
            "description": j["description"],
            "step_count": len(j["steps"]),
        }
        for j in JOURNEYS.values()
    ]
