"""License enforcement gate — v60.0 (Part A1 of the Q-as-living-entity plan).

Turns license-invalid from a passive alert into an active platform-level
block. Owns the single source of truth for "what should happen RIGHT NOW
based on the current license state":

    allow      → agents run as normal, onboarding allowed
    warn       → agents run; onboarding allowed; UI banner only
    block      → existing agents continue (already-running heartbeats),
                 new onboarding refused, dashboard shows full-screen modal
    kill_grace → existing agents kept alive but heartbeat handler returns
                 423 with `gate=kill_grace` reason (SDK is expected to
                 stop calling the LLM); 24 h grace before kill
    kill       → past kill_grace deadline; heartbeat returns 423; new
                 onboarding refused; only operator action can clear the gate

State machine (driven by license_cache + agent_store.count()):

    valid + ≥ 30 days remaining        → allow
    valid + 4-30 days remaining        → warn
    valid + 1-3 days remaining         → block (last-mile renewal nudge)
    valid + EMBEDDED-PRO + ≥ 95% seats → block
    valid + EMBEDDED-PRO + ≥ 100% seats → block (cap reached)
    invalid                            → kill_grace; if `kill_grace_started_at`
                                          aged > 24 h → kill

State transitions emit an audit row (`tool_name='license_gate.transition'`)
so the regulator-facing paper trail captures who/when/why on every
gate change.

The gate is read by:
  - heartbeat handler (return 423 when state ∈ {block, kill_grace, kill})
  - onboarding endpoint (refuse new registrations when state ∈ {block, kill_grace, kill})
  - frontend (LicenseGate.tsx modal renders when state ∈ {block, kill_grace, kill})
  - Q chat (when operator asks "why aren't agents running", Q reads gate state)

Stored in `platform_settings.license_gate_state` as JSON:
  {"state": "block", "reason": "...", "kill_grace_started_at": "ISO" | null,
   "computed_at": "ISO", "days_remaining": int, "agents_used": int,
   "agents_remaining": int}
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

logger = logging.getLogger("acp.license_gate")


# ── Public types ────────────────────────────────────────────────────────

GateState = Literal["allow", "warn", "block", "kill_grace", "kill"]

_PLATFORM_KEY = "license_gate_state"

# How long after going invalid before existing agents are killed.
# 24 h gives operator a full business day to renew before agents stop.
_KILL_GRACE_HOURS = 24


@dataclass(frozen=True)
class GateDecision:
    """Pure-data verdict for a single gate evaluation."""
    state: GateState
    reason: str
    days_remaining: int
    agents_used: int
    agents_remaining: int
    kill_grace_started_at: datetime | None = None
    kill_grace_remaining_seconds: int = 0

    def to_dict(self) -> dict:
        return {
            "state": self.state,
            "reason": self.reason,
            "days_remaining": self.days_remaining,
            "agents_used": self.agents_used,
            "agents_remaining": self.agents_remaining,
            "kill_grace_started_at": (
                self.kill_grace_started_at.isoformat()
                if self.kill_grace_started_at else None
            ),
            "kill_grace_remaining_seconds": int(self.kill_grace_remaining_seconds),
        }

    @property
    def allows_onboarding(self) -> bool:
        return self.state in ("allow", "warn")

    @property
    def allows_heartbeat(self) -> bool:
        # `block` keeps already-running agents alive (their existing heartbeats
        # work) — only `kill_grace` and `kill` return 423.
        return self.state in ("allow", "warn", "block")


# ── Pure decision logic (DB-free, easy to test) ─────────────────────────


def decide_gate_state(
    license_info: dict,
    *,
    agents_used: int,
    now: datetime | None = None,
    prior_kill_grace_started_at: datetime | None = None,
) -> GateDecision:
    """Map current license info + agent count → gate decision.

    No I/O. Persistence + audit emission live in `update_gate_state`.

    `prior_kill_grace_started_at` is read from the prior persisted state
    so the kill-grace timer survives restarts and tick boundaries. If
    license is currently invalid AND the grace timer was already started
    AND > 24 h has passed → state becomes `kill`. If the license has
    been renewed (info.valid is True), the grace timer resets.
    """
    now = now or datetime.utcnow()
    valid = bool(license_info.get("valid", False))
    license_id = license_info.get("license_id", "")
    max_agents = int(license_info.get("max_agents", 0) or 0)
    days_remaining = int(license_info.get("days_remaining", 9999) or 9999)
    agents_remaining = max(0, max_agents - agents_used)

    if not valid:
        # Invalid → kill_grace with timer; if timer already aged past
        # _KILL_GRACE_HOURS, escalate to kill.
        grace_started = prior_kill_grace_started_at or now
        elapsed = (now - grace_started).total_seconds()
        grace_total = _KILL_GRACE_HOURS * 3600
        if elapsed >= grace_total:
            return GateDecision(
                state="kill",
                reason=(
                    f"License invalid for {int(elapsed/3600)}h — past the "
                    f"{_KILL_GRACE_HOURS}h grace window. New onboarding refused; "
                    f"existing agents return 423 on heartbeat."
                ),
                days_remaining=days_remaining,
                agents_used=agents_used,
                agents_remaining=agents_remaining,
                kill_grace_started_at=grace_started,
                kill_grace_remaining_seconds=0,
            )
        return GateDecision(
            state="kill_grace",
            reason=(
                f"License invalid {int(elapsed/3600)}h ago. {_KILL_GRACE_HOURS}h "
                f"grace running — renew before {int(grace_total - elapsed)/3600:.1f}h "
                f"or all agents will be killed."
            ),
            days_remaining=days_remaining,
            agents_used=agents_used,
            agents_remaining=agents_remaining,
            kill_grace_started_at=grace_started,
            kill_grace_remaining_seconds=int(grace_total - elapsed),
        )

    # Valid path — gate state derives from days_remaining + seat utilization.
    # Embedded PRO doesn't really expire, but seat-cap still applies.
    is_embedded_pro = license_id == "EMBEDDED-PRO"
    seat_pct = (agents_used / max_agents) * 100 if max_agents else 0

    # Cap-exhausted → block onboarding (existing agents keep running)
    if max_agents > 0 and agents_used >= max_agents:
        return GateDecision(
            state="block",
            reason=(
                f"Agent cap reached: {agents_used}/{max_agents} seats used. "
                f"New onboarding refused. Existing agents unaffected."
            ),
            days_remaining=days_remaining,
            agents_used=agents_used,
            agents_remaining=0,
        )

    # Last-mile expiry (≤ 3 days) → block to force renewal attention
    if not is_embedded_pro and days_remaining <= 3:
        return GateDecision(
            state="block",
            reason=(
                f"License expires in {days_remaining} day(s). New onboarding "
                f"refused until renewal — existing agents continue running. "
                f"After expiry, the gate moves to kill_grace + 24h."
            ),
            days_remaining=days_remaining,
            agents_used=agents_used,
            agents_remaining=agents_remaining,
        )

    # Approaching cap (Embedded PRO at ≥ 95% utilization) → block to
    # prevent the next onboarding from silently failing
    if is_embedded_pro and max_agents > 0 and seat_pct >= 95:
        return GateDecision(
            state="block",
            reason=(
                f"Embedded PRO at {seat_pct:.0f}% utilization "
                f"({agents_used}/{max_agents}). New onboarding refused; "
                f"upgrade or retire unused agents from /agents."
            ),
            days_remaining=days_remaining,
            agents_used=agents_used,
            agents_remaining=agents_remaining,
        )

    # Warn (4-30 days remaining OR ≥ 80% seats)
    if (not is_embedded_pro and days_remaining <= 30) or seat_pct >= 80:
        return GateDecision(
            state="warn",
            reason=(
                f"Heads-up: {days_remaining} day(s) remaining and "
                f"{seat_pct:.0f}% seats used. Onboarding still allowed."
            ),
            days_remaining=days_remaining,
            agents_used=agents_used,
            agents_remaining=agents_remaining,
        )

    # All clear
    return GateDecision(
        state="allow",
        reason="",
        days_remaining=days_remaining,
        agents_used=agents_used,
        agents_remaining=agents_remaining,
    )


# ── State persistence + audit-row transitions ──────────────────────────


def get_current_gate_state(session) -> dict:
    """Read the current `license_gate_state` row from platform_settings.
    Returns an empty dict if the row doesn't exist yet (cold start).
    Never raises — callers can treat empty as 'allow'.
    """
    try:
        from db import PlatformSetting
        row = (
            session.query(PlatformSetting)
            .filter_by(key=_PLATFORM_KEY)
            .first()
        )
        if not row or not row.value:
            return {}
        return json.loads(row.value)
    except Exception as e:  # noqa: BLE001
        logger.debug("get_current_gate_state failed: %s", e)
        return {}


def _emit_transition_audit(
    session, *, old_state: str, new_state: str, decision: GateDecision,
    actor: str = "license_gate_tick",
) -> None:
    """Write one audit_log row per gate state transition. Critical for
    the regulator paper-trail: every change in enforcement posture is
    captured with old → new + reason + actor."""
    try:
        from db import AuditModel
        row = AuditModel(
            agent_id="",  # platform-level
            tool_name="license_gate.transition",
            bu="",
            user_role=actor,
            allowed=(new_state in ("allow", "warn")),
            reason=(
                f"{old_state} → {new_state}: {decision.reason[:480]}"
            ),
            args_json=json.dumps({
                "old_state": old_state,
                "new_state": new_state,
                **decision.to_dict(),
            }),
            span_type="gate_transition",
            framework="",
            cost_usd=0.0,
            tokens=0,
        )
        session.add(row)
        session.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning("license_gate transition audit failed: %s", e)


def update_gate_state(
    session,
    license_info: dict,
    *,
    agents_used: int,
    now: datetime | None = None,
    actor: str = "license_gate_tick",
) -> GateDecision:
    """Recompute the gate decision and persist it. Called from the
    `license_enforcer_tick` scheduler every 60 s. Reads prior state to
    preserve the kill_grace timer across ticks.

    Returns the new GateDecision. Always writes the row even if state
    didn't change so the `computed_at` timestamp stays fresh — that
    timestamp is what the frontend polls.

    Emits an audit row ONLY on state transitions (not on every tick).
    """
    try:
        from db import PlatformSetting
        now = now or datetime.utcnow()
        prior = get_current_gate_state(session)
        prior_state = prior.get("state", "allow")
        prior_grace_str = prior.get("kill_grace_started_at")
        try:
            prior_grace = (
                datetime.fromisoformat(prior_grace_str)
                if prior_grace_str else None
            )
        except Exception:
            prior_grace = None

        decision = decide_gate_state(
            license_info,
            agents_used=agents_used,
            now=now,
            prior_kill_grace_started_at=prior_grace,
        )

        payload = {
            **decision.to_dict(),
            "computed_at": now.isoformat(),
        }
        existing = (
            session.query(PlatformSetting)
            .filter_by(key=_PLATFORM_KEY)
            .first()
        )
        if existing:
            existing.value = json.dumps(payload)
        else:
            session.add(PlatformSetting(
                key=_PLATFORM_KEY,
                value=json.dumps(payload),
            ))
        session.commit()

        # Emit audit row only when state changed — avoids spamming the
        # audit log every minute when nothing's wrong.
        if prior_state != decision.state:
            _emit_transition_audit(
                session,
                old_state=prior_state,
                new_state=decision.state,
                decision=decision,
                actor=actor,
            )
        return decision
    except Exception as e:  # noqa: BLE001
        logger.warning("update_gate_state failed: %s", e)
        # Fail-open on errors — we'd rather agents keep running than
        # have a transient DB error block the whole platform.
        return GateDecision(
            state="allow",
            reason=f"gate update failed: {e!s}"[:240],
            days_remaining=9999,
            agents_used=agents_used,
            agents_remaining=0,
        )


# ── Public action checks (called by heartbeat + onboarding handlers) ──


def check_action(
    session,
    action: Literal["heartbeat", "onboard"],
    *,
    fail_open: bool = True,
) -> GateDecision:
    """Single source of truth for "should this action proceed right now?"

    Reads the persisted gate state (set by `license_enforcer_tick`) and
    returns the decision. Callers consult `decision.allows_heartbeat`
    or `decision.allows_onboarding`.

    `fail_open=True` (default) means "if gate state is missing or
    unparseable, allow the action" — operationally safer than fail-closed
    on a transient DB blip. Operator can flip this to fail-closed via
    `ACP_LICENSE_GATE_FAIL_CLOSED=1` if their compliance posture demands it.
    """
    try:
        state_dict = get_current_gate_state(session)
        if not state_dict:
            # Cold start — allow until first tick populates the row
            if fail_open:
                return GateDecision(
                    state="allow",
                    reason="gate cold start — first tick hasn't run yet",
                    days_remaining=9999,
                    agents_used=0,
                    agents_remaining=0,
                )
            return GateDecision(
                state="block",
                reason="gate state unset and fail_open=False",
                days_remaining=0,
                agents_used=0,
                agents_remaining=0,
            )
        state: GateState = state_dict.get("state", "allow")  # type: ignore[assignment]
        return GateDecision(
            state=state,
            reason=state_dict.get("reason", ""),
            days_remaining=int(state_dict.get("days_remaining", 9999)),
            agents_used=int(state_dict.get("agents_used", 0)),
            agents_remaining=int(state_dict.get("agents_remaining", 0)),
            kill_grace_started_at=(
                datetime.fromisoformat(state_dict["kill_grace_started_at"])
                if state_dict.get("kill_grace_started_at") else None
            ),
            kill_grace_remaining_seconds=int(
                state_dict.get("kill_grace_remaining_seconds", 0)
            ),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("check_action(%s) failed: %s", action, e)
        if fail_open:
            return GateDecision(
                state="allow", reason=f"check_action failed: {e!s}"[:240],
                days_remaining=9999, agents_used=0, agents_remaining=0,
            )
        return GateDecision(
            state="block", reason=f"check_action failed: {e!s}"[:240],
            days_remaining=0, agents_used=0, agents_remaining=0,
        )


__all__ = [
    "GateDecision",
    "GateState",
    "decide_gate_state",
    "get_current_gate_state",
    "update_gate_state",
    "check_action",
    "_PLATFORM_KEY",
    "_KILL_GRACE_HOURS",
]
