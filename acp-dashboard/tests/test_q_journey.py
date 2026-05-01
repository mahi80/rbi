"""Tests for q_journey — Phase 5a journey state engine.

Uses the in-memory SQLite pattern from test_ai_rogue_detector.py so
real ORM models mount and compute_journey_state runs the actual
queries against synthetic rows.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import q_journey as qj  # noqa: E402


# ── Fixtures ────────────────────────────────────────────────────────────


@pytest.fixture()
def session():
    """Fresh in-memory SQLite, all tables created from the live ORM."""
    from db import Base
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


# ── Helpers to seed each step's "done" condition ───────────────────────


def _set_org_done(s):
    from db import NotificationConfigModel
    cfg = NotificationConfigModel(
        id="enterprise_config",
        slack_webhook_url=json.dumps({"business_units": [
            {"name": "Lending", "code": "LEN"},
        ]}),
    )
    s.add(cfg)
    s.commit()


def _set_access_done(s):
    """Phase 5b: access setup requires BOTH user_role_mapping AND
    login_allowlist to have at least one enabled row each."""
    from db import UserRoleMappingModel, LoginAllowlistModel
    s.add(UserRoleMappingModel(
        email="admin@example.com",
        role="admin",
        bu_name=None,
        enabled=True,
    ))
    s.add(LoginAllowlistModel(
        entry="admin@example.com",
        description="Single-admin",
        enabled=True,
    ))
    s.commit()


# Backward-compat alias: tests written for Phase 5a use the old name.
_set_user_roles_done = _set_access_done


def _set_ai_policy_done(s):
    from db import AIPolicyModel
    s.add(AIPolicyModel(
        id="policy-1",
        title="ACP AI Policy v1",
        status="board_approved",
    ))
    s.commit()


def _set_onboard_done(s):
    from db import AgentModel
    s.add(AgentModel(
        id="agent-1",
        name="Test Agent",
        status="running",
        bu="Lending",
        framework="langgraph",
    ))
    s.commit()


def _seed_pending_approval(s):
    from db import ApprovalModel
    s.add(ApprovalModel(
        id="appr-1",
        agent_id="agent-1",
        agent_name="Test Agent",
        bu="Lending",
        action="disburse",
        tier="TIER_2",
        status="pending",
        created_at=datetime.utcnow(),
    ))
    s.commit()


def _resolve_an_approval(s):
    from db import ApprovalModel
    s.add(ApprovalModel(
        id="appr-resolved",
        agent_id="agent-1",
        agent_name="Test Agent",
        bu="Lending",
        action="disburse",
        tier="TIER_2",
        status="approved",
        decided_by="admin@example.com",
        decided_at=datetime.utcnow(),
        created_at=datetime.utcnow(),
    ))
    s.commit()


# ── Journey shape ──────────────────────────────────────────────────────


def test_first_agent_live_is_registered():
    assert "first-agent-live" in qj.JOURNEYS
    j = qj.JOURNEYS["first-agent-live"]
    assert len(j["steps"]) == 5
    step_ids = [s["id"] for s in j["steps"]]
    # Phase 5b renamed step 2 from "user-roles" to "access-setup"
    # (combined with login allowlist).
    assert step_ids == ["org-setup", "access-setup", "ai-policy", "onboard", "approvals"]


def test_access_setup_step_is_guided_with_interview():
    """Phase 5b: step 2 is now GUIDED (Q opens the access-setup smart
    interview) and points at /admin/users."""
    j = qj.JOURNEYS["first-agent-live"]
    step = next(s for s in j["steps"] if s["id"] == "access-setup")
    assert step["type"] == qj.STEP_GUIDED
    assert step["interview_chapter"] == "access-setup"
    assert step["href"] == "/admin/users"


def test_journey_step_types_are_valid():
    """Every step must use one of the three allowed type constants."""
    valid = {qj.STEP_AUTO, qj.STEP_GUIDED, qj.STEP_DIRECTED}
    for j in qj.JOURNEYS.values():
        for step in j["steps"]:
            assert step["type"] in valid, f"Bad step type in {j['id']}/{step['id']}"


def test_list_journeys_returns_summaries():
    out = qj.list_journeys()
    assert any(j["id"] == "first-agent-live" for j in out)
    fal = next(j for j in out if j["id"] == "first-agent-live")
    assert fal["step_count"] == 5
    assert "Get your first governed" in fal["description"]


# ── State engine — fresh org ───────────────────────────────────────────


def test_fresh_org_has_zero_completion(session):
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 0
    assert state["total_count"] == 5
    assert state["current_step_index"] == 0  # org-setup is current
    assert state["complete"] is False
    assert state["steps"][0]["status"] == "in_progress"
    assert state["steps"][1]["status"] == "pending"


def test_unknown_journey_returns_error_state(session):
    state = qj.compute_journey_state(session, "nonexistent-journey")
    assert "error" in state
    assert state["completed_count"] == 0
    assert state["current_step_index"] == -1


def test_default_journey_is_first_agent_live(session):
    state = qj.compute_journey_state(session)  # no journey_id arg
    assert state["journey_id"] == "first-agent-live"


# ── State engine — progressive completion ─────────────────────────────


def test_org_setup_done_advances_current_step(session):
    _set_org_done(session)
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 1
    assert state["current_step_index"] == 1  # user-roles is now current
    assert state["steps"][0]["status"] == "done"
    assert state["steps"][1]["status"] == "in_progress"


def test_user_roles_done(session):
    _set_org_done(session)
    _set_user_roles_done(session)
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 2
    assert state["current_step_index"] == 2  # ai-policy
    assert state["steps"][1]["status"] == "done"


def test_ai_policy_done(session):
    _set_org_done(session)
    _set_user_roles_done(session)
    _set_ai_policy_done(session)
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 3
    assert state["current_step_index"] == 3  # onboard


def test_onboard_done_with_pending_approval_keeps_step_5_in_progress(session):
    """When an agent exists AND a pending approval is queued, step 5
    stays in_progress until at least one resolves."""
    _set_org_done(session)
    _set_user_roles_done(session)
    _set_ai_policy_done(session)
    _set_onboard_done(session)
    _seed_pending_approval(session)
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 4
    assert state["current_step_index"] == 4  # approvals still in_progress
    assert state["steps"][4]["status"] == "in_progress"


def test_approvals_auto_completes_when_no_pending(session):
    """If no agents queue approvals (all TIER_1), step 5 is auto-done."""
    _set_org_done(session)
    _set_user_roles_done(session)
    _set_ai_policy_done(session)
    _set_onboard_done(session)
    state = qj.compute_journey_state(session, "first-agent-live")
    # No pending approvals seeded → approvals step auto-done
    assert state["complete"] is True
    assert state["completed_count"] == 5
    assert state["current_step_index"] == 5  # past-the-end


def test_approvals_pending_blocks_completion_until_one_resolved(session):
    """When a pending approval exists, step 5 stays in_progress until
    at least one resolved approval lands."""
    _set_org_done(session)
    _set_user_roles_done(session)
    _set_ai_policy_done(session)
    _set_onboard_done(session)
    _seed_pending_approval(session)

    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["complete"] is False
    assert state["steps"][4]["status"] == "in_progress"

    # Resolve one
    _resolve_an_approval(session)
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["complete"] is True


# ── Resilience ─────────────────────────────────────────────────────────


def test_org_check_handles_corrupt_json(session):
    """Bad JSON in the enterprise config shouldn't crash the engine."""
    from db import NotificationConfigModel
    session.add(NotificationConfigModel(
        id="enterprise_config",
        slack_webhook_url="not-a-json-blob",
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    # Treats as not-done; engine survives
    assert state["completed_count"] == 0
    assert state["steps"][0]["status"] == "in_progress"


def test_disabled_user_role_does_not_count_as_done(session):
    """alembic 046 disable: a row with enabled=False shouldn't satisfy
    the access-setup check."""
    from db import UserRoleMappingModel, LoginAllowlistModel
    _set_org_done(session)
    # Allowlist has 1 enabled entry but role is disabled — step still not done
    session.add(LoginAllowlistModel(
        entry="admin@example.com", enabled=True,
    ))
    session.add(UserRoleMappingModel(
        email="ex-employee@example.com",
        role="developer",
        enabled=False,
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 1  # only org-setup
    assert state["steps"][1]["status"] == "in_progress"


def test_disabled_login_allowlist_does_not_count_as_done(session):
    """Phase 5b: alembic 047 disable on login_allowlist — a disabled
    row shouldn't satisfy the access-setup check, even with an enabled
    role mapping present."""
    from db import LoginAllowlistModel, UserRoleMappingModel
    _set_org_done(session)
    session.add(LoginAllowlistModel(
        entry="leftover@example.com",
        enabled=False,
    ))
    session.add(UserRoleMappingModel(
        email="admin@example.com",
        role="admin",
        enabled=True,
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 1  # only org-setup
    assert state["steps"][1]["status"] == "in_progress"


def test_eu_ai_act_journey_registered():
    assert "eu-ai-act-compliance" in qj.JOURNEYS
    j = qj.JOURNEYS["eu-ai-act-compliance"]
    assert len(j["steps"]) == 5
    step_ids = [s["id"] for s in j["steps"]]
    assert step_ids == [
        "eu-framework", "classify-agents", "high-risk-controls",
        "conformity-pack", "incident-register",
    ]


def test_cyber_risk_journey_registered():
    assert "cyber-risk-hardening" in qj.JOURNEYS
    j = qj.JOURNEYS["cyber-risk-hardening"]
    assert len(j["steps"]) == 4
    step_ids = [s["id"] for s in j["steps"]]
    assert step_ids == [
        "cyber-scan", "alerts-triaged", "q36-mcp-trust",
        "cyber-risk-under-70",
    ]


# ── Phase 5d: EU AI Act journey state checks ───────────────────────────


def test_eu_framework_check_when_org_has_eu():
    """Direct check: org with eu_ai_act in frameworks → step 1 done."""
    from db import Base, NotificationConfigModel
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    s.add(NotificationConfigModel(
        id="enterprise_config",
        slack_webhook_url=json.dumps({
            "business_units": [{"name": "Lending"}],
            "compliance_frameworks": ["rbi_free_ai", "eu_ai_act"],
        }),
    ))
    s.commit()
    state = qj.compute_journey_state(s, "eu-ai-act-compliance")
    assert state["steps"][0]["status"] == "done"


def test_eu_framework_check_when_org_lacks_eu():
    from db import Base, NotificationConfigModel
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    s.add(NotificationConfigModel(
        id="enterprise_config",
        slack_webhook_url=json.dumps({
            "business_units": [{"name": "Lending"}],
            "compliance_frameworks": ["rbi_free_ai"],  # no eu_ai_act
        }),
    ))
    s.commit()
    state = qj.compute_journey_state(s, "eu-ai-act-compliance")
    assert state["steps"][0]["status"] == "in_progress"


def test_eu_high_risk_controls_vacuous_when_no_high_risk_agents(session):
    """Step 3 (Q14+Q5+Q4 on high-risk) is vacuous-true when no high-risk
    agents exist — there's nothing to fail on."""
    # No high-risk agents seeded → step is auto-done
    assert qj._high_risk_runtime_controls(session) is True


def test_eu_high_risk_controls_fail_when_missing_q14(session):
    """A high-risk agent without Q14 enabled fails the check."""
    from db import AgentModel
    session.add(AgentModel(
        id="hr-agent",
        name="HR scoring agent",
        status="running",
        bu="HR",
        framework="langgraph",
        eu_ai_act_risk_tier="high_risk",
        governance_config_json=json.dumps({"enabled_controls": ["Q4", "Q5"]}),
    ))
    session.commit()
    assert qj._high_risk_runtime_controls(session) is False


def test_eu_high_risk_controls_pass_when_all_three_enabled(session):
    from db import AgentModel
    session.add(AgentModel(
        id="hr-agent",
        name="HR scoring",
        status="running",
        bu="HR",
        framework="langgraph",
        eu_ai_act_risk_tier="high_risk",
        governance_config_json=json.dumps({
            "enabled_controls": ["Q4", "Q5", "Q14"],
        }),
    ))
    session.commit()
    assert qj._high_risk_runtime_controls(session) is True


def test_eu_classify_agents_done_when_all_have_tier(session):
    from db import AgentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        eu_ai_act_risk_tier="minimal_risk",
    ))
    session.add(AgentModel(
        id="a2", name="B", status="running", bu="Y", framework="lg",
        eu_ai_act_risk_tier="high_risk",
    ))
    session.commit()
    assert qj._all_agents_classified(session) is True


def test_eu_classify_agents_fails_when_one_unclassified(session):
    from db import AgentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        eu_ai_act_risk_tier="minimal_risk",
    ))
    session.add(AgentModel(
        id="a2", name="B", status="running", bu="Y", framework="lg",
        # no tier set
    ))
    session.commit()
    assert qj._all_agents_classified(session) is False


def test_eu_classify_via_assessment_row(session):
    """An agent without tier on AgentModel but with an assessment row
    in eu_ai_act_assessments should still count as classified."""
    from db import AgentModel, EuAiActAssessmentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        # no tier on AgentModel
    ))
    session.add(EuAiActAssessmentModel(
        id="EUAA-1", agent_id="a1", tier="minimal_risk",
    ))
    session.commit()
    assert qj._all_agents_classified(session) is True


def test_eu_conformity_pack_check(session):
    from db import EuAiActPackExportModel
    assert qj._conformity_pack_exported(session) is False
    session.add(EuAiActPackExportModel(
        id="EUAP-1", agent_id="a1", filename="pack.zip",
    ))
    session.commit()
    assert qj._conformity_pack_exported(session) is True


# ── Phase 5d: Cyber Risk journey state checks ──────────────────────────


def test_cyber_scan_recent_when_score_within_7_days(session):
    from datetime import timedelta
    from db import AgentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        cyber_risk_score=45,
        cyber_risk_score_updated_at=datetime.utcnow() - timedelta(days=2),
    ))
    session.commit()
    assert qj._cyber_scan_recent(session) is True


def test_cyber_scan_stale_when_score_older_than_7_days(session):
    from datetime import timedelta
    from db import AgentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        cyber_risk_score=45,
        cyber_risk_score_updated_at=datetime.utcnow() - timedelta(days=14),
    ))
    session.commit()
    assert qj._cyber_scan_recent(session) is False


def test_cyber_alerts_triaged_when_no_open_high_severity(session):
    """Vacuous truth — no high-severity alerts means triaged."""
    assert qj._high_severity_alerts_triaged(session) is True


def test_cyber_alerts_triaged_fails_with_open_critical(session):
    from db import MascotAlertModel
    session.add(MascotAlertModel(
        id="alert-1",
        agent_id="a1",
        severity="CRITICAL",
        title="MCP server drift",
        message="manifest changed",
        issue_type="mcp_drift",
        signature="mcp_drift|a1|2026-05-01",
    ))
    session.commit()
    assert qj._high_severity_alerts_triaged(session) is False


def test_cyber_risk_under_threshold_passes(session):
    from db import AgentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        cyber_risk_score=45,
    ))
    session.commit()
    assert qj._cyber_risk_avg_under_threshold(session) is True


def test_cyber_risk_under_threshold_fails(session):
    from db import AgentModel
    session.add(AgentModel(
        id="a1", name="A", status="running", bu="X", framework="lg",
        cyber_risk_score=85,
    ))
    session.commit()
    assert qj._cyber_risk_avg_under_threshold(session) is False


# ── Phase 5d: Auto-suggest ─────────────────────────────────────────────


def test_suggest_first_agent_live_for_fresh_org(session):
    """Default suggestion for a fresh org is FAL — nothing else
    matters until the basics are in."""
    out = qj.compute_suggested_journey(session)
    assert out["journey_id"] == "first-agent-live"


def test_suggest_eu_when_fal_done_and_eu_in_frameworks(session):
    """FAL complete + eu_ai_act in frameworks → suggest EU journey."""
    # Mark FAL complete by seeding all 5 step conditions
    _set_org_done(session)
    _set_access_done(session)
    _set_ai_policy_done(session)
    _set_onboard_done(session)
    # Approvals auto-completes when no pending and an agent exists
    # (already true after _set_onboard_done seeded an agent).

    # Add eu_ai_act to org frameworks
    from db import NotificationConfigModel
    cfg = session.query(NotificationConfigModel).filter_by(
        id="enterprise_config",
    ).first()
    cfg.slack_webhook_url = json.dumps({
        "business_units": [{"name": "Lending"}],
        "compliance_frameworks": ["rbi_free_ai", "eu_ai_act"],
    })
    session.commit()

    out = qj.compute_suggested_journey(session)
    assert out["journey_id"] == "eu-ai-act-compliance"


def test_suggest_cyber_risk_when_fal_done_and_high_risk_score(session):
    """FAL complete + no EU + agent with score≥70 → suggest cyber."""
    _set_org_done(session)
    _set_access_done(session)
    _set_ai_policy_done(session)
    _set_onboard_done(session)

    # Bump the seeded agent's cyber_risk_score above the threshold
    from db import AgentModel
    a = session.query(AgentModel).filter_by(id="agent-1").first()
    a.cyber_risk_score = 85
    session.commit()

    out = qj.compute_suggested_journey(session)
    assert out["journey_id"] == "cyber-risk-hardening"


def test_suggest_none_when_all_journeys_clean(session):
    """All journeys complete (or not applicable) → no suggestion."""
    _set_org_done(session)
    _set_access_done(session)
    _set_ai_policy_done(session)
    _set_onboard_done(session)
    out = qj.compute_suggested_journey(session)
    # FAL is complete; no EU framework; no high-risk score → none
    assert out["journey_id"] is None


def test_access_setup_done_only_when_both_layers_present(session):
    """Phase 5b: step 2 done only when BOTH user_role_mapping and
    login_allowlist have at least one enabled row each."""
    from db import UserRoleMappingModel, LoginAllowlistModel
    _set_org_done(session)

    # Just role, no allowlist → not done
    session.add(UserRoleMappingModel(
        email="admin@example.com", role="admin", enabled=True,
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 1
    assert state["steps"][1]["status"] == "in_progress"

    # Add allowlist → now done
    session.add(LoginAllowlistModel(
        entry="admin@example.com", enabled=True,
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 2  # org + access
    assert state["steps"][1]["status"] == "done"


def test_draft_policy_does_not_count_as_done(session):
    """A `draft` policy doesn't satisfy R001 / step 3. Only board_approved."""
    from db import AIPolicyModel
    _set_org_done(session)
    _set_user_roles_done(session)
    session.add(AIPolicyModel(
        id="policy-draft",
        title="WIP",
        status="draft",
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 2  # org + roles only
    assert state["steps"][2]["status"] == "in_progress"


def test_deleted_agent_does_not_count_as_done(session):
    """Soft-deleted agents shouldn't satisfy step 4."""
    from db import AgentModel
    _set_org_done(session)
    _set_user_roles_done(session)
    _set_ai_policy_done(session)
    session.add(AgentModel(
        id="ex-agent",
        name="Removed",
        status="deleted",
        bu="Lending",
        framework="langgraph",
    ))
    session.commit()
    state = qj.compute_journey_state(session, "first-agent-live")
    assert state["completed_count"] == 3  # org + roles + policy
    assert state["steps"][3]["status"] == "in_progress"
