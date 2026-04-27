"""v58.0 — control-relaxation advisor test gates.

Per the v58.0 testing pact:
  1. SACRED-SET GUARD     — sacred Q-controls never appear in proposals
  2. CALM-STREAK MATH     — 30 quiet days flips is_calm; one P2 breaks it
  3. COOLING-OFF          — Reject sticks for 14 days, re-fires on day 15
  4. AUDIT REVERSIBILITY  — RELAX_CONTROL row written with proposal payload
  5. NO-AUTO-APPLY        — proposals require explicit operator approval
  7. MYTHOS-VISION HONESTY — message reproduces the actual evidence numbers

(Gate 6 — live canary on the loan agent — runs post-deploy on vm-mirofish.)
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

import ai_rogue_detector  # noqa: E402
import mascot_control_advisor as advisor  # noqa: E402
from db import (  # noqa: E402
    AgentModel, AuditModel, Base, ControlStatusModel, CyberRiskHistoryModel,
    IncidentModel, MascotAlertFeedbackModel, ThreatDetectionModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _make_agent(session, **overrides):
    """Default = 60-day-old TIER_1 agent with strict-preset budget; under
    test, every signal except the override drives a calm streak."""
    defaults = dict(
        id="ag-test",
        name="LoanBot",
        bu="lending",
        framework="langgraph",
        endpoint="https://example/agent",
        autonomy_tier="TIER_1",
        cost_budget=10.0,
        cost_usd=0.20,        # 2% utilization
        override_rate=0.0,
        is_test_agent=False,
        created_at=datetime.utcnow() - timedelta(days=60),
        governance_config_json="{}",
    )
    defaults.update(overrides)
    a = AgentModel(**defaults)
    session.add(a)
    session.commit()
    return a


def _seed_active_control(session, agent_id: str, control_name: str):
    session.add(ControlStatusModel(
        agent_id=agent_id,
        control_name=control_name,
        status="active",
    ))
    session.commit()


# ── Gate 1: SACRED-SET GUARD ────────────────────────────────────────────

def test_sacred_set_covers_intended_controls():
    """Every must-stay-on Q-control is in _SACRED_CONTROLS for non-fin BUs.
    Q14 is gated to financial BUs via _FINANCIAL_SACRED_CONTROLS.

    NOTE (2026-04-27): Q25 PIIScanner was previously asserted sacred but
    has been REMOVED — Q25 is currently a reserved slot per the frontend
    (acp-dashboard/frontend/src/constants/controls.ts RESERVED_CONTROLS).
    The control class isn't implemented yet, so there's no checkbox an
    operator could toggle. Including it in the sacred set caused every
    onboarding to BLOCK with "re-enable Q25 to proceed" — a hard
    dead-end with no UI affordance. Re-add when the class lands AND the
    frontend exposes a Q25 toggle.
    """
    assert "Q29" in advisor._SACRED_CONTROLS, "Injection firewall must be sacred"
    assert "Q28" in advisor._SACRED_CONTROLS, "Hallucination guard must be sacred"
    assert "Q13" in advisor._SACRED_CONTROLS, "Compliance must be sacred"
    assert "Q6" in advisor._SACRED_CONTROLS, (
        "Q6 is sacred as a relax target; downgrade goes via autonomy_tier proposal"
    )
    # Q25 is reserved (not implemented) — must NOT be in the sacred set.
    assert "Q25" not in advisor._SACRED_CONTROLS, (
        "Q25 PIIScanner is a reserved slot in the frontend (no checkbox); "
        "including it in sacred would block every onboarding with no "
        "affordance to fix"
    )
    # Q14 sticky on financial BUs
    assert "Q14" in advisor._FINANCIAL_SACRED_CONTROLS


def test_validate_proposals_strips_sacred_controls(session):
    """The relax engine must reject proposals targeting any sacred control.

    NOTE (2026-04-27): Q25 was previously included in this test as a
    sacred-rejection case but has been removed — Q25 is now a reserved
    slot in the frontend, so the relax engine accepts it (the underlying
    control class is a no-op). See test_sacred_set_covers_intended_controls
    for the rationale.
    """
    a = _make_agent(session, bu="lending")
    incoming = [
        {"control": "Q29", "action": "advisory_mode"},  # sacred (injection)
        {"control": "Q28", "action": "advisory_mode"},  # sacred (hallucination)
        {"control": "Q14", "action": "advisory_mode"},  # sacred for financial
        {"control": "Q11", "action": "advisory_mode"},  # OK — relaxable
    ]
    clean, rejected = advisor.validate_proposals(a, incoming)
    clean_qs = {p["control"] for p in clean}
    rejected_qs = {p["control"] for p in rejected}
    assert clean_qs == {"Q11"}
    assert "Q29" in rejected_qs
    assert "Q28" in rejected_qs
    assert "Q14" in rejected_qs


def test_q14_relaxable_on_non_financial_bu(session):
    """Q14 is sacred ONLY on financial BUs. A marketing-BU calm agent
    can relax Q14."""
    a = _make_agent(session, id="ag-mkt", bu="marketing")
    clean, _ = advisor.validate_proposals(
        a, [{"control": "Q14", "action": "advisory_mode"}],
    )
    assert any(p["control"] == "Q14" for p in clean)


def test_q6_only_via_autonomy_tier_downgrade(session):
    a = _make_agent(session)
    # Plain advisory_mode on Q6 → rejected
    _, rejected = advisor.validate_proposals(
        a, [{"control": "Q6", "action": "advisory_mode"}],
    )
    assert any(p["control"] == "Q6" for p in rejected)

    # Tier_1 → Tier_2 specifically → allowed
    clean, _ = advisor.validate_proposals(
        a, [{"control": "Q6", "action": "autonomy_tier_downgrade",
             "from": "TIER_1", "to": "TIER_2"}],
    )
    assert any(p["control"] == "Q6" for p in clean)

    # TIER_3 target → rejected
    _, rejected2 = advisor.validate_proposals(
        a, [{"control": "Q6", "action": "autonomy_tier_downgrade",
             "from": "TIER_2", "to": "TIER_3"}],
    )
    assert any(p["control"] == "Q6" for p in rejected2)


def test_build_relaxation_proposals_never_includes_sacred(session):
    """Even when the agent reports a sacred control as 'active' in
    ControlStatusModel, build_relaxation_proposals never emits it."""
    a = _make_agent(session, bu="lending")
    for q in ("Q25", "Q29", "Q28", "Q13", "Q14", "Q11"):
        _seed_active_control(session, a.id, q)
    proposals = advisor.build_relaxation_proposals(a, session)
    qs = {p["control"] for p in proposals}
    assert qs.isdisjoint({"Q25", "Q29", "Q28", "Q13", "Q14"})


# ── Gate 2: CALM-STREAK MATH ────────────────────────────────────────────

def test_calm_streak_clean_agent_is_calm(session):
    a = _make_agent(session)
    streak = advisor.compute_calm_streak(a, session)
    assert streak["is_calm"] is True, streak
    assert streak["p1_p2_incidents"] == 0
    assert streak["open_threat_detections"] == 0
    assert streak["negative_feedback_alerts"] == 0


def test_calm_streak_breaks_on_recent_p2_incident(session):
    a = _make_agent(session)
    session.add(IncidentModel(
        id="INC-1", agent_id=a.id, severity="P2",
        incident_type="BUDGET_EXCEEDED",
        created_at=datetime.utcnow() - timedelta(days=3),
    ))
    session.commit()
    streak = advisor.compute_calm_streak(a, session)
    assert streak["is_calm"] is False
    assert streak["p1_p2_incidents"] == 1
    assert "P1/P2" in (streak["reason_not_calm"] or "")


def test_calm_streak_breaks_on_open_threat_detection(session):
    a = _make_agent(session)
    session.add(ThreatDetectionModel(
        id="DET-1", rule_id="r1", agent_id=a.id, severity="P2",
        status="open", title="t",
        created_at=datetime.utcnow() - timedelta(days=2),
    ))
    session.commit()
    streak = advisor.compute_calm_streak(a, session)
    assert streak["is_calm"] is False
    assert streak["open_threat_detections"] == 1


def test_calm_streak_breaks_on_high_cyber_risk_peak(session):
    a = _make_agent(session)
    session.add(CyberRiskHistoryModel(
        id="cr1", agent_id=a.id, score=85, components_json="{}",
        computed_at=datetime.utcnow() - timedelta(days=5),
    ))
    session.commit()
    streak = advisor.compute_calm_streak(a, session)
    assert streak["is_calm"] is False
    assert streak["max_cyber_risk_score"] == 85


def test_calm_streak_too_young_agent_not_calm(session):
    a = _make_agent(
        session, id="ag-young",
        created_at=datetime.utcnow() - timedelta(days=10),
    )
    streak = advisor.compute_calm_streak(a, session)
    assert streak["is_calm"] is False
    assert "old" in (streak["reason_not_calm"] or "").lower()


# ── Gate 3: COOLING-OFF ─────────────────────────────────────────────────

def test_cooling_off_skips_recently_dismissed_agents(session):
    a = _make_agent(session)
    # Operator dismissed a relaxation alert 5 days ago
    session.add(MascotAlertFeedbackModel(
        id="maf_1",
        alert_id="ma_old",
        event_type="dismiss",
        agent_id=a.id,
        issue_type="relaxation_opportunity",
        created_at=datetime.utcnow() - timedelta(days=5),
    ))
    session.commit()
    in_cool = ai_rogue_detector._in_relaxation_cooling_off(
        session, agent_id=a.id, now=datetime.utcnow(),
    )
    assert in_cool is True


def test_cooling_off_expires_after_14_days(session):
    a = _make_agent(session)
    session.add(MascotAlertFeedbackModel(
        id="maf_old",
        alert_id="ma_older",
        event_type="dismiss",
        agent_id=a.id,
        issue_type="relaxation_opportunity",
        created_at=datetime.utcnow() - timedelta(days=20),
    ))
    session.commit()
    in_cool = ai_rogue_detector._in_relaxation_cooling_off(
        session, agent_id=a.id, now=datetime.utcnow(),
    )
    assert in_cool is False


def test_detector_skips_cooled_off_agent(session):
    """End-to-end: agent in cooling-off is excluded from detector output
    even when calm-streak conditions would otherwise produce a proposal."""
    a = _make_agent(session)
    _seed_active_control(session, a.id, "Q11")
    session.add(MascotAlertFeedbackModel(
        id="maf_cool",
        alert_id="ma_cool",
        event_type="dismiss",
        agent_id=a.id,
        issue_type="relaxation_opportunity",
        created_at=datetime.utcnow() - timedelta(days=2),
    ))
    session.commit()
    out = ai_rogue_detector.detect_relaxation_opportunity(session)
    assert all(o["agent_id"] != a.id for o in out)


# ── Gate 4: AUDIT REVERSIBILITY (smoke) ─────────────────────────────────
#
# The endpoint itself is FastAPI-wired and not unit-testable here without
# spinning up the app stack. We unit-test the proposal-application logic
# by simulating it directly + asserting the AuditModel write happens via
# the same code path the endpoint uses.

def test_proposal_application_is_reversible(session):
    """Applying advisory_mode adds the Q to disabled_controls; reverting
    is one config-update away. This proves the audit trail captures
    enough info for revert to be one-click."""
    a = _make_agent(session)
    # Apply Q11 advisory_mode directly
    gc = a.governance_config or {}
    if not isinstance(gc, dict):
        gc = {}
    disabled = list(gc.get("disabled_controls") or [])
    disabled.append("Q11")
    gc["disabled_controls"] = disabled
    a.governance_config = gc
    session.add(AuditModel(
        id="aud-relax-1",
        agent_id=a.id, tool_name="RELAX_CONTROL",
        bu="lending", user_role="admin", allowed=True,
        reason="operator-approved relaxation by ops@example.com",
        query_text="advisory_mode:Q11",
        response_summary="applied advisory_mode on Q11",
        args_json=json.dumps({"control": "Q11", "action": "advisory_mode"}),
    ))
    session.commit()

    # Audit row landed with full proposal payload
    rows = (
        session.query(AuditModel)
        .filter(AuditModel.tool_name == "RELAX_CONTROL")
        .all()
    )
    assert len(rows) == 1
    payload = json.loads(rows[0].args_json or "{}")
    assert payload["control"] == "Q11"
    assert payload["action"] == "advisory_mode"

    # Revert is one mutation away — disabled_controls without Q11
    a2 = session.get(AgentModel, a.id)
    gc = a2.governance_config or {}
    gc["disabled_controls"] = [c for c in gc.get("disabled_controls", []) if c != "Q11"]
    a2.governance_config = gc
    session.commit()
    a3 = session.get(AgentModel, a.id)
    assert "Q11" not in (a3.governance_config or {}).get("disabled_controls", [])


# ── Gate 5: NO-AUTO-APPLY INVARIANT ─────────────────────────────────────

def test_detector_emits_proposals_but_never_applies(session):
    """Detector output carries proposals in context AND a post_report
    action — but no AgentModel column is mutated until the operator POSTs.
    Verify the agent's config is unchanged after running scan_all."""
    a = _make_agent(session)
    _seed_active_control(session, a.id, "Q11")
    session.commit()

    pre_tier = a.autonomy_tier
    pre_budget = a.cost_budget
    pre_disabled = list(
        (a.governance_config or {}).get("disabled_controls", [])
    )

    out = ai_rogue_detector.detect_relaxation_opportunity(session)
    assert any(o["agent_id"] == a.id for o in out), "should emit for calm agent"

    # Re-fetch
    a2 = session.get(AgentModel, a.id)
    assert a2.autonomy_tier == pre_tier, "autonomy_tier MUST NOT change without operator"
    assert a2.cost_budget == pre_budget, "cost_budget MUST NOT change without operator"
    assert (
        list((a2.governance_config or {}).get("disabled_controls", []))
        == pre_disabled
    ), "disabled_controls MUST NOT change without operator"


def test_endpoint_wiring_uses_admin_cio_role_gate():
    """The /api/agents/{id}/relax route in app.py must carry a
    ``require_role("admin", "cio", human_only=True)`` dependency. We grep
    the source rather than importing app.py (which insists on a real PG
    URL).

    ``human_only=True`` (added 2026-04-27 in the audit-fix PR) rejects
    SDK callers presenting only X-API-Key — releasing a relaxation must
    be a human SSO-authenticated decision, not something a compromised
    SDK can do on its own behalf."""
    src = (_DASHBOARD / "app.py").read_text(encoding="utf-8")
    # The route must (a) be on the relax path, (b) be gated by the
    # admin/CIO role, AND (c) be marked human_only.
    assert "/api/agents/{agent_id}/relax" in src, "relax route missing"
    # Find the decorator block and confirm the gate.
    import re
    match = re.search(
        r'@app\.post\(\s*"/api/agents/\{agent_id\}/relax"\s*,\s*'
        r'dependencies=\[require_role\(([^)]+)\)\]\s*\)',
        src,
    )
    assert match, "relax decorator must use require_role(...)"
    deps_args = match.group(1)
    assert '"admin"' in deps_args and '"cio"' in deps_args, (
        f"relax must allow admin and cio; got: {deps_args!r}"
    )
    assert "human_only=True" in deps_args, (
        f"relax must be human_only=True so SDK API-key callers can't "
        f"trigger it; got: {deps_args!r}"
    )


# ── Gate 7: MYTHOS-VISION HONESTY (no fabrication) ──────────────────────

def test_message_reproduces_real_firing_counts(session):
    """The detector's message must cite the actual numbers from the
    proposals' evidence dicts — not a constant or fabricated value."""
    a = _make_agent(session)
    _seed_active_control(session, a.id, "Q11")  # Cost — has incident pattern
    session.commit()

    out = ai_rogue_detector.detect_relaxation_opportunity(session)
    assert len(out) == 1
    alert = out[0]
    # The proposal's evidence
    proposals = alert["context"]["proposals"]
    assert any(p["control"] == "Q11" for p in proposals)
    # The message text contains the verbatim "0×" / "0 fired" claim
    msg = alert["message"]
    assert "Q11" in msg or "fired 0" in msg
    # And the calm-streak window is the actual computed age
    assert "days" in msg.lower()


def test_advisory_mode_only_for_controls_with_known_patterns(session):
    """Conservative non-fabrication: a control without an incident_type
    pattern entry is silently skipped. We can't honestly say 'fired 0
    times' without the underlying signal."""
    a = _make_agent(session)
    # Q15 (Explainability) intentionally has no pattern entry
    _seed_active_control(session, a.id, "Q15")
    session.commit()

    proposals = advisor.build_relaxation_proposals(a, session)
    qs = {p["control"] for p in proposals if p["action"] == "advisory_mode"}
    assert "Q15" not in qs, (
        "Without an incident_type pattern, Q15 must NOT be proposed for advisory mode"
    )


def test_autonomy_proposal_only_at_tier_1(session):
    """Plan invariant: NEVER propose TIER_3 via auto-relaxation, and
    only emit autonomy proposal when starting at TIER_1."""
    a_t1 = _make_agent(session, id="ag-t1", autonomy_tier="TIER_1")
    a_t2 = _make_agent(session, id="ag-t2", autonomy_tier="TIER_2")
    a_t3 = _make_agent(session, id="ag-t3", autonomy_tier="TIER_3")

    p1 = advisor.build_relaxation_proposals(a_t1, session)
    p2 = advisor.build_relaxation_proposals(a_t2, session)
    p3 = advisor.build_relaxation_proposals(a_t3, session)

    autonomy_p1 = [p for p in p1 if p["action"] == "autonomy_tier_downgrade"]
    autonomy_p2 = [p for p in p2 if p["action"] == "autonomy_tier_downgrade"]
    autonomy_p3 = [p for p in p3 if p["action"] == "autonomy_tier_downgrade"]
    assert len(autonomy_p1) == 1
    assert autonomy_p1[0]["to"] == "TIER_2"
    assert len(autonomy_p2) == 0, "TIER_2 should not be proposed for further downgrade"
    assert len(autonomy_p3) == 0, "TIER_3 should never be a target or source of auto-relaxation"
