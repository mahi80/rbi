"""v59.4 — Threat-Impact Detector tests.

Pure-function coverage of the matcher + an in-memory SQLite integration
test for the dedup window + alert-write path. No SLM, no scheduler, no
network — runs in <1s.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import cyber_threat_impact as cti  # noqa: E402
from db import (  # noqa: E402
    AgentModel, AuditModel, Base, MCPServerTrustModel, MascotAlertModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


# ── Helpers ─────────────────────────────────────────────────────────────

def _adv(id_, **overrides):
    base = {
        "id": id_,
        "category": "test",
        "title": f"Test advisory {id_}",
        "severity": "CRITICAL",
        "summary": "test",
        "source": "test",
        "url": "https://example.test",
        "acp_control": "Q36_MCPServerTrust",
        "published": "2026-04-15",
        "affects_frameworks": [],
        "affects_mcp_servers": [],
    }
    base.update(overrides)
    return base


def _make_agent(session, **overrides):
    defaults = dict(
        id=f"ag-{uuid.uuid4().hex[:8]}",
        name="TestBot",
        bu="lending",
        framework="langchain",
        endpoint="https://example/agent",
        autonomy_tier="TIER_2",
        is_test_agent=False,
        created_at=datetime.utcnow(),
        governance_config_json="{}",
    )
    defaults.update(overrides)
    a = AgentModel(**defaults)
    session.add(a)
    session.commit()
    return a


def _seed_mcp(session, agent_id: str, url: str):
    session.add(MCPServerTrustModel(
        id=uuid.uuid4().hex[:16],
        agent_id=agent_id,
        mcp_url=url,
        status="trusted",
    ))
    session.commit()


# ── match_agent (pure) ──────────────────────────────────────────────────

def test_match_framework_hit():
    adv = _adv("F1", affects_frameworks=["langchain", "langgraph"])
    ok, reason = cti.match_agent("langchain", [], adv)
    assert ok is True
    assert "langchain" in reason


def test_match_framework_case_insensitive():
    adv = _adv("F2", affects_frameworks=["langchain"])
    ok, _ = cti.match_agent("LangChain", [], adv)
    assert ok is True


def test_match_framework_miss_when_other_framework():
    adv = _adv("F3", affects_frameworks=["langchain"])
    ok, _ = cti.match_agent("crewai", [], adv)
    assert ok is False


def test_match_framework_no_affects_array_misses():
    """Conservative — empty affects_frameworks must NOT match all agents."""
    adv = _adv("F4", affects_frameworks=[])
    ok, _ = cti.match_agent("langchain", [], adv)
    assert ok is False


def test_match_mcp_substring():
    adv = _adv("M1", affects_mcp_servers=["litellm"])
    ok, reason = cti.match_agent("crewai", ["https://my-litellm-proxy.bank.in"], adv)
    assert ok is True
    assert "litellm" in reason


def test_match_mcp_strips_scheme():
    adv = _adv("M2", affects_mcp_servers=["gpt-researcher"])
    ok, _ = cti.match_agent("langgraph", ["stdio://gpt-researcher-mcp"], adv)
    assert ok is True


def test_match_mcp_miss_on_unrelated_url():
    adv = _adv("M3", affects_mcp_servers=["litellm"])
    ok, _ = cti.match_agent("crewai", ["https://internal-tools.bank.in"], adv)
    assert ok is False


def test_match_either_field_can_hit():
    """Framework miss + MCP hit still fires."""
    adv = _adv("E1",
               affects_frameworks=["something-else"],
               affects_mcp_servers=["litellm"])
    ok, reason = cti.match_agent("crewai", ["litellm.example.com"], adv)
    assert ok is True
    assert "litellm" in reason


def test_match_no_advisories_specific_no_fire():
    adv = _adv("N1")  # both arrays empty by default
    ok, _ = cti.match_agent("anything", ["any-url"], adv)
    assert ok is False


# ── scan_all_agents (integration with in-mem SQLite) ────────────────────

def test_scan_writes_alert_on_match(session):
    a = _make_agent(session, framework="langchain")
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    # Override the seed loader to inject a deterministic advisory list.
    fake = [_adv("LITELLM-TEST", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    out = cti.scan_all_agents(session)
    assert out["matches"] == 1
    assert out["alerts_written"] == 1
    rows = session.query(MascotAlertModel).all()
    assert len(rows) == 1
    assert rows[0].severity == "CRITICAL"
    assert rows[0].issue_type == "threat_impact"
    assert rows[0].agent_id == a.id
    assert rows[0].signature == cti.alert_signature("LITELLM-TEST", a.id)
    # Audit row also written
    audits = session.query(AuditModel).filter(
        AuditModel.tool_name == "THREAT_IMPACT_DETECTED",
    ).all()
    assert len(audits) == 1
    assert audits[0].user_role == "system"


def test_scan_dedups_within_24h_window(session):
    a = _make_agent(session, framework="langchain")
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    fake = [_adv("DEDUP-TEST", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    cti.scan_all_agents(session)
    out2 = cti.scan_all_agents(session)
    assert out2["matches"] == 1
    assert out2["alerts_written"] == 0
    assert out2["deduped"] == 1
    assert session.query(MascotAlertModel).count() == 1


def test_scan_re_alerts_after_window_expires(session):
    a = _make_agent(session, framework="langchain")
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    fake = [_adv("WINDOW-TEST", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    cti.scan_all_agents(session)
    # Backdate the existing alert so the dedup window has expired.
    row = session.query(MascotAlertModel).first()
    row.created_at = datetime.utcnow() - timedelta(hours=cti.ALERT_DEDUP_WINDOW_HOURS + 1)
    session.commit()
    out = cti.scan_all_agents(session)
    assert out["alerts_written"] == 1


def test_scan_skips_test_agents(session):
    a = _make_agent(session, framework="langchain", is_test_agent=True)
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    fake = [_adv("TEST-AG", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    out = cti.scan_all_agents(session)
    assert out["agents"] == 0
    assert out["alerts_written"] == 0


def test_scan_zero_advisories_zero_writes(session):
    _make_agent(session, framework="langchain")
    cti._load_advisories = lambda: []  # type: ignore[assignment]
    out = cti.scan_all_agents(session)
    assert out["alerts_written"] == 0
    assert out["matches"] == 0


def test_severity_ladder_medium_advisory_stays_medium():
    """Audit fix #9 (2026-04-27): MEDIUM advisories no longer elevated
    to HIGH alerts. Previous behaviour drowned the HIGH bucket in
    OWASP-LLM-03/04/09/10 noise; CRITICAL still triggers auto-pause."""
    adv = _adv("S1", severity="MEDIUM", affects_frameworks=["x"])
    row = cti._build_alert_row(adv, "ag-1", "lending", "test reason")
    assert row["severity"] == "MEDIUM"


def test_severity_ladder_critical_passthrough():
    adv = _adv("S2", severity="CRITICAL", affects_frameworks=["x"])
    row = cti._build_alert_row(adv, "ag-1", "lending", "test reason")
    assert row["severity"] == "CRITICAL"


def test_is_scan_enabled_off_by_default(monkeypatch):
    monkeypatch.delenv("ACP_THREAT_IMPACT_SCAN", raising=False)
    assert cti.is_scan_enabled() is False


def test_is_scan_enabled_via_env(monkeypatch):
    monkeypatch.setenv("ACP_THREAT_IMPACT_SCAN", "1")
    assert cti.is_scan_enabled() is True
    monkeypatch.setenv("ACP_THREAT_IMPACT_SCAN", "true")
    assert cti.is_scan_enabled() is True
    monkeypatch.setenv("ACP_THREAT_IMPACT_SCAN", "no")
    assert cti.is_scan_enabled() is False


# ── v59.5: pause / unpause ──────────────────────────────────────────────

def test_is_auto_pause_off_by_default(monkeypatch):
    monkeypatch.delenv("ACP_THREAT_AUTO_PAUSE", raising=False)
    assert cti.is_auto_pause_enabled() is False


def test_is_auto_pause_via_env(monkeypatch):
    monkeypatch.setenv("ACP_THREAT_AUTO_PAUSE", "1")
    assert cti.is_auto_pause_enabled() is True
    monkeypatch.setenv("ACP_THREAT_AUTO_PAUSE", "off")
    assert cti.is_auto_pause_enabled() is False


def test_pause_agent_sets_columns(session):
    a = _make_agent(session, framework="langchain")
    assert a.paused_at is None
    ok = cti.pause_agent(session, a.id, "OX-2026-MCP-02", "litellm match")
    assert ok is True
    session.refresh(a)
    assert a.paused_at is not None
    assert "OX-2026-MCP-02" in (a.paused_reason or "")
    assert "litellm" in (a.paused_reason or "")
    assert a.paused_by == "system:threat_impact"


def test_pause_agent_no_op_if_already_paused(session):
    a = _make_agent(session, framework="langchain")
    cti.pause_agent(session, a.id, "ADV-1", "first")
    session.refresh(a)
    first_reason = a.paused_reason
    out = cti.pause_agent(session, a.id, "ADV-2", "second")
    assert out is False  # didn't overwrite
    session.refresh(a)
    assert a.paused_reason == first_reason  # unchanged


def test_unpause_agent_clears_columns(session):
    a = _make_agent(session, framework="langchain")
    cti.pause_agent(session, a.id, "ADV", "reason")
    out = cti.unpause_agent(session, a.id, unpaused_by="ops@bank.in")
    assert out is True
    session.refresh(a)
    assert a.paused_at is None
    assert a.paused_reason is None
    assert a.paused_by is None


def test_unpause_no_op_if_not_paused(session):
    a = _make_agent(session, framework="langchain")
    out = cti.unpause_agent(session, a.id)
    assert out is False


def test_scan_does_not_pause_when_flag_off(session, monkeypatch):
    monkeypatch.delenv("ACP_THREAT_AUTO_PAUSE", raising=False)
    a = _make_agent(session, framework="langchain")
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    fake = [_adv("CRIT-MCP", severity="CRITICAL", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    out = cti.scan_all_agents(session)
    assert out["alerts_written"] == 1
    assert out["auto_paused"] == 0
    session.refresh(a)
    assert a.paused_at is None  # detection only, no pause


def test_scan_pauses_on_critical_when_flag_on(session, monkeypatch):
    monkeypatch.setenv("ACP_THREAT_AUTO_PAUSE", "1")
    a = _make_agent(session, framework="langchain")
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    fake = [_adv("CRIT-MCP-2", severity="CRITICAL", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    out = cti.scan_all_agents(session)
    assert out["alerts_written"] == 1
    assert out["auto_paused"] == 1
    assert out["auto_pause_enabled"] is True
    session.refresh(a)
    assert a.paused_at is not None
    assert "CRIT-MCP-2" in (a.paused_reason or "")
    # AUTO_PAUSE audit row written
    audits = session.query(AuditModel).filter(
        AuditModel.tool_name == "THREAT_IMPACT_AUTO_PAUSE",
    ).all()
    assert len(audits) == 1


def test_scan_pauses_on_dedup_when_flag_flipped_mid_cycle(session, monkeypatch):
    """v59.5.3 regression: if a previous scan wrote an alert with flag OFF,
    a subsequent scan with flag ON must STILL auto-pause (not dedup-skip)."""
    a = _make_agent(session, framework="langchain")
    fake = [_adv("DEDUP-PAUSE", severity="CRITICAL", affects_frameworks=["langchain"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    # First pass: flag OFF, alert written, no pause
    monkeypatch.delenv("ACP_THREAT_AUTO_PAUSE", raising=False)
    out1 = cti.scan_all_agents(session)
    assert out1["alerts_written"] == 1
    assert out1["auto_paused"] == 0
    session.refresh(a)
    assert a.paused_at is None
    # Second pass: flag ON, alert dedups but pause MUST fire
    monkeypatch.setenv("ACP_THREAT_AUTO_PAUSE", "1")
    out2 = cti.scan_all_agents(session)
    assert out2["alerts_written"] == 0  # deduped
    assert out2["deduped"] == 1
    assert out2["auto_paused"] == 1     # ← the fix
    session.refresh(a)
    assert a.paused_at is not None


def test_scan_does_not_pause_on_high_severity(session, monkeypatch):
    """Only CRITICAL advisories trigger auto-pause. HIGH/MEDIUM are alert-only."""
    monkeypatch.setenv("ACP_THREAT_AUTO_PAUSE", "1")
    a = _make_agent(session, framework="langchain")
    _seed_mcp(session, a.id, "https://litellm.bank.in")
    fake = [_adv("HIGH-MCP", severity="HIGH", affects_mcp_servers=["litellm"])]
    cti._load_advisories = lambda: fake  # type: ignore[assignment]
    out = cti.scan_all_agents(session)
    assert out["alerts_written"] == 1
    assert out["auto_paused"] == 0
    session.refresh(a)
    assert a.paused_at is None
