"""v55.5 — multi-BU awareness tests.

Every detector context now carries `bu`; morning digest aggregates
`by_bu` across the window so operators can see which BUs absorbed the
noise.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import ai_rogue_detector  # noqa: E402
from db import (  # noqa: E402
    AgentModel, Base, IncidentModel, MascotAlertModel, ThreatDetectionModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


# ── _agent_bu helper ────────────────────────────────────────────────────

def test_agent_bu_resolves_from_model_or_id(session):
    a = AgentModel(id="ag-1", name="X", bu="banking",
                   is_test_agent=False, canary_enabled=True,
                   governance_config_json="{}", policies_json="[]")
    session.add(a)
    session.commit()
    assert ai_rogue_detector._agent_bu(a) == "banking"
    assert ai_rogue_detector._agent_bu("ag-1", session) == "banking"
    assert ai_rogue_detector._agent_bu("nonexistent", session) == ""
    assert ai_rogue_detector._agent_bu("", session) == ""


# ── BU on heartbeat alert ───────────────────────────────────────────────

def test_heartbeat_alert_carries_bu(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    session.add(AgentModel(
        id="ag-hb", name="HBBot", bu="lending", status="running",
        last_heartbeat=now - timedelta(minutes=10),
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
        created_at=now - timedelta(days=30),
    ))
    session.commit()
    alerts = ai_rogue_detector.detect_heartbeat_silence(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["context"]["bu"] == "lending"


# ── BU on fresh_incident alert (uses inc.bu directly) ──────────────────

def test_fresh_incident_alert_uses_incident_bu_when_set(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    session.add(IncidentModel(
        id="INC-bu", incident_type="PII_LEAK", severity="P1",
        agent_id="ag-x", agent_name="X", bu="wealth",
        status="OPEN", created_at=now - timedelta(minutes=5),
    ))
    session.commit()
    alerts = ai_rogue_detector.detect_fresh_incidents(session, now=now)
    assert alerts and alerts[0]["context"]["bu"] == "wealth"


def test_fresh_incident_falls_back_to_agent_bu(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    session.add(AgentModel(
        id="ag-fb", name="FBBot", bu="securities",
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
    ))
    session.add(IncidentModel(
        id="INC-fb", incident_type="PII_LEAK", severity="P1",
        agent_id="ag-fb", agent_name="FBBot", bu="",  # not set on incident
        status="OPEN", created_at=now - timedelta(minutes=5),
    ))
    session.commit()
    alerts = ai_rogue_detector.detect_fresh_incidents(session, now=now)
    assert alerts and alerts[0]["context"]["bu"] == "securities"


# ── BU on threat_detection bridge alert ────────────────────────────────

def test_threat_detection_alert_carries_bu(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    session.add(AgentModel(
        id="ag-td", name="TDBot", bu="banking",
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
    ))
    session.add(ThreatDetectionModel(
        id="DET-bu", rule_id="r", agent_id="ag-td", agent_name="TDBot",
        severity="P1", atlas_technique="AML.T0044",
        title="t", evidence_json="{}",
        status="open", created_at=now - timedelta(minutes=2),
        updated_at=now - timedelta(minutes=2), dedup_signature="dx",
    ))
    session.commit()
    alerts = ai_rogue_detector.detect_threat_detections_open(session, now=now)
    assert alerts and alerts[0]["context"]["bu"] == "banking"


# ── Morning digest aggregates by_bu ────────────────────────────────────

def test_morning_digest_aggregates_by_bu(session):
    from ai_rogue_detector import generate_morning_digest, _digest_window_start
    now = datetime(2026, 4, 26, 7, 30, 0)
    window = _digest_window_start(now)

    def _alert(idx: int, bu: str, severity: str = "HIGH",
               issue: str = "heartbeat_silence"):
        return MascotAlertModel(
            id=f"a-{idx}", severity=severity, issue_type=issue,
            agent_id=f"ag-{idx}",
            title="t", message="m",
            action_cta_json="[]",
            context_json=json.dumps({"bu": bu}),
            signature=f"sig-{idx}",
            created_at=window + timedelta(hours=2, minutes=idx),
        )

    # 3 banking, 2 lending, 1 with empty bu (rolls into "other")
    for i in range(3):
        session.add(_alert(i, "banking"))
    for i in range(3, 5):
        session.add(_alert(i, "lending"))
    session.add(_alert(5, ""))  # falls into "other"
    # Out-of-window — must NOT affect rollup
    session.add(_alert(6, "banking").__class__(
        id="old", severity="HIGH", issue_type="heartbeat_silence",
        agent_id="x", title="t", message="m", action_cta_json="[]",
        context_json=json.dumps({"bu": "wealth"}),
        signature="sig-old",
        created_at=window - timedelta(hours=2),
    ))
    session.commit()

    digest = generate_morning_digest(session, now=now)
    assert digest is not None
    by_bu = digest["context"]["by_bu"]
    assert by_bu == {"banking": 3, "lending": 2, "other": 1}
    # Message line should mention the top BUs
    assert "banking" in digest["message"]
    assert "lending" in digest["message"]
    # Out-of-window wealth must not leak in
    assert "wealth" not in by_bu


def test_morning_digest_no_by_bu_clause_when_empty(session):
    """Sanity — if no alerts, generate_morning_digest returns None (it's
    the early-return path). by_bu only appears when there are alerts."""
    from ai_rogue_detector import generate_morning_digest
    now = datetime(2026, 4, 26, 7, 30, 0)
    assert generate_morning_digest(session, now=now) is None
