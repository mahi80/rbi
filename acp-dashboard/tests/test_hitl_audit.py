"""HITL approval decisions land in the audit chain (AEGIS roadmap 0.2).

Before: the approve/reject endpoints called a non-existent
``agent_store.log_audit`` behind ``hasattr`` — no human decision was ever
audited. In-memory SQLite, no app startup.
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

import hitl_audit  # noqa: E402
from db import ApprovalModel, AuditModel, Base  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine, future=True)()
    yield s
    s.close()


def _approval(session, **overrides):
    defaults = dict(
        id="apr_aegis01", agent_id="ag-soc", agent_name="aegis-soc-orchestrator", bu="Security",
        action="block -> 203.0.113.7", args_json=json.dumps({"alert_id": "web-001", "action_type": "block"}),
        tier="TIER_2", status="pending", created_at=datetime.utcnow(),
    )
    defaults.update(overrides)
    a = ApprovalModel(**defaults)
    session.add(a)
    session.commit()
    return a


def test_approve_writes_an_allowed_audit_row_with_rationale(session):
    a = _approval(session)
    a.status = "approved"
    row = hitl_audit.record_decision(
        session, a, decision="approved", decided_by="ciso@bank.in", role="ciso",
        rationale="Confirmed credential stuffing from this ASN; block for 1h",
    )
    session.commit()
    stored = session.query(AuditModel).one()
    assert stored.id == row.id
    assert stored.tool_name == "HITL_APPROVAL_GRANTED" and stored.allowed is True
    assert stored.agent_id == "ag-soc" and stored.bu == "Security" and stored.user_role == "ciso"
    assert "ciso@bank.in" in stored.reason and "credential stuffing" in stored.reason
    assert stored.span_type == "hitl_approval"
    payload = json.loads(stored.args_json)
    assert payload["approval_id"] == "apr_aegis01" and payload["decision"] == "approved"
    assert payload["args"]["alert_id"] == "web-001" and payload["action"] == "block -> 203.0.113.7"


def test_reject_writes_a_denied_row_and_marks_missing_rationale(session):
    a = _approval(session, id="apr_aegis02")
    a.status = "rejected"
    hitl_audit.record_decision(session, a, decision="rejected", decided_by="Local User")
    session.commit()
    stored = session.query(AuditModel).one()
    assert stored.tool_name == "HITL_APPROVAL_REJECTED" and stored.allowed is False
    assert "(none provided)" in stored.reason
    assert json.loads(stored.args_json)["rationale"] == ""


def test_rationale_is_capped_and_bad_args_do_not_block_the_row(session):
    a = _approval(session, id="apr_aegis03", args_json="{not json")
    hitl_audit.record_decision(
        session, a, decision="approved", decided_by="x", rationale="r" * 2000,
    )
    session.commit()
    stored = session.query(AuditModel).one()
    payload = json.loads(stored.args_json)
    assert len(payload["rationale"]) == 500
    assert "_unparsed" in payload["args"]


def test_unknown_decision_is_refused(session):
    a = _approval(session, id="apr_aegis04")
    with pytest.raises(ValueError):
        hitl_audit.record_decision(session, a, decision="maybe", decided_by="x")
