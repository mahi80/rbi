"""Tests for license_gate.py — v60.0 enforcement gate.

Three layers of coverage:

1. Pure decision logic (`decide_gate_state`) — no DB, fast, exhaustive
2. State persistence + audit-row transitions
3. `check_action` round-trip (read persisted state)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import license_gate  # noqa: E402
from license_gate import (  # noqa: E402
    GateDecision, decide_gate_state, get_current_gate_state,
    update_gate_state, check_action, _PLATFORM_KEY, _KILL_GRACE_HOURS,
)
from db import Base, AuditModel, PlatformSetting  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


# ── Pure decision logic ────────────────────────────────────────────────


def test_decide_allow_when_healthy_license_and_low_seats():
    info = {"valid": True, "tier": "ENTERPRISE", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 200}
    d = decide_gate_state(info, agents_used=20)
    assert d.state == "allow"
    assert d.allows_onboarding
    assert d.allows_heartbeat


def test_decide_warn_at_30_days_remaining():
    info = {"valid": True, "tier": "ENTERPRISE", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 25}
    d = decide_gate_state(info, agents_used=10)
    assert d.state == "warn"
    assert d.allows_onboarding  # still allowed under warn


def test_decide_warn_at_80pct_seats():
    info = {"valid": True, "tier": "ENTERPRISE", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 200}
    d = decide_gate_state(info, agents_used=85)
    assert d.state == "warn"


def test_decide_block_at_3_days_remaining():
    info = {"valid": True, "tier": "ENTERPRISE", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 2}
    d = decide_gate_state(info, agents_used=10)
    assert d.state == "block"
    assert not d.allows_onboarding
    # block keeps existing agents alive
    assert d.allows_heartbeat


def test_decide_block_at_seat_cap_reached():
    info = {"valid": True, "tier": "PRO", "license_id": "PRO-1",
            "max_agents": 50, "days_remaining": 200}
    d = decide_gate_state(info, agents_used=50)
    assert d.state == "block"
    assert d.agents_remaining == 0


def test_decide_block_at_embedded_pro_95pct():
    info = {"valid": True, "tier": "PRO (Embedded)",
            "license_id": "EMBEDDED-PRO",
            "max_agents": 50, "days_remaining": 9999}
    # 48/50 = 96% — block
    d = decide_gate_state(info, agents_used=48)
    assert d.state == "block"


def test_decide_embedded_pro_skips_expiry_block():
    """Embedded PRO never expires; even days_remaining=1 doesn't block
    on expiry (only on seat cap)."""
    info = {"valid": True, "tier": "PRO (Embedded)",
            "license_id": "EMBEDDED-PRO",
            "max_agents": 50, "days_remaining": 1}
    d = decide_gate_state(info, agents_used=10)  # well under cap
    assert d.state in ("allow", "warn")  # never block on expiry


def test_decide_kill_grace_when_invalid_first_seen():
    """First tick with valid=False: kill_grace starts now, 24h remain."""
    info = {"valid": False, "tier": "ENTERPRISE", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 0}
    now = datetime(2026, 4, 28, 12, 0, 0)
    d = decide_gate_state(info, agents_used=10, now=now)
    assert d.state == "kill_grace"
    assert d.allows_heartbeat is False
    assert d.allows_onboarding is False
    assert d.kill_grace_started_at == now
    assert d.kill_grace_remaining_seconds == _KILL_GRACE_HOURS * 3600


def test_decide_kill_grace_preserves_prior_timer():
    """Second tick with valid=False: timer continues from prior start."""
    info = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 0}
    grace_started = datetime(2026, 4, 28, 12, 0, 0)
    now = grace_started + timedelta(hours=2)
    d = decide_gate_state(
        info, agents_used=10, now=now,
        prior_kill_grace_started_at=grace_started,
    )
    assert d.state == "kill_grace"
    # 22 hours remaining
    assert 22 * 3600 - 60 < d.kill_grace_remaining_seconds <= 22 * 3600
    assert d.kill_grace_started_at == grace_started


def test_decide_kill_when_grace_window_exhausted():
    info = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 0}
    grace_started = datetime(2026, 4, 28, 12, 0, 0)
    now = grace_started + timedelta(hours=25)  # past 24h grace
    d = decide_gate_state(
        info, agents_used=10, now=now,
        prior_kill_grace_started_at=grace_started,
    )
    assert d.state == "kill"
    assert not d.allows_heartbeat
    assert not d.allows_onboarding


def test_decide_recovery_clears_grace_timer():
    """If the license becomes valid again after kill_grace started,
    the gate returns to allow/warn — kill_grace timer doesn't survive."""
    info = {"valid": True, "tier": "ENT", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 200}
    prior_grace = datetime(2026, 4, 28, 12, 0, 0)
    d = decide_gate_state(
        info, agents_used=10,
        now=prior_grace + timedelta(hours=12),
        prior_kill_grace_started_at=prior_grace,
    )
    assert d.state == "allow"
    assert d.kill_grace_started_at is None


# ── Persistence + audit-row transitions ────────────────────────────────


def test_update_gate_state_writes_platform_setting(session):
    info = {"valid": True, "tier": "ENT", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 200}
    decision = update_gate_state(session, info, agents_used=10)
    assert decision.state == "allow"
    row = session.query(PlatformSetting).filter_by(key=_PLATFORM_KEY).first()
    assert row is not None
    payload = json.loads(row.value)
    assert payload["state"] == "allow"
    assert "computed_at" in payload


def test_update_gate_state_no_audit_when_state_unchanged(session):
    info = {"valid": True, "tier": "ENT", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 200}
    update_gate_state(session, info, agents_used=10)
    update_gate_state(session, info, agents_used=11)  # same state
    audit_count = (
        session.query(AuditModel)
        .filter_by(tool_name="license_gate.transition")
        .count()
    )
    # No transition → no audit row
    assert audit_count == 0


def test_update_gate_state_emits_audit_on_transition(session):
    healthy = {"valid": True, "tier": "ENT", "license_id": "ENT-1",
               "max_agents": 100, "days_remaining": 200}
    update_gate_state(session, healthy, agents_used=10)

    # Now flip the license to invalid → kill_grace transition
    invalid = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
               "max_agents": 100, "days_remaining": 0}
    update_gate_state(session, invalid, agents_used=10)
    audits = (
        session.query(AuditModel)
        .filter_by(tool_name="license_gate.transition")
        .all()
    )
    assert len(audits) == 1
    assert "allow" in audits[0].reason
    assert "kill_grace" in audits[0].reason
    args = json.loads(audits[0].args_json)
    assert args["old_state"] == "allow"
    assert args["new_state"] == "kill_grace"


def test_update_gate_state_preserves_kill_grace_across_ticks(session):
    """Two ticks both with invalid license — second tick preserves the
    grace_started_at from the first tick."""
    invalid = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
               "max_agents": 100, "days_remaining": 0}
    t0 = datetime(2026, 4, 28, 12, 0, 0)
    update_gate_state(session, invalid, agents_used=10, now=t0)
    state1 = get_current_gate_state(session)

    t1 = t0 + timedelta(hours=3)
    update_gate_state(session, invalid, agents_used=10, now=t1)
    state2 = get_current_gate_state(session)
    # Same grace_started_at — preserved across ticks
    assert state1["kill_grace_started_at"] == state2["kill_grace_started_at"]
    # Both still in kill_grace (3h elapsed, still within 24h)
    assert state1["state"] == "kill_grace"
    assert state2["state"] == "kill_grace"
    # But remaining seconds dropped by ~3h
    assert state2["kill_grace_remaining_seconds"] < state1["kill_grace_remaining_seconds"]


def test_update_gate_state_escalates_to_kill_after_grace(session):
    """Tick 1: kill_grace starts. Tick 2 (25h later): kill."""
    invalid = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
               "max_agents": 100, "days_remaining": 0}
    t0 = datetime(2026, 4, 28, 12, 0, 0)
    update_gate_state(session, invalid, agents_used=10, now=t0)
    t1 = t0 + timedelta(hours=25)
    decision = update_gate_state(session, invalid, agents_used=10, now=t1)
    assert decision.state == "kill"
    audits = (
        session.query(AuditModel)
        .filter_by(tool_name="license_gate.transition")
        .all()
    )
    # Two transitions: allow→kill_grace and kill_grace→kill (allow→kill_grace
    # may or may not depend on whether tick1 was the very first state set;
    # in this test the first tick goes from no-prior-state → kill_grace,
    # which is itself a transition from default 'allow' baseline)
    state_pairs = sorted(
        (json.loads(a.args_json)["old_state"], json.loads(a.args_json)["new_state"])
        for a in audits
    )
    assert ("kill_grace", "kill") in [tuple(p) for p in state_pairs]


# ── check_action round-trip ────────────────────────────────────────────


def test_check_action_cold_start_fails_open(session):
    """No prior state → fail_open=True returns allow."""
    decision = check_action(session, "heartbeat")
    assert decision.state == "allow"
    assert decision.allows_heartbeat
    assert decision.allows_onboarding


def test_check_action_reflects_persisted_state(session):
    invalid = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
               "max_agents": 100, "days_remaining": 0}
    update_gate_state(session, invalid, agents_used=10)
    decision = check_action(session, "heartbeat")
    assert decision.state == "kill_grace"
    assert not decision.allows_heartbeat


def test_check_action_block_state_allows_heartbeat_blocks_onboard(session):
    """The most-important contract: `block` lets existing agents continue
    (allows_heartbeat=True) but refuses new onboarding (allows_onboarding=False).
    This is what makes the gate non-disruptive on ≤3-day expiry warnings."""
    info = {"valid": True, "tier": "ENT", "license_id": "ENT-1",
            "max_agents": 100, "days_remaining": 1}
    update_gate_state(session, info, agents_used=10)
    decision = check_action(session, "heartbeat")
    assert decision.state == "block"
    assert decision.allows_heartbeat is True   # existing agents ok
    assert decision.allows_onboarding is False  # new onboarding refused


def test_check_action_kill_state_blocks_both(session):
    invalid = {"valid": False, "tier": "ENT", "license_id": "ENT-1",
               "max_agents": 100, "days_remaining": 0}
    t0 = datetime(2026, 4, 28, 12, 0, 0)
    update_gate_state(session, invalid, agents_used=10, now=t0)
    update_gate_state(
        session, invalid, agents_used=10,
        now=t0 + timedelta(hours=25),
    )
    decision = check_action(session, "heartbeat")
    assert decision.state == "kill"
    assert not decision.allows_heartbeat
    assert not decision.allows_onboarding


def test_decision_to_dict_round_trips():
    """to_dict() output is JSON-serializable and contains every field."""
    d = GateDecision(
        state="kill_grace", reason="test",
        days_remaining=0, agents_used=5, agents_remaining=45,
        kill_grace_started_at=datetime(2026, 4, 28, 12, 0, 0),
        kill_grace_remaining_seconds=7200,
    )
    payload = d.to_dict()
    assert json.dumps(payload)  # serializable
    assert payload["state"] == "kill_grace"
    assert payload["kill_grace_started_at"] == "2026-04-28T12:00:00"
    assert payload["kill_grace_remaining_seconds"] == 7200
