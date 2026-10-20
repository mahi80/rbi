"""HITL approval decisions → the audit chain (roadmap AEGIS Phase 0.2).

Until now ``POST /api/approvals/{id}/approve`` and ``/reject`` tried
``agent_store.log_audit(...)`` behind a ``hasattr`` guard — that function
does not exist, so **no human approval decision ever reached the audit
log**. A regulator reading the chain could see an agent asked for approval
and that the action ran, but not who said yes, when, or why.

``record_decision`` writes one ``AuditModel`` row per decision
(``tool_name`` = ``HITL_APPROVAL_GRANTED`` / ``HITL_APPROVAL_REJECTED``)
carrying the decider, their role, the rationale and the approval's own
context (agent, action, tier, args), using the same shape as the
operator-unpause row (``THREAT_IMPACT_UNPAUSE``).

Rationale is recorded verbatim; ``"(none provided)"`` when empty so the
absence is itself visible in the chain.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from db import AuditModel

logger = logging.getLogger(__name__)

TOOL_GRANTED = "HITL_APPROVAL_GRANTED"
TOOL_REJECTED = "HITL_APPROVAL_REJECTED"
SPAN_TYPE = "hitl_approval"

_RATIONALE_MAX = 500


def clean_rationale(raw: Any) -> str:
    return str(raw or "").strip()[:_RATIONALE_MAX]


def record_decision(
    session,
    approval: Any,
    *,
    decision: str,
    decided_by: str,
    role: str = "",
    rationale: str = "",
) -> AuditModel:
    """Append the audit row for an approve/reject decision and return it.

    ``approval`` is the ``ApprovalModel`` row (already updated by the
    caller). The caller commits.
    """
    decision = decision.lower()
    if decision not in ("approved", "rejected"):
        raise ValueError(f"decision must be approved|rejected, got {decision!r}")
    granted = decision == "approved"
    rationale = clean_rationale(rationale)
    try:
        args = json.loads(getattr(approval, "args_json", "") or "{}")
    except Exception:  # noqa: BLE001 — never let a bad args blob block the audit row
        args = {"_unparsed": str(getattr(approval, "args_json", ""))[:500]}

    row = AuditModel(
        agent_id=str(getattr(approval, "agent_id", "") or "")[:64] or None,
        tool_name=TOOL_GRANTED if granted else TOOL_REJECTED,
        bu=str(getattr(approval, "bu", "") or "")[:64],
        user_role=str(role or "")[:32],
        allowed=granted,
        reason=(
            f"HITL {'approved' if granted else 'rejected'} by {decided_by}; "
            f"rationale: {rationale or '(none provided)'}"
        )[:2000],
        query_text=str(decided_by)[:2000],
        response_summary=(
            f"{getattr(approval, 'action', '')} | agent={getattr(approval, 'agent_name', '')} "
            f"| tier={getattr(approval, 'tier', '')} | approval={getattr(approval, 'id', '')}"
        )[:2000],
        args_json=json.dumps({
            "approval_id": getattr(approval, "id", ""),
            "decision": decision,
            "decided_by": decided_by,
            "role": role,
            "rationale": rationale,
            "agent_name": getattr(approval, "agent_name", ""),
            "action": getattr(approval, "action", ""),
            "tier": getattr(approval, "tier", ""),
            "args": args,
        }, default=str),
        span_type=SPAN_TYPE,
    )
    session.add(row)
    logger.info(
        "[hitl] %s %s by %s (%s) rationale=%s",
        getattr(approval, "id", "?"), decision, decided_by, role or "-", bool(rationale),
    )
    return row
