"""Auto-pause policy for Mythos rogue-detector alerts (v60.28).

Until now every rogue-detector alert was advisory: the scanner wrote a
``MascotAlert`` with a "Pause" button and waited for a human. The only
automatic pause path was the hourly CVE-advisory match in
``cyber_threat_impact`` (``ACP_THREAT_AUTO_PAUSE``).

This module turns the clearly-rogue, CRITICAL alerts into an automatic
pause of the offending agent, behind a flag, through the same pause-gate
the SDK honours since acp-sdk 0.7.2 (heartbeat → 423 Locked → every
governed tool call raises ACP-150 until an operator unpauses).

Policy (all env, read per tick so a flag flip needs no redeploy):

    ACP_ROGUE_AUTO_PAUSE           "1" to enable. Default "0": advisory only.
    ACP_ROGUE_AUTO_PAUSE_TYPES     comma list of eligible issue_types.
                                   Default: DEFAULT_AUTO_PAUSE_TYPES.
    ACP_ROGUE_AUTO_PAUSE_SEVERITY  minimum severity. Default "CRITICAL".
    ACP_ROGUE_AUTO_PAUSE_INFRA     "1" (default) pauses on ``infra_attack`` (Q37
                                   blocks) even when the global flag is off — an
                                   agent reaching for cloud credentials is the one
                                   verdict where waiting for a human is wrong
                                   (plan Step 2). "0" makes Q37 advisory too.

Rules the policy keeps regardless of config:

* only alerts that name an ``agent_id`` can pause anything — platform-level
  alerts (audit chain break, scheduler lag, license) never do;
* one pause per agent per tick, and an already-paused agent is left alone
  (``pause_agent`` returns False, so an operator's pause reason survives);
* every pause writes a ``ROGUE_AUTO_PAUSE`` audit row naming the detector,
  the alert and the unpause endpoint, so the regulator trail is complete.

Pure functions (``select_auto_pause``) are separated from the DB write
(``apply_auto_pause``) so the policy is unit-testable without a scanner.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger("acp.rogue_auto_pause")

#: Detectors whose CRITICAL verdict means "this agent is misbehaving" rather
#: than "the platform / an operator / a vendor needs attention". Pausing the
#: agent is the right first response for exactly these.
DEFAULT_AUTO_PAUSE_TYPES: tuple[str, ...] = (
    "infra_attack",                     # Q37 block: metadata / internal host / outbound attack
    "budget_runaway",                   # spending ≥ 4× its budget
    "control_spike",                    # a control firing ≥ 5× its baseline
    "tier_escalated",                   # acting above its autonomy tier
    "undeclared_subagent",              # spawning agents nobody registered
    "memory_retention_breach",          # Q31: holding data past retention
    "supply_chain_compromise_suspect",  # running a package flagged as compromised
)

_SEVERITY_RANK = {"INFO": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


_ON = {"1", "true", "yes", "on"}

#: Issue types that pause even when the global flag is off (see INFRA flag).
INFRA_TYPES: frozenset[str] = frozenset({"infra_attack"})


def is_enabled() -> bool:
    """Global flag: every eligible CRITICAL verdict pauses."""
    return os.environ.get("ACP_ROGUE_AUTO_PAUSE", "").strip().lower() in _ON


def infra_pause_enabled() -> bool:
    """Q37-only flag, on by default."""
    return os.environ.get("ACP_ROGUE_AUTO_PAUSE_INFRA", "1").strip().lower() in _ON


def active_types() -> frozenset[str]:
    """Issue types the policy will pause on right now — empty means advisory only."""
    if is_enabled():
        return eligible_types() | (INFRA_TYPES if infra_pause_enabled() else frozenset())
    return INFRA_TYPES if infra_pause_enabled() else frozenset()


def eligible_types() -> frozenset[str]:
    raw = os.environ.get("ACP_ROGUE_AUTO_PAUSE_TYPES", "").strip()
    if not raw:
        return frozenset(DEFAULT_AUTO_PAUSE_TYPES)
    return frozenset(t.strip() for t in raw.split(",") if t.strip())


def min_severity() -> str:
    sev = os.environ.get("ACP_ROGUE_AUTO_PAUSE_SEVERITY", "CRITICAL").strip().upper()
    return sev if sev in _SEVERITY_RANK else "CRITICAL"


def select_auto_pause(
    alerts: list[dict[str, Any]],
    *,
    types: frozenset[str] | None = None,
    severity: str | None = None,
) -> list[dict[str, Any]]:
    """Return the alerts that qualify for an automatic pause, one per agent.

    Pure: no env reads unless ``types`` / ``severity`` are omitted, no DB.
    Order is preserved; the first qualifying alert per agent wins. With no
    explicit ``types`` the set comes from ``active_types()`` — empty when
    both flags are off, so the policy is a no-op then.
    """
    types = active_types() if types is None else types
    floor = _SEVERITY_RANK[min_severity() if severity is None else severity.upper()]
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    for a in alerts:
        agent_id = a.get("agent_id")
        if not agent_id or agent_id in seen:
            continue
        if a.get("issue_type") not in types:
            continue
        if _SEVERITY_RANK.get(str(a.get("severity", "INFO")).upper(), 0) < floor:
            continue
        seen.add(agent_id)
        chosen.append(a)
    return chosen


def apply_auto_pause(session: Session, alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pause every agent named by ``select_auto_pause(alerts)``.

    Returns the alerts that actually caused a pause (already-paused and
    unknown agents are skipped). Commits once if anything was paused.
    Honours ``active_types()``: with both flags off nothing is selected.
    """
    from cyber_threat_impact import pause_agent
    from db import AgentModel, AuditModel

    paused: list[dict[str, Any]] = []
    for alert in select_auto_pause(alerts):
        agent_id = alert["agent_id"]
        issue_type = alert.get("issue_type", "unknown")
        title = (alert.get("title") or issue_type)[:200]
        if not pause_agent(
            session, agent_id,
            advisory_id=f"rogue:{issue_type}",
            match_reason=title,
            paused_by="system:rogue_detector",
        ):
            continue
        agent = session.query(AgentModel).filter(AgentModel.id == agent_id).first()
        session.add(AuditModel(
            agent_id=agent_id,
            tool_name="ROGUE_AUTO_PAUSE",
            bu=str(getattr(agent, "bu", "") or "")[:64],
            user_role="system",
            allowed=False,
            reason=f"AUTO-PAUSED on {alert.get('severity')} {issue_type}: {title}"[:2000],
            query_text=(
                f"signature={alert.get('signature', '')}; "
                f"{'ACP_ROGUE_AUTO_PAUSE=1' if is_enabled() else 'ACP_ROGUE_AUTO_PAUSE_INFRA=1'}"
            )[:2000],
            response_summary=f"agent paused; unpause via /api/agents/{agent_id}/unpause"[:2000],
            args_json=json.dumps(alert.get("context") or {})[:20000],
            span_type="rogue_scan",
        ))
        paused.append(alert)
        logger.warning(
            f"[rogue_auto_pause] paused agent={agent_id} on {alert.get('severity')} "
            f"{issue_type}: {title}"
        )
    if paused:
        session.commit()
    return paused
