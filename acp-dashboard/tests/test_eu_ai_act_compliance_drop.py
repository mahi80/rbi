"""Sprint 3 — tests for the eu_ai_act_compliance_drop mascot detector.

Pattern mirrors test_ai_rogue_detector.py: in-memory SQLite + ORM-driven
Base.metadata.create_all + per-test seeding.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def session():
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


def _seed_agent(s, *, agent_id, name="Lending Agent", tier="high_risk",
                bu="lending", is_test_agent=False):
    from db import AgentModel
    a = AgentModel(
        id=agent_id, name=name, status="running", bu=bu,
        framework="langgraph", agent_code=f"AG-{agent_id}",
        is_test_agent=is_test_agent,
        eu_ai_act_risk_tier=tier,
    )
    s.add(a)
    s.commit()
    return a


def _seed_assessment(s, *, agent_id, assessed_at, overall_score, gaps=None,
                     tier="high_risk"):
    from db import EuAiActAssessmentModel
    row = EuAiActAssessmentModel(
        id=f"EUAA-{agent_id}-{int(assessed_at.timestamp())}",
        agent_id=agent_id,
        tier=tier,
        overall_score=overall_score,
        fully_satisfied_count=int(overall_score * 11),
        applicable_count=11,
        articles_json="[]",
        gaps_json=json.dumps(gaps or []),
        assessed_at=assessed_at,
    )
    s.add(row)
    s.commit()
    return row


# ── Drop trigger ───────────────────────────────────────────────────────


def test_fires_high_when_score_drops_more_than_threshold(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag_loan", name="Lending Agent")
    _seed_assessment(session, agent_id="ag_loan",
                     assessed_at=now - timedelta(days=7), overall_score=0.92)
    _seed_assessment(session, agent_id="ag_loan",
                     assessed_at=now - timedelta(hours=1), overall_score=0.55,
                     gaps=[{"article": "10", "missing": ["Q14"]},
                           {"article": "12", "missing": ["Q4"]}])

    alerts = detect_eu_ai_act_compliance_drop(session, now=now)

    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_loan"
    assert a["issue_type"] == "eu_ai_act_compliance_drop"
    # 92% → 55% = 37pp drop AND below 60% floor → HIGH
    assert a["severity"] == "HIGH"
    ctx = a["context"]
    assert ctx["latest_score"] == 0.55
    assert ctx["prior_score"] == 0.92
    assert "regression" in ctx["triggers"]
    assert "below_floor" in ctx["triggers"]
    assert ctx["missing_articles"] == ["10", "12"]


def test_fires_medium_for_modest_drop(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(days=7), overall_score=0.90)
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.74)

    alerts = detect_eu_ai_act_compliance_drop(session, now=now)

    assert len(alerts) == 1
    # 90% → 74% = 16pp drop, above 70% floor → MEDIUM
    assert alerts[0]["severity"] == "MEDIUM"


def test_fires_low_when_only_floor_breach_no_big_drop(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(days=7), overall_score=0.71)
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.65)

    alerts = detect_eu_ai_act_compliance_drop(session, now=now)

    # 6pp drop is under 10pp threshold, but 65% is below 70% floor → LOW
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "LOW"
    assert "below_floor" in alerts[0]["context"]["triggers"]
    assert "regression" not in alerts[0]["context"]["triggers"]


# ── Quiet cases ────────────────────────────────────────────────────────


def test_quiet_when_score_stable_and_above_floor(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(days=7), overall_score=0.91)
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.92)

    assert detect_eu_ai_act_compliance_drop(session, now=now) == []


def test_quiet_for_non_high_risk_tier(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1", tier="limited_risk")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(days=7), overall_score=0.90,
                     tier="limited_risk")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.40,
                     tier="limited_risk")

    # limited_risk has no Articles 9-15 to regress against — detector skips
    assert detect_eu_ai_act_compliance_drop(session, now=now) == []


def test_quiet_for_unclassified_agent(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1", tier=None)
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.30)
    assert detect_eu_ai_act_compliance_drop(session, now=now) == []


def test_quiet_for_test_agents(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag_test", is_test_agent=True)
    _seed_assessment(session, agent_id="ag_test",
                     assessed_at=now - timedelta(days=7), overall_score=0.90)
    _seed_assessment(session, agent_id="ag_test",
                     assessed_at=now - timedelta(hours=1), overall_score=0.40)
    assert detect_eu_ai_act_compliance_drop(session, now=now) == []


def test_quiet_when_first_assessment_above_floor(session):
    """One assessment ever, no prior baseline, score above floor → don't fire."""
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.88)
    assert detect_eu_ai_act_compliance_drop(session, now=now) == []


def test_fires_on_first_assessment_below_floor(session):
    """Edge case — first-ever assessment is already below the floor.
    No prior to compare against, but absolute trigger fires."""
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.55)

    alerts = detect_eu_ai_act_compliance_drop(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["context"]["prior_score"] is None
    assert "below_floor" in alerts[0]["context"]["triggers"]


# ── Signature + action_cta shape ───────────────────────────────────────


def test_signature_buckets_by_hour(session):
    """Same alert called at 10:01 and 10:30 should share the signature so
    the dedup mechanism doesn't re-emit within the hour."""
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    base = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=base - timedelta(days=7), overall_score=0.91)
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=base - timedelta(hours=1), overall_score=0.50)

    a1 = detect_eu_ai_act_compliance_drop(session, now=base.replace(minute=1))[0]
    a2 = detect_eu_ai_act_compliance_drop(session, now=base.replace(minute=30))[0]
    assert a1["signature"] == a2["signature"]


def test_action_cta_includes_navigate_and_assess_and_pack(session):
    from ai_rogue_detector import detect_eu_ai_act_compliance_drop
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.50)
    alert = detect_eu_ai_act_compliance_drop(session, now=now)[0]
    actions = alert["action_cta"]
    labels = [a["label"] for a in actions]
    assert "Open EU AI Act page" in labels
    assert "Re-assess" in labels
    assert "Generate fresh pack" in labels


# ── scan_all wiring ────────────────────────────────────────────────────


def test_scan_all_includes_detector(session):
    """The detector must be registered in scan_all so the scheduler picks it up."""
    from ai_rogue_detector import scan_all
    now = datetime(2026, 4, 30, 10, 0, 0)
    _seed_agent(session, agent_id="ag1")
    _seed_assessment(session, agent_id="ag1",
                     assessed_at=now - timedelta(hours=1), overall_score=0.50)
    alerts = scan_all(session, now=now)
    issue_types = {a.get("issue_type") for a in alerts}
    assert "eu_ai_act_compliance_drop" in issue_types
