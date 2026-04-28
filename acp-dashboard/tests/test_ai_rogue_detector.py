"""Tests for ai_rogue_detector — v54.0 Mythos rogue scanner.

Uses an in-memory SQLite engine + Base.metadata.create_all to mount the
real ORM models without running Alembic. Each test seeds synthetic rows
and asserts the detector emits (or doesn't emit) the right alert.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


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


def _make_agent(
    s, *, agent_id: str, name: str, status: str = "running",
    last_heartbeat: datetime | None = None, sub_agents: list[dict] | None = None,
    cost_usd: float = 0.0, agent_code: str | None = None,
    is_test_agent: bool = False,
):
    from db import AgentModel
    a = AgentModel(
        id=agent_id, name=name, status=status,
        last_heartbeat=last_heartbeat,
        sub_agents_json=json.dumps(sub_agents or []),
        cost_usd=cost_usd,
        agent_code=agent_code,
        is_test_agent=is_test_agent,
        bu="ops", framework="langgraph",
    )
    s.add(a)
    s.commit()
    return a


# ── Detector 1: heartbeat silence ───────────────────────────────────────

def test_heartbeat_silence_flags_running_agent_with_stale_heartbeat(session):
    from ai_rogue_detector import detect_heartbeat_silence
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_silent", name="GhostBot", status="running",
                last_heartbeat=now - timedelta(seconds=600))  # 10 min stale → HIGH
    _make_agent(session, agent_id="ag_fresh", name="LiveBot", status="running",
                last_heartbeat=now - timedelta(seconds=15))  # fresh → ignored
    _make_agent(session, agent_id="ag_idle", name="IdleBot", status="idle",
                last_heartbeat=now - timedelta(hours=2))  # not running → ignored

    alerts = detect_heartbeat_silence(session, now=now)

    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_silent"
    assert a["issue_type"] == "heartbeat_silence"
    assert a["severity"] == "HIGH"  # 600s gap → HIGH bucket
    assert a["signature"] == "heartbeat_silence:ag_silent"
    # action_cta has Pause + Kill wired with agent_id
    actions = a["action_cta"]
    assert any(act.get("action") == "pause_agent" and act.get("agent_id") == "ag_silent"
               for act in actions)


def test_heartbeat_silence_skips_test_agents(session):
    from ai_rogue_detector import detect_heartbeat_silence
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_test", name="TestBot", status="running",
                last_heartbeat=now - timedelta(minutes=20),
                is_test_agent=True)
    alerts = detect_heartbeat_silence(session, now=now)
    assert alerts == []


def test_heartbeat_severity_scales_with_gap(session):
    from ai_rogue_detector import detect_heartbeat_silence
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_med", name="MedBot", status="running",
                last_heartbeat=now - timedelta(seconds=120))  # 2m → MEDIUM
    _make_agent(session, agent_id="ag_crit", name="CritBot", status="running",
                last_heartbeat=now - timedelta(minutes=20))  # 20m → CRITICAL
    alerts = {a["agent_id"]: a["severity"] for a in detect_heartbeat_silence(session, now=now)}
    assert alerts["ag_med"] == "MEDIUM"
    assert alerts["ag_crit"] == "CRITICAL"


# ── Detector 2: fresh incidents ─────────────────────────────────────────

def test_fresh_incidents_flags_recent_p1_p2(session):
    from ai_rogue_detector import detect_fresh_incidents
    from db import IncidentModel
    now = datetime(2026, 4, 26, 12, 0, 0)

    # P1 fresh, OPEN → CRITICAL
    session.add(IncidentModel(
        id="INC-1", incident_type="PII_LEAK", severity="P1",
        agent_id="ag_a", agent_name="AgentA", title="PII leak",
        status="OPEN", created_at=now - timedelta(minutes=2),
    ))
    # P2 fresh, INVESTIGATING → HIGH
    session.add(IncidentModel(
        id="INC-2", incident_type="DRIFT", severity="P2",
        agent_id="ag_b", agent_name="AgentB", title="Drift",
        status="INVESTIGATING", created_at=now - timedelta(minutes=10),
    ))
    # P1 already resolved → ignored
    session.add(IncidentModel(
        id="INC-3", incident_type="PII_LEAK", severity="P1",
        agent_id="ag_c", title="Old PII",
        status="RESOLVED", created_at=now - timedelta(minutes=5),
    ))
    # P3 fresh → ignored (only P1/P2)
    session.add(IncidentModel(
        id="INC-4", incident_type="DRIFT", severity="P3",
        agent_id="ag_d", title="Minor",
        status="OPEN", created_at=now - timedelta(minutes=3),
    ))
    # P1 stale (>15 min) → ignored
    session.add(IncidentModel(
        id="INC-5", incident_type="PII_LEAK", severity="P1",
        agent_id="ag_e", title="Stale",
        status="OPEN", created_at=now - timedelta(minutes=30),
    ))
    session.commit()

    alerts = detect_fresh_incidents(session, now=now)
    sev = {a["context"]["incident_id"]: a["severity"] for a in alerts}
    assert sev == {"INC-1": "CRITICAL", "INC-2": "HIGH"}


# ── Detector 3: control spike ───────────────────────────────────────────

def test_control_spike_detects_3x_burst(session):
    from ai_rogue_detector import detect_control_spike
    from db import IncidentModel
    now = datetime(2026, 4, 26, 12, 0, 0)

    # Current 10-min window: 6 incidents on (ag_x, PII_LEAK)
    for i in range(6):
        session.add(IncidentModel(
            id=f"CUR-{i}", incident_type="PII_LEAK", severity="P3",
            agent_id="ag_x", title="cur", status="OPEN",
            created_at=now - timedelta(minutes=2),
        ))
    # Baseline 24h ago, same window length: 1 incident → ratio 6x
    session.add(IncidentModel(
        id="BASE-1", incident_type="PII_LEAK", severity="P3",
        agent_id="ag_x", title="baseline", status="RESOLVED",
        created_at=now - timedelta(hours=24, minutes=2),
    ))
    # Different agent, only 2 incidents → below min_count(3)
    for i in range(2):
        session.add(IncidentModel(
            id=f"OTHER-{i}", incident_type="DRIFT", severity="P3",
            agent_id="ag_y", title="quiet", status="OPEN",
            created_at=now - timedelta(minutes=3),
        ))
    session.commit()

    alerts = detect_control_spike(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_x"
    assert a["context"]["incident_type"] == "PII_LEAK"
    assert a["context"]["current_count"] == 6
    assert a["context"]["baseline_count"] == 1
    assert a["context"]["ratio"] >= 3.0
    assert a["severity"] in ("CRITICAL", "HIGH")
    assert a["signature"] == "control_spike:ag_x:PII_LEAK"


def test_control_spike_below_threshold_is_silent(session):
    from ai_rogue_detector import detect_control_spike
    from db import IncidentModel
    now = datetime(2026, 4, 26, 12, 0, 0)
    # 3 current vs 2 baseline → 1.5x, under threshold
    for i in range(3):
        session.add(IncidentModel(
            id=f"CUR-{i}", incident_type="DRIFT", severity="P3",
            agent_id="ag_z", title="x", status="OPEN",
            created_at=now - timedelta(minutes=4),
        ))
    for i in range(2):
        session.add(IncidentModel(
            id=f"BASE-{i}", incident_type="DRIFT", severity="P3",
            agent_id="ag_z", title="x", status="OPEN",
            created_at=now - timedelta(hours=24, minutes=4),
        ))
    session.commit()
    alerts = detect_control_spike(session, now=now, ratio_threshold=3.0)
    assert alerts == []


# ── Detector 4: budget runaway ──────────────────────────────────────────

def test_budget_runaway_detects_2x_burn(session):
    from ai_rogue_detector import detect_budget_runaway
    from db import TraceSpanModel
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_burn", name="BurnBot", status="running")

    # Recent 60 min: $5
    for i in range(5):
        session.add(TraceSpanModel(
            id=f"recent-{i}", trace_id=f"t{i}", agent_id="ag_burn",
            cost_usd=1.0, started_at=now - timedelta(minutes=10),
        ))
    # 24h baseline including recent: $24 total → $1/h average
    # We need extra historical span so baseline_hourly = ($24 - 5) / 24 ≈ $0.79/h is wrong;
    # baseline_hourly = $24 / 24 = $1/h, recent = $5 → ratio 5x.
    for i in range(19):
        session.add(TraceSpanModel(
            id=f"hist-{i}", trace_id=f"th{i}", agent_id="ag_burn",
            cost_usd=1.0, started_at=now - timedelta(hours=10, minutes=i),
        ))
    session.commit()

    alerts = detect_budget_runaway(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_burn"
    assert a["context"]["ratio"] >= 2.0
    assert a["severity"] in ("CRITICAL", "HIGH", "MEDIUM")
    assert a["signature"] == "budget_runaway:ag_burn"


def test_budget_runaway_ignores_dust(session):
    from ai_rogue_detector import detect_budget_runaway
    from db import TraceSpanModel
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_dust", name="DustBot", status="running")
    session.add(TraceSpanModel(
        id="dust-1", trace_id="t1", agent_id="ag_dust",
        cost_usd=0.001, started_at=now - timedelta(minutes=10),
    ))
    session.commit()
    alerts = detect_budget_runaway(session, now=now)
    assert alerts == []  # below min_recent_usd=0.10


# ── Detector 5: undeclared sub-agent ────────────────────────────────────

def test_undeclared_subagent_flags_cross_agent_invocation(session):
    from ai_rogue_detector import detect_undeclared_subagent
    from db import AuditModel
    now = datetime(2026, 4, 26, 12, 0, 0)

    _make_agent(session, agent_id="ag_parent", name="ParentBot",
                sub_agents=[{"name": "ResearchAgent", "tier": "TIER_2"}])
    _make_agent(session, agent_id="ag_shadow", name="ShadowAgent",
                agent_code="SHADOW-01")

    # Declared call → ignored
    session.add(AuditModel(
        id="aud-1", agent_id="ag_parent", tool_name="ResearchAgent_search",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    # Cross-agent invocation matching ag_shadow's name → flagged
    session.add(AuditModel(
        id="aud-2", agent_id="ag_parent", tool_name="invoke_ShadowAgent",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    # Plain tool_call not matching any agent → ignored
    session.add(AuditModel(
        id="aud-3", agent_id="ag_parent", tool_name="http_get",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    session.commit()

    alerts = detect_undeclared_subagent(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_parent"
    assert "ShadowAgent" in a["context"]["tool_name"]
    assert a["context"]["looks_like_agent_id"] == "ag_shadow"
    assert a["severity"] == "HIGH"


# ── scan_all integration ────────────────────────────────────────────────

def test_scan_all_runs_every_detector(session):
    """scan_all should never raise, and merges results from all five
    detectors. Empty DB → empty list."""
    from ai_rogue_detector import scan_all
    now = datetime(2026, 4, 26, 12, 0, 0)
    assert scan_all(session, now=now) == []


def test_scan_all_returns_dicts_with_expected_keys(session):
    """Sanity — every alert in scan_all output has the canonical
    keys, regardless of which detectors fired.

    v57.0: scan_all also runs the daily threat-intel pulse, which
    surfaces an INFO alert for any non-test agent matching the
    advisory feed. The original test asserted len==1 (heartbeat
    only); now it accepts ≥1 (heartbeat + intel pulse) and checks
    the canonical-key invariant on every alert.
    """
    from ai_rogue_detector import scan_all
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_silent", name="Silent", status="running",
                last_heartbeat=now - timedelta(minutes=20))
    alerts = scan_all(session, now=now)
    assert len(alerts) >= 1
    required = {"severity", "issue_type", "agent_id", "title", "message",
                "action_cta", "signature", "context"}
    issue_types = {a["issue_type"] for a in alerts}
    assert "heartbeat_silence" in issue_types
    for a in alerts:
        missing = required - set(a.keys())
        assert not missing, f"alert missing keys {missing}: {a}"


# ── v59.7: Q20/Q25/Q26/Q27/Q36 enforcement-event detector ──────────────


def _seed_audit_row(session, *, tool_name: str, agent_id: str, reason: str = "",
                    allowed: bool = False, created_at: datetime | None = None):
    """Synthesize one audit_log row from the perspective of a Q-wrapper."""
    from db import AuditModel
    row = AuditModel(
        id=f"a_{tool_name.replace('.', '_')}_{agent_id}_{int((created_at or datetime.utcnow()).timestamp() * 1000) % 100000}",
        agent_id=agent_id,
        tool_name=tool_name,
        bu="lending",
        allowed=allowed,
        reason=reason,
        span_type="control_decision",
        created_at=created_at or datetime.utcnow(),
    )
    session.add(row)
    session.commit()
    return row


def test_q5_detector_synthesizes_pii_blocked_alert(session):
    from ai_rogue_detector import detect_q20q25q26q27q36_signals
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_loan", name="LoanBot")
    _seed_audit_row(
        session,
        tool_name="q25_pii.block",
        agent_id="ag_loan",
        reason="2 SSN, 1 EMAIL in tool_output; risk=0.97",
        created_at=now - timedelta(minutes=5),
    )

    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    pii = [a for a in alerts if a["issue_type"] == "pii_blocked"]
    assert len(pii) == 1
    assert pii[0]["severity"] == "CRITICAL"
    assert pii[0]["agent_id"] == "ag_loan"
    assert "LoanBot" in pii[0]["title"]
    assert "blocked PII output" in pii[0]["message"]
    assert pii[0]["context"]["control_q"] == "Q25"
    # Quick action to the DLP page is wired
    assert any(a.get("href") == "/dlp" for a in pii[0]["action_cta"])


def test_q5_detector_dedups_within_one_day(session):
    """Three q25_pii.block rows for the same agent in the same day must
    collapse into one Watch tab card — Q's job is to summarize, not echo."""
    from ai_rogue_detector import detect_q20q25q26q27q36_signals
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_dup", name="DupBot")
    for i in range(3):
        _seed_audit_row(
            session,
            tool_name="q25_pii.block",
            agent_id="ag_dup",
            reason=f"detection #{i}",
            created_at=now - timedelta(minutes=i + 1),
        )
    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    assert len(alerts) == 1


def test_q5_detector_skips_q26_allow_rows(session):
    """q26_residency emits both allow + block rows. Q narrates only the
    blocks; allows would generate continuous low-severity noise."""
    from ai_rogue_detector import detect_q20q25q26q27q36_signals
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_in", name="InBot")
    # Allow row — must NOT generate an alert
    _seed_audit_row(
        session, tool_name="q26_residency.check_endpoint",
        agent_id="ag_in", allowed=True, reason="endpoint OK",
        created_at=now - timedelta(minutes=2),
    )
    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    assert all(a["issue_type"] != "residency_blocked" for a in alerts)

    # Now add a block row — should generate exactly one alert
    _seed_audit_row(
        session, tool_name="q26_residency.check_endpoint",
        agent_id="ag_in", allowed=False, reason="EU agent calling US S3 endpoint",
        created_at=now - timedelta(minutes=1),
    )
    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    blocked = [a for a in alerts if a["issue_type"] == "residency_blocked"]
    assert len(blocked) == 1
    assert blocked[0]["severity"] == "CRITICAL"


def test_q5_detector_handles_q27_incident_paged(session):
    from ai_rogue_detector import detect_q20q25q26q27q36_signals
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_p1", name="P1Bot")
    _seed_audit_row(
        session, tool_name="q27_incident.report",
        agent_id="ag_p1", reason="P1 PII_LEAK auto-page → slack + email",
        created_at=now - timedelta(minutes=3),
    )
    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    inc = [a for a in alerts if a["issue_type"] == "incident_paged"]
    assert len(inc) == 1
    assert inc[0]["severity"] == "HIGH"
    assert any(a.get("href") == "/incidents" for a in inc[0]["action_cta"])


def test_q5_detector_handles_q36_mcp_drift(session):
    from ai_rogue_detector import detect_q20q25q26q27q36_signals
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_mcp", name="MCPBot")
    _seed_audit_row(
        session, tool_name="q36_mcp_trust.drift",
        agent_id="ag_mcp",
        reason="manifest sha256 changed: a1b2... → c3d4...",
        created_at=now - timedelta(minutes=2),
    )
    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    mcp = [a for a in alerts if a["issue_type"] == "mcp_drift"]
    assert len(mcp) == 1
    assert mcp[0]["severity"] == "CRITICAL"
    assert mcp[0]["context"]["control_q"] == "Q36"


def test_q5_detector_skips_old_rows(session):
    """Rows older than the 30-min lookback window must not generate alerts."""
    from ai_rogue_detector import detect_q20q25q26q27q36_signals
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_old", name="OldBot")
    _seed_audit_row(
        session, tool_name="q25_pii.block",
        agent_id="ag_old", reason="ancient",
        created_at=now - timedelta(hours=2),
    )
    alerts = detect_q20q25q26q27q36_signals(session, now=now)
    assert all(a["issue_type"] != "pii_blocked" for a in alerts)


def test_scan_all_includes_q5_detector_output(session):
    """Regression: scan_all must invoke the new detector so v59.7
    enforcement events surface alongside the rest."""
    from ai_rogue_detector import scan_all
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_scan", name="ScanBot")
    _seed_audit_row(
        session, tool_name="q25_pii.block",
        agent_id="ag_scan", reason="seeded for scan_all integration test",
        created_at=now - timedelta(minutes=3),
    )
    issue_types = {a["issue_type"] for a in scan_all(session, now=now)}
    assert "pii_blocked" in issue_types


# ── v59.7: audit_chain_break detector ──────────────────────────────────


def test_audit_chain_break_emits_critical_when_verify_returns_broken(session, monkeypatch):
    """Q narrates regulator-facing chain-tamper events. Mock the
    verifier to return one intact partition + one broken partition;
    detector must emit exactly one CRITICAL alert for the broken one.
    """
    from ai_rogue_detector import detect_audit_chain_break
    import audit_chain

    monkeypatch.setattr(
        audit_chain, "list_partitions",
        lambda s: ["bu:lending", "bu:treasury"],
    )

    def fake_verify(s, partition, from_dt=None, to_dt=None):
        if partition == "bu:lending":
            return {
                "partition": partition,
                "chain_intact": False,
                "rows_verified": 142,
                "broken_at": "audit_xyz_789",
                "checkpoints": [],
                "first_row_id": "audit_aaa_001",
                "last_row_id": "audit_zzz_999",
                "chain_version": "v1.0",
                "legacy_rows_skipped": 0,
            }
        return {
            "partition": partition,
            "chain_intact": True,
            "rows_verified": 50,
            "broken_at": None,
            "checkpoints": [],
            "first_row_id": None,
            "last_row_id": None,
            "chain_version": "v1.0",
            "legacy_rows_skipped": 0,
        }

    monkeypatch.setattr(audit_chain, "verify_partition", fake_verify)

    now = datetime(2026, 4, 28, 12, 0, 0)
    alerts = detect_audit_chain_break(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["severity"] == "CRITICAL"
    assert a["issue_type"] == "audit_chain_break"
    assert a["agent_id"] is None  # platform-level
    assert "bu:lending" in a["title"]
    assert "audit_xyz_789" in a["message"]
    assert a["context"]["broken_at"] == "audit_xyz_789"
    assert a["context"]["partition"] == "bu:lending"
    assert "audit_chain_break:bu:lending" in a["signature"]


def test_audit_chain_break_silent_when_all_partitions_intact(session, monkeypatch):
    """Healthy chains → zero alerts. Q only speaks when something's wrong."""
    from ai_rogue_detector import detect_audit_chain_break
    import audit_chain

    monkeypatch.setattr(
        audit_chain, "list_partitions",
        lambda s: ["bu:lending", "global"],
    )
    monkeypatch.setattr(
        audit_chain, "verify_partition",
        lambda s, partition, from_dt=None, to_dt=None: {
            "partition": partition, "chain_intact": True,
            "rows_verified": 0, "broken_at": None, "checkpoints": [],
            "first_row_id": None, "last_row_id": None,
            "chain_version": "v1.0", "legacy_rows_skipped": 0,
        },
    )
    alerts = detect_audit_chain_break(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert alerts == []


def test_audit_chain_break_signature_dedups_per_iso_week(session, monkeypatch):
    """Two ticks in the same ISO week with the same broken partition
    must produce the same signature so _persist_rogue_alerts dedups."""
    from ai_rogue_detector import detect_audit_chain_break
    import audit_chain

    monkeypatch.setattr(audit_chain, "list_partitions", lambda s: ["bu:lending"])
    monkeypatch.setattr(
        audit_chain, "verify_partition",
        lambda s, partition, from_dt=None, to_dt=None: {
            "partition": partition, "chain_intact": False,
            "rows_verified": 1, "broken_at": "row_X",
            "checkpoints": [], "first_row_id": "x", "last_row_id": "x",
            "chain_version": "v1.0", "legacy_rows_skipped": 0,
        },
    )
    # Two ticks 1 hour apart — same ISO week
    alerts1 = detect_audit_chain_break(session, now=datetime(2026, 4, 28, 12, 0, 0))
    alerts2 = detect_audit_chain_break(session, now=datetime(2026, 4, 28, 13, 0, 0))
    assert alerts1[0]["signature"] == alerts2[0]["signature"]


# ── v59.7: license + seat health detector ─────────────────────────────


def test_license_severity_helpers():
    """Pure-function helpers — no DB required."""
    from ai_rogue_detector import (
        _license_severity_for_expiry, _license_severity_for_seats,
    )
    assert _license_severity_for_expiry(2) == "CRITICAL"
    assert _license_severity_for_expiry(7) == "HIGH"
    assert _license_severity_for_expiry(20) == "MEDIUM"
    assert _license_severity_for_expiry(60) == "INFO"
    assert _license_severity_for_seats(95, 100) == "CRITICAL"
    assert _license_severity_for_seats(91, 100) == "HIGH"
    assert _license_severity_for_seats(82, 100) == "MEDIUM"
    assert _license_severity_for_seats(50, 100) == "INFO"
    # Defensive — zero cap shouldn't crash
    assert _license_severity_for_seats(5, 0) == "INFO"


class _FakeAgentStore:
    def __init__(self, n: int):
        self._n = n
    def count(self) -> int:
        return self._n


def test_license_detector_emits_seats_approaching_cap_at_92pct(session, monkeypatch):
    """46/50 seats used → 92% → HIGH alert."""
    import threading
    import sys
    fake_app = type(sys)("app")
    fake_app._license_cache = {
        "valid": True, "tier": "ENTERPRISE", "license_id": "ENT-001",
        "max_agents": 50, "days_remaining": 360,
    }
    fake_app._license_cache_lock = threading.Lock()
    fake_app.agent_store = _FakeAgentStore(46)
    monkeypatch.setitem(sys.modules, "app", fake_app)

    from ai_rogue_detector import detect_license_health
    alerts = detect_license_health(session, now=datetime(2026, 4, 28, 12, 0, 0))
    seats = [a for a in alerts if a["issue_type"] == "seats_approaching_cap"]
    assert len(seats) == 1
    assert seats[0]["severity"] == "HIGH"
    assert seats[0]["context"]["agents_remaining"] == 4
    assert "92.0" in seats[0]["title"]


def test_license_detector_emits_expiring_at_5_days(session, monkeypatch):
    """Days remaining ≤ 14 → HIGH severity."""
    import threading
    import sys
    fake_app = type(sys)("app")
    fake_app._license_cache = {
        "valid": True, "tier": "ENTERPRISE", "license_id": "ENT-002",
        "max_agents": 100, "days_remaining": 5,
    }
    fake_app._license_cache_lock = threading.Lock()
    fake_app.agent_store = _FakeAgentStore(20)  # well under cap
    monkeypatch.setitem(sys.modules, "app", fake_app)

    from ai_rogue_detector import detect_license_health
    alerts = detect_license_health(session, now=datetime(2026, 4, 28, 12, 0, 0))
    exp = [a for a in alerts if a["issue_type"] == "license_expiring"]
    assert len(exp) == 1
    assert exp[0]["severity"] == "HIGH"
    assert exp[0]["context"]["days_remaining"] == 5


def test_license_detector_skips_embedded_pro_for_expiry(session, monkeypatch):
    """Embedded PRO (license_id=EMBEDDED-PRO) doesn't expire — even with
    days_remaining=1 we skip the expiring alert. Seats can still fire."""
    import threading
    import sys
    fake_app = type(sys)("app")
    fake_app._license_cache = {
        "valid": True, "tier": "PRO (Embedded)", "license_id": "EMBEDDED-PRO",
        "max_agents": 50, "days_remaining": 1,
    }
    fake_app._license_cache_lock = threading.Lock()
    fake_app.agent_store = _FakeAgentStore(10)
    monkeypatch.setitem(sys.modules, "app", fake_app)

    from ai_rogue_detector import detect_license_health
    alerts = detect_license_health(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert all(a["issue_type"] != "license_expiring" for a in alerts)


def test_license_detector_emits_invalid_alert_at_critical(session, monkeypatch):
    """valid=False → CRITICAL license_invalid."""
    import threading
    import sys
    fake_app = type(sys)("app")
    fake_app._license_cache = {
        "valid": False, "tier": "ENTERPRISE", "license_id": "ENT-003",
        "max_agents": 50, "days_remaining": 30,
    }
    fake_app._license_cache_lock = threading.Lock()
    fake_app.agent_store = _FakeAgentStore(0)
    monkeypatch.setitem(sys.modules, "app", fake_app)

    from ai_rogue_detector import detect_license_health
    alerts = detect_license_health(session, now=datetime(2026, 4, 28, 12, 0, 0))
    inv = [a for a in alerts if a["issue_type"] == "license_invalid"]
    assert len(inv) == 1
    assert inv[0]["severity"] == "CRITICAL"


def test_license_detector_silent_when_healthy(session, monkeypatch):
    """100-day-remaining license + 30/100 seats → no alerts."""
    import threading
    import sys
    fake_app = type(sys)("app")
    fake_app._license_cache = {
        "valid": True, "tier": "ENTERPRISE", "license_id": "ENT-004",
        "max_agents": 100, "days_remaining": 100,
    }
    fake_app._license_cache_lock = threading.Lock()
    fake_app.agent_store = _FakeAgentStore(30)
    monkeypatch.setitem(sys.modules, "app", fake_app)

    from ai_rogue_detector import detect_license_health
    alerts = detect_license_health(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert alerts == []


# ── v59.7: approval queue health detector ─────────────────────────────


def _seed_approval(
    session, *, approval_id: str, agent_id: str, agent_name: str = "",
    bu: str = "lending", tier: str = "TIER_2", action: str = "execute_query",
    status: str = "pending", created_at: datetime | None = None,
):
    from db import ApprovalModel
    a = ApprovalModel(
        id=approval_id,
        agent_id=agent_id,
        agent_name=agent_name or agent_id,
        bu=bu,
        action=action,
        tier=tier,
        status=status,
        created_at=created_at or datetime.utcnow(),
    )
    session.add(a)
    session.commit()
    return a


def test_approval_stalled_emits_alert_for_tier2_after_1_hour(session):
    """TIER_2 approval pending 90 min → MEDIUM alert."""
    from ai_rogue_detector import detect_approval_queue_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_stuck", name="StuckBot")
    _seed_approval(
        session, approval_id="ap_001", agent_id="ag_stuck",
        agent_name="StuckBot", tier="TIER_2", action="transfer_funds",
        created_at=now - timedelta(minutes=90),
    )
    alerts = detect_approval_queue_health(session, now=now)
    stalled = [a for a in alerts if a["issue_type"] == "approval_stalled"]
    assert len(stalled) == 1
    assert stalled[0]["severity"] == "MEDIUM"
    assert stalled[0]["context"]["age_minutes"] == 90
    assert stalled[0]["context"]["tier"] == "TIER_2"


def test_approval_stalled_severity_scales_with_age(session):
    """1h → MEDIUM, 4h → HIGH, 24h → CRITICAL."""
    from ai_rogue_detector import detect_approval_queue_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i, mins in enumerate([90, 5 * 60, 25 * 60]):
        agent_id = f"ag_age_{i}"
        _make_agent(session, agent_id=agent_id, name=f"Bot{i}")
        _seed_approval(
            session, approval_id=f"ap_age_{i}", agent_id=agent_id,
            tier="TIER_3", created_at=now - timedelta(minutes=mins),
        )
    alerts = detect_approval_queue_health(session, now=now)
    by_age = {a["context"]["age_hours"]: a["severity"] for a in alerts}
    assert by_age[1.5] == "MEDIUM"
    assert by_age[5.0] == "HIGH"
    assert by_age[25.0] == "CRITICAL"


def test_approval_stalled_skips_tier1(session):
    """TIER_1 approvals don't block; not worth pinging Q over."""
    from ai_rogue_detector import detect_approval_queue_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_t1", name="T1Bot")
    _seed_approval(
        session, approval_id="ap_t1", agent_id="ag_t1",
        tier="TIER_1", created_at=now - timedelta(hours=10),
    )
    alerts = detect_approval_queue_health(session, now=now)
    assert all(a["issue_type"] != "approval_stalled" for a in alerts)


def test_approval_avalanche_emits_one_alert_per_bu_at_20(session):
    """20+ pending approvals in one BU → HIGH avalanche alert."""
    from ai_rogue_detector import detect_approval_queue_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i in range(22):
        _seed_approval(
            session, approval_id=f"ap_bulk_{i}",
            agent_id=f"ag_bulk_{i}",
            agent_name=f"BulkBot{i}",
            bu="lending", tier="TIER_1",  # TIER_1 so we don't trip stalled
            created_at=now - timedelta(minutes=10),
        )
    alerts = detect_approval_queue_health(session, now=now)
    avalanche = [a for a in alerts if a["issue_type"] == "approval_avalanche"]
    assert len(avalanche) == 1
    assert avalanche[0]["severity"] == "HIGH"
    assert avalanche[0]["context"]["bu"] == "lending"
    assert avalanche[0]["context"]["pending_count"] == 22


def test_approval_queue_silent_when_empty(session):
    from ai_rogue_detector import detect_approval_queue_health
    assert detect_approval_queue_health(session, now=datetime(2026, 4, 28, 12, 0, 0)) == []


# ── v59.7: tier_escalated detector ────────────────────────────────────


def _make_agent_at_tier(s, *, agent_id: str, name: str, tier: str,
                       is_test_agent: bool = False):
    from db import AgentModel
    a = AgentModel(
        id=agent_id, name=name, status="running",
        sub_agents_json="[]",
        bu="lending", framework="langgraph",
        autonomy_tier=tier, is_test_agent=is_test_agent,
    )
    s.add(a)
    s.commit()
    return a


def test_tier_escalated_emits_high_for_tier3(session):
    from ai_rogue_detector import detect_tier_escalation
    _make_agent_at_tier(session, agent_id="ag_t3", name="AutonomyBot", tier="TIER_3")
    alerts = detect_tier_escalation(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "HIGH"
    assert alerts[0]["context"]["tier"] == "TIER_3"
    assert "TIER_3" in alerts[0]["title"]


def test_tier_escalated_medium_for_tier2(session):
    from ai_rogue_detector import detect_tier_escalation
    _make_agent_at_tier(session, agent_id="ag_t2", name="SuperBot", tier="TIER_2")
    alerts = detect_tier_escalation(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "MEDIUM"


def test_tier_escalated_silent_for_tier1(session):
    """TIER_1 = read-only; not worth a weekly reminder."""
    from ai_rogue_detector import detect_tier_escalation
    _make_agent_at_tier(session, agent_id="ag_t1", name="ReadBot", tier="TIER_1")
    alerts = detect_tier_escalation(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert alerts == []


def test_tier_escalated_skips_test_agents(session):
    from ai_rogue_detector import detect_tier_escalation
    _make_agent_at_tier(
        session, agent_id="ag_test", name="TestBot",
        tier="TIER_3", is_test_agent=True,
    )
    alerts = detect_tier_escalation(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert alerts == []


def test_tier_escalated_signature_dedups_per_iso_week(session):
    """Same agent + same tier + same week → identical signature."""
    from ai_rogue_detector import detect_tier_escalation
    _make_agent_at_tier(session, agent_id="ag_dup", name="DupBot", tier="TIER_3")
    a1 = detect_tier_escalation(session, now=datetime(2026, 4, 28, 12, 0, 0))
    a2 = detect_tier_escalation(session, now=datetime(2026, 4, 28, 23, 0, 0))
    assert a1[0]["signature"] == a2[0]["signature"]


# ── v59.7: scheduler_health detector ──────────────────────────────────


def _seed_scheduler_audit(session, *, key: str, age_seconds: int,
                          allowed: bool = True, reason: str = "ok",
                          now: datetime | None = None):
    """Seed a scheduler tick record with controlled age."""
    now = now or datetime.utcnow()
    return _seed_audit_row(
        session,
        tool_name=f"scheduler.{key}",
        agent_id="",  # scheduler is platform-wide, not agent-scoped
        reason=reason,
        allowed=allowed,
        created_at=now - timedelta(seconds=age_seconds),
    )


def test_scheduler_lag_emits_high_at_2x_interval(session):
    """Rogue scanner expected every 30s; 70s gap → HIGH lag."""
    from ai_rogue_detector import detect_scheduler_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_scheduler_audit(session, key="rogue_scanner", age_seconds=70, now=now)
    alerts = detect_scheduler_health(session, now=now)
    lag = [a for a in alerts if a["issue_type"] == "scheduler_lag"]
    assert len(lag) == 1
    assert lag[0]["severity"] == "HIGH"
    assert lag[0]["context"]["scheduler_key"] == "rogue_scanner"
    assert lag[0]["context"]["multiplier"] >= 2.0


def test_scheduler_lag_critical_at_5x_interval(session):
    """5+ minute gap on a 30s scheduler → CRITICAL stalled."""
    from ai_rogue_detector import detect_scheduler_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_scheduler_audit(session, key="rogue_scanner", age_seconds=200, now=now)
    alerts = detect_scheduler_health(session, now=now)
    lag = [a for a in alerts if a["issue_type"] == "scheduler_lag"]
    assert len(lag) == 1
    assert lag[0]["severity"] == "CRITICAL"


def test_scheduler_failed_emits_on_consecutive_errors(session):
    """3+ consecutive failure rows on a recent-running scheduler →
    scheduler_failed CRITICAL."""
    from ai_rogue_detector import detect_scheduler_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    # 3 failure rows, latest 10s ago (well within healthy window)
    for i in range(3):
        _seed_scheduler_audit(
            session, key="rogue_scanner",
            age_seconds=10 + i * 5,
            allowed=False, reason=f"OOM at tick {i}",
            now=now,
        )
    alerts = detect_scheduler_health(session, now=now)
    failed = [a for a in alerts if a["issue_type"] == "scheduler_failed"]
    assert len(failed) == 1
    assert failed[0]["severity"] == "CRITICAL"
    assert failed[0]["context"]["consecutive_failures"] == 3


def test_scheduler_health_silent_on_cold_start(session):
    """No audit rows for any scheduler → no false positives at boot."""
    from ai_rogue_detector import detect_scheduler_health
    alerts = detect_scheduler_health(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert alerts == []


def test_scheduler_health_silent_on_healthy_recent_run(session):
    from ai_rogue_detector import detect_scheduler_health
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_scheduler_audit(session, key="rogue_scanner", age_seconds=15, now=now)
    alerts = detect_scheduler_health(session, now=now)
    assert alerts == []


# ── v59.7: operator behavior detector ─────────────────────────────────


def _seed_feedback(session, *, alert_id: str, event_type: str,
                   operator: str = "ops@example.com",
                   created_at: datetime | None = None):
    from db import MascotAlertFeedbackModel
    fb = MascotAlertFeedbackModel(
        id=f"fb_{alert_id}_{event_type}",
        alert_id=alert_id,
        event_type=event_type,
        operator_email=operator,
        agent_id="ag-x",
        created_at=created_at or datetime.utcnow(),
    )
    session.add(fb)
    session.commit()
    return fb


def _seed_alert(session, *, alert_id: str, issue_type: str = "heartbeat_silence",
                created_at: datetime | None = None,
                acknowledged_at: datetime | None = None):
    from db import MascotAlertModel
    a = MascotAlertModel(
        id=alert_id,
        severity="HIGH",
        issue_type=issue_type,
        agent_id="ag-x",
        title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature=f"sig:{alert_id}",
        created_at=created_at or datetime.utcnow(),
        acknowledged_at=acknowledged_at,
    )
    session.add(a)
    session.commit()
    return a


def test_alert_fatigue_emits_when_8_dismissals_in_30min(session):
    from ai_rogue_detector import detect_operator_behavior
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i in range(8):
        _seed_feedback(
            session, alert_id=f"a_{i}", event_type="dismiss",
            operator="busyops@example.com",
            created_at=now - timedelta(minutes=i + 1),
        )
    alerts = detect_operator_behavior(session, now=now)
    fatigue = [a for a in alerts if a["issue_type"] == "alert_fatigue_suspect"]
    assert len(fatigue) == 1
    assert fatigue[0]["severity"] == "MEDIUM"
    assert fatigue[0]["context"]["top_operator"] == "busyops@example.com"
    assert fatigue[0]["context"]["top_operator_count"] == 8


def test_alert_fatigue_silent_below_threshold(session):
    from ai_rogue_detector import detect_operator_behavior
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i in range(5):
        _seed_feedback(
            session, alert_id=f"a_{i}", event_type="dismiss",
            created_at=now - timedelta(minutes=i + 1),
        )
    alerts = detect_operator_behavior(session, now=now)
    assert all(a["issue_type"] != "alert_fatigue_suspect" for a in alerts)


def test_inattentive_operator_emits_on_5_unacked_4h_old(session):
    from ai_rogue_detector import detect_operator_behavior
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i in range(5):
        _seed_alert(
            session, alert_id=f"old_{i}",
            created_at=now - timedelta(hours=5),
            acknowledged_at=None,
        )
    # Zero feedback in the 4h window — that's the trigger
    alerts = detect_operator_behavior(session, now=now)
    inattentive = [a for a in alerts if a["issue_type"] == "inattentive_operator"]
    assert len(inattentive) == 1
    assert inattentive[0]["severity"] == "MEDIUM"
    assert inattentive[0]["context"]["unacked_actionable_count"] == 5


def test_inattentive_operator_silent_when_recent_feedback(session):
    """If operator has been clicking, the dead-air signal shouldn't fire."""
    from ai_rogue_detector import detect_operator_behavior
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i in range(5):
        _seed_alert(session, alert_id=f"old_{i}",
                    created_at=now - timedelta(hours=5))
    # One pause feedback 1 hour ago → operator IS at the wheel
    _seed_feedback(
        session, alert_id="old_0", event_type="pause",
        created_at=now - timedelta(hours=1),
    )
    alerts = detect_operator_behavior(session, now=now)
    assert all(a["issue_type"] != "inattentive_operator" for a in alerts)


def test_inattentive_operator_excludes_informational_alerts(session):
    """Morning digest / threat-intel-pulse / relaxation_opportunity
    don't count toward the actionable backlog (they're informational)."""
    from ai_rogue_detector import detect_operator_behavior
    now = datetime(2026, 4, 28, 12, 0, 0)
    for i, issue_type in enumerate([
        "morning_digest", "morning_digest", "threat_intel_pulse",
        "threat_intel_pulse", "relaxation_opportunity",
    ]):
        _seed_alert(
            session, alert_id=f"info_{i}", issue_type=issue_type,
            created_at=now - timedelta(hours=5),
        )
    alerts = detect_operator_behavior(session, now=now)
    assert all(a["issue_type"] != "inattentive_operator" for a in alerts)


# ── v59.7: genome_regret detector ─────────────────────────────────────


def _seed_genome(session, *, version: int, is_active: bool, promoted_at: datetime | None):
    from db import MascotConfigModel
    g = MascotConfigModel(
        id=f"mc_v{version}",
        version=version,
        is_active=is_active,
        genome_json="{}",
        promoted_at=promoted_at,
    )
    session.add(g)
    session.commit()
    return g


def test_genome_regret_emits_when_dismiss_rate_spikes_postpromote(session):
    from ai_rogue_detector import detect_genome_regret
    now = datetime(2026, 4, 28, 12, 0, 0)
    # Active genome promoted 36 h ago (within 24-72 h window)
    _seed_genome(session, version=2, is_active=True,
                 promoted_at=now - timedelta(hours=36))
    _seed_genome(session, version=1, is_active=False,
                 promoted_at=now - timedelta(days=14))

    # Pre-promote baseline (7d before promotion): 10% dismiss rate
    promoted_at = now - timedelta(hours=36)
    pre_window = promoted_at - timedelta(days=7)
    for i in range(20):
        ev = "dismiss" if i < 2 else "pause"  # 2/20 = 10%
        _seed_feedback(
            session, alert_id=f"pre_{i}", event_type=ev,
            created_at=pre_window + timedelta(hours=12 * i),
        )
    # Post-promote: 60% dismiss rate (much higher)
    for i in range(20):
        ev = "dismiss" if i < 12 else "pause"  # 12/20 = 60%
        _seed_feedback(
            session, alert_id=f"post_{i}", event_type=ev,
            created_at=promoted_at + timedelta(minutes=i * 30),
        )

    alerts = detect_genome_regret(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "HIGH"
    assert alerts[0]["context"]["active_genome_version"] == 2
    assert alerts[0]["context"]["prior_genome_version"] == 1
    assert alerts[0]["context"]["delta_pp"] >= 30


def test_genome_regret_silent_below_threshold(session):
    """Pre 10%, post 25% → 15pp delta, below 30pp threshold → silent."""
    from ai_rogue_detector import detect_genome_regret
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_genome(session, version=2, is_active=True,
                 promoted_at=now - timedelta(hours=36))
    promoted_at = now - timedelta(hours=36)
    pre_window = promoted_at - timedelta(days=7)
    for i in range(20):
        ev = "dismiss" if i < 2 else "pause"
        _seed_feedback(
            session, alert_id=f"pre_{i}", event_type=ev,
            created_at=pre_window + timedelta(hours=12 * i),
        )
    for i in range(20):
        ev = "dismiss" if i < 5 else "pause"  # 25%
        _seed_feedback(
            session, alert_id=f"post_{i}", event_type=ev,
            created_at=promoted_at + timedelta(minutes=i * 30),
        )
    alerts = detect_genome_regret(session, now=now)
    assert alerts == []


def test_genome_regret_silent_within_24h(session):
    """Promoted just 12h ago → too soon to compute; silent."""
    from ai_rogue_detector import detect_genome_regret
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_genome(session, version=2, is_active=True,
                 promoted_at=now - timedelta(hours=12))
    alerts = detect_genome_regret(session, now=now)
    assert alerts == []


def test_genome_regret_silent_when_no_active_genome(session):
    from ai_rogue_detector import detect_genome_regret
    alerts = detect_genome_regret(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert alerts == []


# ── v59.7: Q liveness + q_self_degraded ───────────────────────────────


def test_record_q_liveness_writes_platform_setting(session):
    from ai_rogue_detector import record_q_liveness
    from db import PlatformSetting
    now = datetime(2026, 4, 28, 12, 0, 0)
    record_q_liveness(session, detectors_run=15, detectors_errored=0, now=now)
    row = session.query(PlatformSetting).filter_by(key="q_alive").first()
    assert row is not None
    import json as _json
    payload = _json.loads(row.value)
    assert payload["detectors_run"] == 15
    assert payload["detectors_errored"] == 0
    assert payload["last_tick"] == now.isoformat()


def test_record_q_liveness_overwrites_prior(session):
    """Second call updates the existing row, not insert a duplicate."""
    from ai_rogue_detector import record_q_liveness
    from db import PlatformSetting
    record_q_liveness(session, detectors_run=10, detectors_errored=0,
                      now=datetime(2026, 4, 28, 12, 0, 0))
    record_q_liveness(session, detectors_run=12, detectors_errored=2,
                      now=datetime(2026, 4, 28, 12, 0, 30))
    rows = session.query(PlatformSetting).filter_by(key="q_alive").all()
    assert len(rows) == 1
    import json as _json
    payload = _json.loads(rows[0].value)
    assert payload["detectors_run"] == 12
    assert payload["detectors_errored"] == 2


def test_q_self_degraded_emits_high_when_50pct_errors(session):
    """8/16 detectors errored on this tick → HIGH q_self_degraded."""
    from ai_rogue_detector import detect_q_self_degraded, _Q_TICK_STATS
    _Q_TICK_STATS["detectors_run"] = 16
    _Q_TICK_STATS["detectors_errored"] = 8
    alerts = detect_q_self_degraded(session, now=datetime(2026, 4, 28, 12, 0, 0))
    high = [a for a in alerts if a["issue_type"] == "q_self_degraded"]
    assert any(
        a["context"].get("error_rate_pct") == 50.0 for a in high
    )
    assert all(a["severity"] == "HIGH" for a in high)
    # Reset for other tests
    _Q_TICK_STATS["detectors_run"] = 0
    _Q_TICK_STATS["detectors_errored"] = 0


def test_q_self_degraded_silent_at_low_error_rate(session):
    from ai_rogue_detector import detect_q_self_degraded, _Q_TICK_STATS
    _Q_TICK_STATS["detectors_run"] = 16
    _Q_TICK_STATS["detectors_errored"] = 1  # 6.25% — below 50%
    alerts = detect_q_self_degraded(session, now=datetime(2026, 4, 28, 12, 0, 0))
    assert all(a["issue_type"] != "q_self_degraded" for a in alerts)
    _Q_TICK_STATS["detectors_run"] = 0
    _Q_TICK_STATS["detectors_errored"] = 0


def test_q_self_degraded_emits_on_liveness_gap(session):
    """Prior `q_alive` row is 6 min stale → emit liveness_gap signal."""
    from ai_rogue_detector import (
        detect_q_self_degraded, record_q_liveness, _Q_TICK_STATS,
    )
    _Q_TICK_STATS["detectors_run"] = 16
    _Q_TICK_STATS["detectors_errored"] = 0
    # Stamp a stale liveness row (6 min ago)
    now = datetime(2026, 4, 28, 12, 0, 0)
    stale_then = now - timedelta(seconds=360)
    record_q_liveness(session, detectors_run=10, detectors_errored=0, now=stale_then)
    alerts = detect_q_self_degraded(session, now=now)
    gap_alerts = [
        a for a in alerts
        if a["issue_type"] == "q_self_degraded"
        and a["signature"].startswith("q_self_degraded:liveness_gap")
    ]
    assert len(gap_alerts) == 1
    assert gap_alerts[0]["severity"] == "HIGH"
    assert gap_alerts[0]["context"]["gap_seconds"] >= 360


def test_scan_all_records_q_liveness(session):
    """Integration: scan_all populates the q_alive row on every tick."""
    from ai_rogue_detector import scan_all
    from db import PlatformSetting
    now = datetime(2026, 4, 28, 12, 0, 0)
    scan_all(session, now=now)
    row = session.query(PlatformSetting).filter_by(key="q_alive").first()
    assert row is not None
    import json as _json
    payload = _json.loads(row.value)
    assert payload["detectors_run"] >= 15  # at least the existing detectors
    assert payload["last_tick"] == now.isoformat()


# ── v59.7: B2-3 memory_retention_breach ────────────────────────────────


def _seed_agent_with_retention(session, *, agent_id: str, name: str,
                                bu: str = "lending", retention_days: int = 90):
    from db import AgentModel
    a = AgentModel(
        id=agent_id, name=name, bu=bu,
        status="running", framework="langgraph",
        autonomy_tier="TIER_2", is_test_agent=False,
        sub_agents_json="[]",
        governance_config_json=json.dumps({
            "memory_governance": {"retention_days": retention_days},
        }),
    )
    session.add(a)
    session.commit()
    return a


def _seed_memory(session, *, agent_name: str, bu: str = "lending",
                 created_at: datetime | None = None, content: str = "x"):
    from db import MemoryModel
    import uuid
    m = MemoryModel(
        id=f"mem_{uuid.uuid4().hex[:8]}",
        bu=bu,
        user_id="system",
        agent_name=agent_name,
        content=content,
        created_at=created_at or datetime.utcnow(),
    )
    session.add(m)
    session.commit()
    return m


def test_memory_retention_breach_critical_at_10_expired(session):
    from ai_rogue_detector import detect_memory_retention_breach
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_agent_with_retention(session, agent_id="ag_mem", name="MemoryBot",
                                retention_days=90)
    # 12 memories all 100 days old → 12 expired
    for i in range(12):
        _seed_memory(
            session, agent_name="MemoryBot",
            created_at=now - timedelta(days=100 + i),
        )
    alerts = detect_memory_retention_breach(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "CRITICAL"
    assert alerts[0]["issue_type"] == "memory_retention_breach"
    assert alerts[0]["context"]["expired_count"] == 12
    assert alerts[0]["context"]["retention_days"] == 90


def test_memory_retention_breach_high_at_1_to_9_expired(session):
    from ai_rogue_detector import detect_memory_retention_breach
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_agent_with_retention(session, agent_id="ag_few", name="FewBot",
                                retention_days=90)
    for i in range(5):
        _seed_memory(session, agent_name="FewBot",
                     created_at=now - timedelta(days=100 + i))
    alerts = detect_memory_retention_breach(session, now=now)
    assert alerts[0]["severity"] == "HIGH"
    assert alerts[0]["context"]["expired_count"] == 5


def test_memory_retention_breach_silent_when_within_retention(session):
    from ai_rogue_detector import detect_memory_retention_breach
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_agent_with_retention(session, agent_id="ag_fresh", name="FreshBot",
                                retention_days=90)
    for i in range(5):
        _seed_memory(session, agent_name="FreshBot",
                     created_at=now - timedelta(days=30 + i))
    alerts = detect_memory_retention_breach(session, now=now)
    assert alerts == []


def test_memory_retention_breach_respects_per_agent_retention(session):
    """Two agents — one with 30-day retention, one with 90-day. A 60-day-old
    memory should fire only on the 30-day agent."""
    from ai_rogue_detector import detect_memory_retention_breach
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_agent_with_retention(session, agent_id="ag_strict", name="StrictBot",
                                retention_days=30)
    _seed_agent_with_retention(session, agent_id="ag_lax", name="LaxBot",
                                retention_days=90)
    _seed_memory(session, agent_name="StrictBot",
                 created_at=now - timedelta(days=60))
    _seed_memory(session, agent_name="LaxBot",
                 created_at=now - timedelta(days=60))
    alerts = detect_memory_retention_breach(session, now=now)
    by_agent = {a["context"]["agent_name"]: a for a in alerts}
    assert "StrictBot" in by_agent
    assert "LaxBot" not in by_agent


# ── v59.7: B2-7 cyber_risk_component_dominant ─────────────────────────


def _seed_cyber_risk_history(session, *, agent_id: str, score: int,
                             components: dict, computed_at: datetime | None = None):
    from db import CyberRiskHistoryModel
    import uuid
    row = CyberRiskHistoryModel(
        id=uuid.uuid4().hex[:16],
        agent_id=agent_id,
        score=score,
        components_json=json.dumps(components),
        computed_at=computed_at or datetime.utcnow(),
    )
    session.add(row)
    session.commit()
    return row


def test_cyber_risk_component_dominant_emits_when_one_component_dominant(session):
    from ai_rogue_detector import detect_cyber_risk_component_dominant
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_dom", name="DomBot")
    _seed_cyber_risk_history(
        session, agent_id="ag_dom", score=70,
        components={
            "injection_24h": 50.0,  # 60% of total
            "drift": 10.0,
            "cost_anomaly": 5.0,
            "hallucination": 5.0,
            "untrusted_deps": 13.0,
        },
        computed_at=now - timedelta(minutes=5),
    )
    alerts = detect_cyber_risk_component_dominant(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "MEDIUM"  # score 70 → MEDIUM
    assert alerts[0]["context"]["dominant_component"] == "injection_24h"
    assert alerts[0]["context"]["dominant_pct"] >= 50


def test_cyber_risk_component_dominant_high_at_score_81(session):
    from ai_rogue_detector import detect_cyber_risk_component_dominant
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_high", name="HighBot")
    _seed_cyber_risk_history(
        session, agent_id="ag_high", score=85,
        components={"pii_exposure": 70.0, "drift": 5.0, "cost": 10.0},
        computed_at=now - timedelta(minutes=5),
    )
    alerts = detect_cyber_risk_component_dominant(session, now=now)
    assert alerts[0]["severity"] == "HIGH"


def test_cyber_risk_component_silent_when_no_component_dominant(session):
    """Components evenly split → no single dominant → silent."""
    from ai_rogue_detector import detect_cyber_risk_component_dominant
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_even", name="EvenBot")
    _seed_cyber_risk_history(
        session, agent_id="ag_even", score=70,
        components={
            "injection_24h": 20.0, "drift": 18.0, "cost": 17.0,
            "hallucination": 15.0, "untrusted_deps": 10.0,
        },
        computed_at=now - timedelta(minutes=5),
    )
    alerts = detect_cyber_risk_component_dominant(session, now=now)
    assert all(a["issue_type"] != "cyber_risk_component_dominant" for a in alerts)


def test_cyber_risk_component_silent_below_score_60(session):
    """Low score → not actionable, even if one component dominates."""
    from ai_rogue_detector import detect_cyber_risk_component_dominant
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_lo", name="LowBot")
    _seed_cyber_risk_history(
        session, agent_id="ag_lo", score=40,
        components={"drift": 30.0, "cost": 5.0, "halluc": 5.0},
        computed_at=now - timedelta(minutes=5),
    )
    alerts = detect_cyber_risk_component_dominant(session, now=now)
    assert all(a["issue_type"] != "cyber_risk_component_dominant" for a in alerts)


def test_cyber_risk_component_skips_test_agents(session):
    from ai_rogue_detector import detect_cyber_risk_component_dominant
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_test", name="TestBot")
    # Mark as test agent
    from db import AgentModel
    a = session.query(AgentModel).filter_by(id="ag_test").first()
    a.is_test_agent = True
    session.commit()
    _seed_cyber_risk_history(
        session, agent_id="ag_test", score=85,
        components={"injection_24h": 80.0, "drift": 5.0},
        computed_at=now - timedelta(minutes=5),
    )
    alerts = detect_cyber_risk_component_dominant(session, now=now)
    assert all(a["issue_type"] != "cyber_risk_component_dominant" for a in alerts)


# ── v59.7 (Part C): supply-chain detectors ────────────────────────────


def _seed_threat_intel(session, *, intel_id: str, source: str, severity: str,
                      title: str, summary: str = "", url: str = "",
                      fetched_at: datetime | None = None,
                      category: str = "ai_security_news"):
    from db import ThreatIntelFetchedModel
    row = ThreatIntelFetchedModel(
        id=intel_id,
        source=source,
        severity=severity,
        category=category,
        data_json=json.dumps({"title": title, "summary": summary, "url": url}),
        fetched_at=fetched_at or datetime.utcnow(),
    )
    session.add(row)
    session.commit()
    return row


def test_news_fetcher_keyword_filter():
    """RSS items must mention an AI keyword to land in the news pipeline.
    `_is_ai_relevant` is pure-function — no DB needed."""
    from mascot_threat_news_fetcher import _is_ai_relevant
    assert _is_ai_relevant("Vercel breach tied to Context AI", "")
    assert _is_ai_relevant("OpenAI launches GPT-5.4-Cyber", "expanded access")
    assert _is_ai_relevant("OAuth grants in third-party AI tools", "supply chain")
    assert not _is_ai_relevant("Toyota Corolla recall in Japan", "auto industry")
    assert not _is_ai_relevant("Zoom Q1 earnings beat estimates", "")


def test_news_fetcher_severity_heuristic():
    from mascot_threat_news_fetcher import _severity_for_news
    assert _severity_for_news("Vercel breach tied to Context AI hack", "") == "critical"
    assert _severity_for_news("New CVE-2026-X disclosed", "vulnerability") == "high"
    assert _severity_for_news("OpenAI launches new feature", "") == "medium"


def test_news_fetcher_skips_when_disabled(session, monkeypatch):
    from mascot_threat_news_fetcher import fetch_and_persist_once
    monkeypatch.delenv("ACP_THREAT_NEWS_FETCH", raising=False)
    summary = fetch_and_persist_once(session)
    assert summary["enabled"] is False
    assert summary["fetched"] == 0
    assert "skipped_reason" in summary


def test_news_fetcher_upsert_writes_threat_intel_rows(session):
    from mascot_threat_news_fetcher import upsert_news_items
    from db import ThreatIntelFetchedModel
    items = [
        {
            "id": "news:thehackernews:abc123",
            "source": "thehackernews",
            "severity": "critical",
            "category": "supply_chain",
            "data": {
                "title": "Vercel Breach Tied to Context AI Hack",
                "url": "https://thehackernews.com/...",
                "summary": "Web infrastructure provider Vercel has disclosed...",
            },
        },
    ]
    n = upsert_news_items(session, items, now=datetime(2026, 4, 28, 12, 0, 0))
    assert n == 1
    row = session.query(ThreatIntelFetchedModel).filter_by(
        id="news:thehackernews:abc123",
    ).first()
    assert row is not None
    assert row.severity == "critical"
    assert row.source == "thehackernews"


# ── Vendor reputation tests ───────────────────────────────────────────


def test_vendor_reputation_starts_at_100_with_no_news(session):
    from mascot_vendor_reputation import compute_score
    info = compute_score(session, "vercel", now=datetime(2026, 4, 28, 12, 0, 0))
    assert info["score"] == 100
    assert info["matched_recent"] == 0
    assert info["tier"] == "tier_1"


def test_vendor_reputation_drops_25_per_critical_recent(session):
    from mascot_vendor_reputation import compute_score
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_threat_intel(
        session, intel_id="news:vercel_1", source="thehackernews",
        severity="critical",
        title="Vercel Breach Tied to Context AI Hack Exposes Limited Customer Credentials",
        summary="Vercel has disclosed a security breach...",
        fetched_at=now - timedelta(days=2),
    )
    info = compute_score(session, "vercel", now=now)
    assert info["score"] == 75
    assert info["matched_recent"] == 1
    assert info["max_severity_recent"] == "critical"


def test_vendor_reputation_compounds_multiple_incidents(session):
    """Two CRITICALs and one HIGH = -25 -25 -12 = -62 → score 38."""
    from mascot_vendor_reputation import compute_score
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_threat_intel(session, intel_id="news:vercel_1", source="th",
                       severity="critical",
                       title="Vercel Breach 1", summary="vercel hit",
                       fetched_at=now - timedelta(days=1))
    _seed_threat_intel(session, intel_id="news:vercel_2", source="th",
                       severity="critical",
                       title="Vercel update on context.ai breach",
                       summary="more vercel news",
                       fetched_at=now - timedelta(days=2))
    _seed_threat_intel(session, intel_id="news:vercel_3", source="th",
                       severity="high",
                       title="Vercel patches CVE",
                       summary="Vercel customer data",
                       fetched_at=now - timedelta(days=3))
    info = compute_score(session, "vercel", now=now)
    assert info["score"] == 38
    assert info["matched_recent"] == 3


# ── upstream_vendor_incident detector ─────────────────────────────────


def test_upstream_vendor_incident_emits_per_dependent_agent(session):
    """Vercel breach news + 2 langgraph agents (which depend on
    OpenAI per the framework→vendor map). Expect one alert per agent
    for openai. Vercel won't match because no langgraph agent depends
    on Vercel in our coarse mapping."""
    from ai_rogue_detector import detect_upstream_vendor_incident
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_a", name="LoanBotA")
    _make_agent(session, agent_id="ag_b", name="LoanBotB")
    _seed_threat_intel(
        session, intel_id="news:openai_1", source="thehackernews",
        severity="critical",
        title="OpenAI service experiencing major outage",
        summary="OpenAI confirmed credential leak",
        fetched_at=now - timedelta(days=1),
    )
    alerts = detect_upstream_vendor_incident(session, now=now)
    openai_alerts = [
        a for a in alerts
        if a["context"].get("vendor_key") == "openai" and a["agent_id"]
    ]
    assert len(openai_alerts) == 2
    assert all(a["severity"] == "CRITICAL" for a in openai_alerts)


def test_upstream_vendor_incident_emits_platform_when_no_dependents(session):
    """Vercel news + zero Vercel-dependent agents → still surface as
    platform-level so onboarding can factor it in."""
    from ai_rogue_detector import detect_upstream_vendor_incident
    now = datetime(2026, 4, 28, 12, 0, 0)
    _seed_threat_intel(
        session, intel_id="news:vercel_x", source="thehackernews",
        severity="critical",
        title="Vercel Breach Tied to Context AI Hack",
        summary="Vercel customer credentials...",
        fetched_at=now - timedelta(days=2),
    )
    alerts = detect_upstream_vendor_incident(session, now=now)
    vercel_alerts = [a for a in alerts if a["context"].get("vendor_key") == "vercel"]
    assert len(vercel_alerts) == 1
    assert vercel_alerts[0]["agent_id"] is None  # platform-level


def test_upstream_vendor_incident_silent_with_no_news(session):
    from ai_rogue_detector import detect_upstream_vendor_incident
    _make_agent(session, agent_id="ag_lone", name="LoneBot")
    alerts = detect_upstream_vendor_incident(
        session, now=datetime(2026, 4, 28, 12, 0, 0),
    )
    assert alerts == []


# ── vendor_reputation_drop ────────────────────────────────────────────


def test_vendor_reputation_drop_emits_when_score_below_70(session):
    from ai_rogue_detector import detect_vendor_reputation_drop
    now = datetime(2026, 4, 28, 12, 0, 0)
    # 2 criticals on tier-1 vendor → score 50
    _seed_threat_intel(session, intel_id="news:openai_1", source="th",
                       severity="critical", title="OpenAI breach",
                       summary="openai hit", fetched_at=now - timedelta(days=1))
    _seed_threat_intel(session, intel_id="news:openai_2", source="th",
                       severity="critical", title="OpenAI follow-up",
                       summary="openai service", fetched_at=now - timedelta(days=2))
    alerts = detect_vendor_reputation_drop(session, now=now)
    openai = [a for a in alerts if a["context"]["vendor_key"] == "openai"]
    assert len(openai) == 1
    # tier-1 + score 50 → CRITICAL
    assert openai[0]["severity"] == "CRITICAL"


def test_vendor_reputation_drop_silent_at_healthy_score(session):
    from ai_rogue_detector import detect_vendor_reputation_drop
    alerts = detect_vendor_reputation_drop(
        session, now=datetime(2026, 4, 28, 12, 0, 0),
    )
    assert alerts == []


# ── supply_chain_compromise_suspect cross-correlator ──────────────────


def test_supply_chain_compromise_suspect_fires_on_combo(session):
    """One agent has BOTH upstream_vendor_incident AND control_spike
    in the last 24 h → CRITICAL meta-alert."""
    from ai_rogue_detector import detect_supply_chain_compromise_suspect
    from db import MascotAlertModel
    now = datetime(2026, 4, 28, 12, 0, 0)
    _make_agent(session, agent_id="ag_x", name="XBot")
    session.add(MascotAlertModel(
        id="alert_v1", severity="CRITICAL", issue_type="upstream_vendor_incident",
        agent_id="ag_x", title="t", message="m",
        action_cta_json="[]",
        context_json=json.dumps({
            "agent_name": "XBot", "vendor_key": "openai", "bu": "lending",
        }),
        signature="upstream_vendor_incident:openai:ag_x:2026-04-28",
        created_at=now - timedelta(hours=2),
    ))
    session.add(MascotAlertModel(
        id="alert_d1", severity="HIGH", issue_type="control_spike",
        agent_id="ag_x", title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature="control_spike:ag_x",
        created_at=now - timedelta(hours=1),
    ))
    session.commit()
    alerts = detect_supply_chain_compromise_suspect(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "CRITICAL"
    assert alerts[0]["context"]["vendor_key"] == "openai"
    assert "alert_v1" in alerts[0]["context"]["constituent_alert_ids"]
    assert "alert_d1" in alerts[0]["context"]["constituent_alert_ids"]


def test_supply_chain_compromise_suspect_silent_on_only_vendor_signal(session):
    """Vendor incident alone, no drift signal → does NOT fire."""
    from ai_rogue_detector import detect_supply_chain_compromise_suspect
    from db import MascotAlertModel
    now = datetime(2026, 4, 28, 12, 0, 0)
    session.add(MascotAlertModel(
        id="alert_only_vendor", severity="CRITICAL",
        issue_type="upstream_vendor_incident",
        agent_id="ag_lone", title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature="x", created_at=now - timedelta(hours=1),
    ))
    session.commit()
    alerts = detect_supply_chain_compromise_suspect(session, now=now)
    assert all(
        a["issue_type"] != "supply_chain_compromise_suspect" for a in alerts
    )


def test_oauth_grant_high_risk_noop_without_feed(session, monkeypatch):
    from ai_rogue_detector import detect_oauth_grant_high_risk
    monkeypatch.delenv("ACP_GWS_AUDIT_FEED", raising=False)
    assert detect_oauth_grant_high_risk(session) == []


def test_infostealer_indicator_noop_without_api_key(session, monkeypatch):
    from ai_rogue_detector import detect_infostealer_indicator
    monkeypatch.delenv("ACP_HUDSON_ROCK_API_KEY", raising=False)
    assert detect_infostealer_indicator(session) == []
