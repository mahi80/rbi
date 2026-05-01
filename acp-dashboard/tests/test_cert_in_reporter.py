"""Tests for the CERT-In reporter (Day 2 of FM Sitharaman work stream).

In-memory SQLite + monkeypatched dispatch_to_webhook so we exercise
the audit-row + threshold + URL-hashing logic without actually hitting
a network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import cert_in_reporter as cir  # noqa: E402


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


def _seed_incident(s, *, severity: str = "P1", incident_type: str = "PII_LEAK"):
    from db import IncidentModel
    inc = IncidentModel(
        incident_type=incident_type,
        severity=severity,
        agent_id="agent-123",
        agent_name="Test Agent",
        bu="Lending",
        title="Test incident",
        details="A small synthetic incident for testing.",
    )
    s.add(inc)
    s.commit()
    return inc


def _seed_org(s, name="Acme Bank Ltd"):
    from db import NotificationConfigModel
    s.add(NotificationConfigModel(
        id="enterprise_config",
        slack_webhook_url=json.dumps({"organization_name": name}),
    ))
    s.commit()


# ── Payload formatting ─────────────────────────────────────────────────


def test_format_payload_carries_required_fields():
    incident = {
        "id": "INC-test",
        "incident_type": "PII_LEAK",
        "severity": "P1",
        "title": "PII exfil detected",
        "details": "Q25 fired",
        "agent_id": "a1",
        "agent_name": "Loan agent",
        "bu": "Lending",
        "status": "OPEN",
        "created_at": "2026-05-01T00:00:00",
    }
    payload = cir.format_payload(incident, organization_name="Acme Bank")
    assert payload["organization_name"] == "Acme Bank"
    assert payload["incident_id"] == "INC-test"
    assert payload["severity"] == "P1"
    assert payload["regulatory_context"]["rbi_free_ai_rec"] == "19"
    assert payload["regulatory_context"]["expected_dispatch_within_hours"] == 6


def test_format_payload_truncates_long_strings():
    """Title/details get capped so a malicious caller can't exhaust the
    receiving gateway with megabyte payloads."""
    incident = {
        "id": "INC-test",
        "title": "X" * 2000,
        "details": "Y" * 10000,
    }
    payload = cir.format_payload(incident)
    assert len(payload["title"]) <= 512
    assert len(payload["details"]) <= 4096


# ── URL hashing ────────────────────────────────────────────────────────


def test_hash_url_truncates_to_32_chars():
    h = cir._hash_url("https://cert-in.gateway.bank.com/incidents")
    assert len(h) == 32


def test_hash_url_is_deterministic():
    """Same URL → same hash; different URLs → different hashes."""
    a = cir._hash_url("https://example.com/a")
    a2 = cir._hash_url("https://example.com/a")
    b = cir._hash_url("https://example.com/b")
    assert a == a2
    assert a != b


# ── Threshold ──────────────────────────────────────────────────────────


def test_severity_threshold_default_is_p2(monkeypatch):
    monkeypatch.delenv("ACP_CERT_IN_SEVERITY_THRESHOLD", raising=False)
    assert cir._severity_threshold() == 2  # P2


def test_severity_threshold_env_override(monkeypatch):
    monkeypatch.setenv("ACP_CERT_IN_SEVERITY_THRESHOLD", "P3")
    assert cir._severity_threshold() == 3


# ── Dispatch — without webhook configured ──────────────────────────────


def test_skipped_no_webhook_records_audit_row(session, monkeypatch):
    monkeypatch.delenv("ACP_CERT_IN_WEBHOOK_URL", raising=False)
    inc = _seed_incident(session, severity="P1")
    out = cir.report_incident(session, inc.id, dispatched_by="system")
    assert out["status"] == "skipped_no_webhook"
    assert out["audit_row_id"] is not None

    # Audit row was actually persisted
    from db import IncidentReportModel
    rows = session.query(IncidentReportModel).filter_by(incident_id=inc.id).all()
    assert len(rows) == 1
    assert rows[0].status == "skipped_no_webhook"
    assert rows[0].webhook_hash is None
    assert rows[0].error_excerpt is not None  # explains why


# ── Threshold — below threshold skipped ────────────────────────────────


def test_skipped_below_threshold(session, monkeypatch):
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")
    monkeypatch.setenv("ACP_CERT_IN_SEVERITY_THRESHOLD", "P2")
    inc = _seed_incident(session, severity="P3")  # below threshold
    out = cir.report_incident(session, inc.id)
    assert out["status"] == "skipped_below_threshold"

    from db import IncidentReportModel
    row = session.query(IncidentReportModel).filter_by(incident_id=inc.id).first()
    assert row.status == "skipped_below_threshold"
    # No webhook hash because we didn't actually dispatch
    assert row.webhook_hash is None


def test_force_overrides_threshold(session, monkeypatch):
    """Operator-driven manual dispatch can over-ride the threshold."""
    # Mock the network call so we don't hit a real URL
    def _mock_dispatch(payload, url, **kwargs):
        return 200, '{"ok":true}', None
    monkeypatch.setattr(cir, "dispatch_to_webhook", _mock_dispatch)
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")
    monkeypatch.setenv("ACP_CERT_IN_SEVERITY_THRESHOLD", "P2")

    inc = _seed_incident(session, severity="P3")
    out = cir.report_incident(session, inc.id, force=True)
    assert out["status"] == "success"
    assert out["http_status"] == 200


# ── Dispatch — success / failure paths ─────────────────────────────────


def test_dispatch_success_records_2xx(session, monkeypatch):
    def _mock_dispatch(payload, url, **kwargs):
        return 202, '{"queued": true}', None
    monkeypatch.setattr(cir, "dispatch_to_webhook", _mock_dispatch)
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")

    inc = _seed_incident(session, severity="P1")
    out = cir.report_incident(session, inc.id)
    assert out["status"] == "success"
    assert out["http_status"] == 202

    from db import IncidentReportModel
    row = session.query(IncidentReportModel).filter_by(incident_id=inc.id).first()
    assert row.status == "success"
    assert row.http_status == 202
    assert row.webhook_hash is not None  # logged for audit
    assert "queued" in (row.response_excerpt or "")


def test_dispatch_failure_4xx_records_failed(session, monkeypatch):
    def _mock_dispatch(payload, url, **kwargs):
        return 401, '{"error":"unauthorized"}', None
    monkeypatch.setattr(cir, "dispatch_to_webhook", _mock_dispatch)
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")

    inc = _seed_incident(session, severity="P1")
    out = cir.report_incident(session, inc.id)
    assert out["status"] == "failed"
    assert out["http_status"] == 401


def test_dispatch_network_error_records_error_excerpt(session, monkeypatch):
    def _mock_dispatch(payload, url, **kwargs):
        return None, "", "ConnectionError: timeout"
    monkeypatch.setattr(cir, "dispatch_to_webhook", _mock_dispatch)
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")

    inc = _seed_incident(session, severity="P1")
    out = cir.report_incident(session, inc.id)
    assert out["status"] == "failed"
    assert out["http_status"] is None

    from db import IncidentReportModel
    row = session.query(IncidentReportModel).filter_by(incident_id=inc.id).first()
    assert row.error_excerpt is not None
    assert "timeout" in row.error_excerpt


# ── Org name resolution ────────────────────────────────────────────────


def test_org_name_pulled_from_enterprise_config(session, monkeypatch):
    monkeypatch.delenv("ACP_CERT_IN_WEBHOOK_URL", raising=False)
    _seed_org(session, name="HDFC Bank")
    inc = _seed_incident(session, severity="P1")
    out = cir.report_incident(session, inc.id)
    assert out["status"] == "skipped_no_webhook"

    # Verify the payload that was logged has the right org name
    from db import IncidentReportModel
    row = session.query(IncidentReportModel).filter_by(incident_id=inc.id).first()
    payload = json.loads(row.payload_json)
    assert payload["organization_name"] == "HDFC Bank"


def test_org_name_falls_back_when_no_config(session, monkeypatch):
    monkeypatch.delenv("ACP_CERT_IN_WEBHOOK_URL", raising=False)
    inc = _seed_incident(session, severity="P1")
    out = cir.report_incident(session, inc.id)
    from db import IncidentReportModel
    row = session.query(IncidentReportModel).filter_by(incident_id=inc.id).first()
    payload = json.loads(row.payload_json)
    assert payload["organization_name"] == "[Organisation]"


# ── Missing incident ───────────────────────────────────────────────────


def test_unknown_incident_returns_not_found(session):
    out = cir.report_incident(session, "INC-nonexistent")
    assert out["status"] == "incident_not_found"


# ── History query ──────────────────────────────────────────────────────


def test_history_returns_attempts_in_reverse_order(session, monkeypatch):
    """Multiple retries on the same incident are all recorded."""
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")
    inc = _seed_incident(session, severity="P1")

    # First attempt: failed
    monkeypatch.setattr(
        cir, "dispatch_to_webhook",
        lambda p, u, **kw: (500, "internal", None),
    )
    cir.report_incident(session, inc.id)

    # Second attempt: success
    monkeypatch.setattr(
        cir, "dispatch_to_webhook",
        lambda p, u, **kw: (200, "ok", None),
    )
    cir.report_incident(session, inc.id)

    history = cir.report_history_for_incident(session, inc.id)
    assert len(history) == 2
    # Most recent first
    assert history[0]["status"] == "success"
    assert history[1]["status"] == "failed"


# ── Auto-trigger on incident creation (integration shape) ──────────────


def test_p1_triggers_dispatch_p3_does_not(session, monkeypatch):
    """Threshold semantic: P1/P2 dispatch by default; P3/P4 are skipped."""
    captured = {"calls": 0}

    def _mock_dispatch(payload, url, **kwargs):
        captured["calls"] += 1
        return 200, "ok", None

    monkeypatch.setattr(cir, "dispatch_to_webhook", _mock_dispatch)
    monkeypatch.setenv("ACP_CERT_IN_WEBHOOK_URL", "https://gateway/x")
    monkeypatch.setenv("ACP_CERT_IN_SEVERITY_THRESHOLD", "P2")

    p1 = _seed_incident(session, severity="P1")
    p3 = _seed_incident(session, severity="P3", incident_type="MINOR_DRIFT")

    out_p1 = cir.report_incident(session, p1.id)
    out_p3 = cir.report_incident(session, p3.id)

    assert out_p1["status"] == "success"
    assert out_p3["status"] == "skipped_below_threshold"
    # Network call only fired once (for P1)
    assert captured["calls"] == 1
