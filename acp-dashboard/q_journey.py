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
