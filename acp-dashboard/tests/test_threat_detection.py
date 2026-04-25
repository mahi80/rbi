"""Tests for threat_detection.py — v55.2 hardening.

Covers:
  - PII redaction applied to title + evidence on insert
  - dedup signature stability for after-hours rule across minute boundary
  - mcp_behaviour_change dedup is keyed on last_seen_at hour
  - tool_call_abuse uses baseline-relative threshold
  - 90-day TTL prune deletes non-promoted rows
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import threat_detection  # noqa: E402
from db import (  # noqa: E402
    AgentModel, AuditModel, Base, IncidentModel,
    MCPServerTrustModel, ThreatDetectionModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _make_agent(s, *, agent_id: str = "ag", name: str = "TestBot",
                bu: str = "ops") -> AgentModel:
    a = AgentModel(
        id=agent_id, name=name, bu=bu,
        autonomy_tier="TIER_2",
        is_test_agent=False,
        canary_enabled=True,
        created_at=datetime.utcnow() - timedelta(days=30),
        governance_config_json="{}",
        policies_json="[]",
    )
    s.add(a)
    s.commit()
    return a


# ── PII redaction on insert ─────────────────────────────────────────────

def test_scan_once_redacts_pii_in_title(session, monkeypatch):
    """A rule that returns a title containing an email should land in
    threat_detections with the email masked."""
    _make_agent(session, agent_id="ag-pii")
    # Inject a fake rule that produces a PII-laden title
    sentinel = []

    def _bad_rule(s, since):
        sentinel.append("called")
        return [{
            "agent_id": "ag-pii",
            "agent_name": "operator alice@example.com",
            "title": "Tool called by alice@example.com — PAN ABCDE1234F",
            "evidence": {"contact": "ops@example.com"},
            "dedup_key": "test-pii-1",
        }]
    fake_entry = threat_detection._RuleEntry("test_pii", "AML.T9999", "P3", _bad_rule)
    monkeypatch.setattr(threat_detection, "_REGISTRY", [fake_entry])

    summary = threat_detection.scan_once(session)
    assert sentinel == ["called"]
    assert summary["inserted"] == 1
    row = session.query(ThreatDetectionModel).first()
    assert row is not None
    assert "alice@example.com" not in row.title
    assert "[email]" in row.title
    assert "ABCDE1234F" not in row.title
    assert "[pan]" in row.title
    # evidence stored as redacted JSON string
    assert "ops@example.com" not in row.evidence_json
    assert "[email]" in row.evidence_json


# ── after-hours dedup stability ─────────────────────────────────────────

def test_after_hours_dedup_stable_across_minute_boundary(session, monkeypatch):
    """Same audit row scanned in two consecutive ticks must produce the
    same dedup key even when the row's seconds straddle a minute change.
    Pre-v55.2 the strftime('%Y%m%d%H%M') key flipped on minute crossing."""
    # Force "now" outside business hours (UTC) so the rule fires.
    fake_now = datetime(2026, 4, 26, 23, 0, 30)  # 23:00:30 UTC = 04:30 IST → after hours
    _make_agent(session, agent_id="ag-fin", name="FinBot")
    # Audit row at 22:59:55 — 35s before fake_now.
    audit_at = datetime(2026, 4, 26, 22, 59, 55)
    session.add(AuditModel(
        id="aud-1", agent_id="ag-fin", tool_name="transfer_funds",
        allowed=True, sandbox_run_id=None, created_at=audit_at,
    ))
    session.commit()

    class _Frozen(datetime):
        @classmethod
        def utcnow(cls):
            return fake_now
    monkeypatch.setattr(threat_detection, "datetime", _Frozen)

    candidates = threat_detection._after_hours_financial(
        session, fake_now - timedelta(minutes=5),
    )
    assert len(candidates) == 1
    key1 = candidates[0]["dedup_key"]

    # Run again 60s later — same audit row, but the wall-clock minute changed.
    later_now = datetime(2026, 4, 26, 23, 1, 30)

    class _Frozen2(datetime):
        @classmethod
        def utcnow(cls):
            return later_now
    monkeypatch.setattr(threat_detection, "datetime", _Frozen2)

    candidates2 = threat_detection._after_hours_financial(
        session, later_now - timedelta(minutes=5),
    )
    assert len(candidates2) == 1
    assert candidates2[0]["dedup_key"] == key1, "dedup must be stable across ticks"


# ── mcp_behaviour_change dedup keyed on last_seen_at ────────────────────

def test_mcp_dedup_changes_when_last_seen_advances(session):
    """Same drifted MCP refire only when last_seen_at hour bucket changes."""
    _make_agent(session, agent_id="ag-mcp")
    base = datetime(2026, 4, 26, 10, 5, 0)
    session.add(MCPServerTrustModel(
        id="mcp-1", agent_id="ag-mcp", mcp_url="https://example.com/sse",
        status="drifted", first_seen_at=base, last_seen_at=base,
    ))
    session.commit()

    cands1 = threat_detection._mcp_behaviour_change(session, base)
    assert len(cands1) == 1
    key1 = cands1[0]["dedup_key"]

    # Advance last_seen_at by 30 min (still in 10:00 bucket) — key stable
    row = session.query(MCPServerTrustModel).first()
    row.last_seen_at = base + timedelta(minutes=30)
    session.commit()
    cands2 = threat_detection._mcp_behaviour_change(session, base)
    assert cands2[0]["dedup_key"] == key1

    # Advance last_seen_at by 90 min (into 11:00 bucket) — key changes
    row.last_seen_at = base + timedelta(minutes=90)
    session.commit()
    cands3 = threat_detection._mcp_behaviour_change(session, base)
    assert cands3[0]["dedup_key"] != key1


# ── tool_call_abuse baseline-relative ───────────────────────────────────

def test_tool_call_abuse_uses_baseline_threshold(session):
    """If the agent's 24h baseline is high (heavy tool user), 60/min
    should NOT alert. If baseline is near-zero, 60/min DOES alert.

    With TOOL_CALL_ABUSE_FLOOR=50 and ratio=5x, an agent with baseline
    ~20/min (28800/24h/60) has threshold=100 → 60 hits doesn't fire.
    An agent with baseline ~0 has threshold=50 → 60 hits fires.
    """
    _make_agent(session, agent_id="ag-heavy")
    _make_agent(session, agent_id="ag-quiet")
    now = datetime.utcnow()
    one_day_ago = now - timedelta(hours=24)
    one_min = now - timedelta(seconds=30)

    # Heavy agent: 28800 audit rows in last 24h → baseline 20/min →
    # threshold = max(50, 5*20) = 100. We'll only give it 60 hits in
    # the last minute → no alert.
    for i in range(28800):
        session.add(AuditModel(
            id=f"h-{i}", agent_id="ag-heavy", tool_name="search",
            allowed=True, sandbox_run_id=None,
            created_at=one_day_ago + timedelta(seconds=i * 3),
        ))
    for i in range(60):
        session.add(AuditModel(
            id=f"hr-{i}", agent_id="ag-heavy", tool_name="search",
            allowed=True, sandbox_run_id=None, created_at=one_min,
        ))

    # Quiet agent: zero baseline. 60 hits in last min → threshold 50 → fires.
    for i in range(60):
        session.add(AuditModel(
            id=f"q-{i}", agent_id="ag-quiet", tool_name="search",
            allowed=True, sandbox_run_id=None, created_at=one_min,
        ))
    session.commit()

    cands = threat_detection._tool_call_abuse(session, now - timedelta(minutes=5))
    flagged = {c["agent_id"] for c in cands}
    assert "ag-quiet" in flagged
    assert "ag-heavy" not in flagged


# ── TTL prune ───────────────────────────────────────────────────────────

def test_scan_once_prunes_old_non_promoted_rows(session, monkeypatch):
    """Rows older than TTL_DAYS with status != 'promoted' get deleted.
    Promoted rows survive forever to preserve the audit trail."""
    monkeypatch.setattr(threat_detection, "_REGISTRY", [])  # don't generate new rows
    now = datetime.utcnow()
    very_old = now - timedelta(days=threat_detection.TTL_DAYS + 5)
    fresh = now - timedelta(days=1)

    session.add(ThreatDetectionModel(
        id="DET-old-open", rule_id="r", agent_id="a",
        severity="P3", title="t", evidence_json="{}",
        status="open", created_at=very_old, updated_at=very_old,
        dedup_signature="s1",
    ))
    session.add(ThreatDetectionModel(
        id="DET-old-promoted", rule_id="r", agent_id="a",
        severity="P3", title="t", evidence_json="{}",
        status="promoted", created_at=very_old, updated_at=very_old,
        dedup_signature="s2",
    ))
    session.add(ThreatDetectionModel(
        id="DET-fresh", rule_id="r", agent_id="a",
        severity="P3", title="t", evidence_json="{}",
        status="open", created_at=fresh, updated_at=fresh,
        dedup_signature="s3",
    ))
    session.commit()

    summary = threat_detection.scan_once(session)
    assert summary["ttl_pruned"] == 1
    surviving_ids = {r.id for r in session.query(ThreatDetectionModel).all()}
    assert surviving_ids == {"DET-old-promoted", "DET-fresh"}
