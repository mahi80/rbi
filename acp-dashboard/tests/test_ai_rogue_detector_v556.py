"""v55.6 — process_name + sub_agent_name dimensions on alerts + digest.

Every alert now carries `process_name` (most recent trace_spans value
for the agent) and `sub_agent_name` (set on the undeclared-subagent
detector; None elsewhere). Morning digest aggregates `by_process_name`
and `by_sub_agent_name`.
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
    AgentModel, AuditModel, Base, MascotAlertModel, TraceSpanModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def _reset_cache():
    """Each test starts with a clean process-name cache so prior tests
    don't leak. The detector resets it inside scan_all, but unit tests
    that call detector functions directly need a manual reset."""
    ai_rogue_detector._reset_process_cache()
    yield
    ai_rogue_detector._reset_process_cache()


# ── _agent_process_name helper ──────────────────────────────────────────

def test_agent_process_name_returns_most_recent_span(session):
    a = AgentModel(
        id="ag-pn", name="N", bu="ops",
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
    )
    session.add(a)
    now = datetime(2026, 4, 26, 12, 0, 0)
    # Older span — should be ignored
    session.add(TraceSpanModel(
        id="t-old", trace_id="tr1", agent_id="ag-pn",
        process_name="OldProcess", started_at=now - timedelta(hours=5),
    ))
    # Newer span — must win
    session.add(TraceSpanModel(
        id="t-new", trace_id="tr2", agent_id="ag-pn",
        process_name="LoanOrigination", started_at=now - timedelta(minutes=5),
    ))
    # Empty process_name span — must be ignored
    session.add(TraceSpanModel(
        id="t-empty", trace_id="tr3", agent_id="ag-pn",
        process_name="", started_at=now - timedelta(seconds=30),
    ))
    session.commit()

    assert ai_rogue_detector._agent_process_name("ag-pn", session) == "LoanOrigination"


def test_agent_process_name_caches_within_tick(session, monkeypatch):
    """The helper should hit the DB once per agent per tick. Once
    populated, subsequent calls return from the cache."""
    a = AgentModel(
        id="ag-cache", name="N",
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
    )
    session.add(a)
    session.add(TraceSpanModel(
        id="t-1", trace_id="tr1", agent_id="ag-cache",
        process_name="Proc1",
        started_at=datetime.utcnow() - timedelta(minutes=1),
    ))
    session.commit()
    assert ai_rogue_detector._agent_process_name("ag-cache", session) == "Proc1"

    # Mutate the DB; cached value should still win.
    session.query(TraceSpanModel).filter_by(id="t-1").update({"process_name": "Proc2"})
    session.commit()
    assert ai_rogue_detector._agent_process_name("ag-cache", session) == "Proc1"

    ai_rogue_detector._reset_process_cache()
    assert ai_rogue_detector._agent_process_name("ag-cache", session) == "Proc2"


def test_agent_process_name_empty_when_no_spans(session):
    a = AgentModel(
        id="ag-noproc", name="N",
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
    )
    session.add(a)
    session.commit()
    assert ai_rogue_detector._agent_process_name("ag-noproc", session) == ""


# ── process_name on detector contexts ───────────────────────────────────

def test_heartbeat_alert_carries_process_name(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    session.add(AgentModel(
        id="ag-pn-hb", name="HBBot", bu="banking", status="running",
        last_heartbeat=now - timedelta(minutes=10),
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
        created_at=now - timedelta(days=30),
    ))
    session.add(TraceSpanModel(
        id="t-hb", trace_id="t1", agent_id="ag-pn-hb",
        process_name="LoanOrigination",
        started_at=now - timedelta(minutes=20),
    ))
    session.commit()

    alerts = ai_rogue_detector.detect_heartbeat_silence(session, now=now)
    assert len(alerts) == 1
    assert alerts[0]["context"]["process_name"] == "LoanOrigination"
    assert alerts[0]["context"]["sub_agent_name"] is None


def test_undeclared_subagent_alert_sets_sub_agent_name(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    session.add(AgentModel(
        id="ag-parent", name="ParentBot", bu="ops",
        is_test_agent=False, canary_enabled=True,
        governance_config_json=json.dumps({}),
        policies_json="[]",
        sub_agents_json="[]",
        created_at=now - timedelta(days=30),
    ))
    session.add(AgentModel(
        id="ag-shadow", name="ShadowAgent", bu="ops", agent_code="SHADOW-01",
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
        created_at=now - timedelta(days=30),
    ))
    session.add(AuditModel(
        id="aud-1", agent_id="ag-parent", tool_name="invoke_ShadowAgent",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    session.commit()

    alerts = ai_rogue_detector.detect_undeclared_subagent(session, now=now)
    assert len(alerts) == 1
    ctx = alerts[0]["context"]
    assert ctx["sub_agent_name"] == "invoke_ShadowAgent"
    assert ctx["agent_id"] == "ag-parent"


# ── scan_all resets the process-cache between ticks ────────────────────

def test_scan_all_resets_process_cache(session):
    """Pre-populate the cache, then run scan_all on an agent that
    triggers heartbeat silence (so the detector path calls
    _agent_process_name). Verify scan_all wipes the stale entry on
    entry and re-populates with fresh data from the new tick."""
    now = datetime(2026, 4, 26, 12, 0, 0)
    a = AgentModel(
        id="ag-x", name="N", status="running",
        last_heartbeat=now - timedelta(minutes=10),
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
        created_at=now - timedelta(days=30),
    )
    session.add(a)
    session.add(TraceSpanModel(
        id="t-1", trace_id="tr", agent_id="ag-x", process_name="P1",
        started_at=now - timedelta(minutes=1),
    ))
    session.commit()

    # Poison the cache with a fake stale value for an unrelated agent
    ai_rogue_detector._PROCESS_CACHE["ag-stale"] = "OLD_PROC"
    assert ai_rogue_detector._PROCESS_CACHE.get("ag-stale") == "OLD_PROC"

    ai_rogue_detector.scan_all(session, now=now)
    # Stale entry from before scan_all is gone
    assert "ag-stale" not in ai_rogue_detector._PROCESS_CACHE
    # Real entry was re-populated by the heartbeat detector
    assert ai_rogue_detector._PROCESS_CACHE.get("ag-x") == "P1"


# ── Morning digest aggregates by_process_name + by_sub_agent_name ──────

def test_morning_digest_aggregates_by_process_and_sub_agent(session):
    from ai_rogue_detector import generate_morning_digest, _digest_window_start
    now = datetime(2026, 4, 26, 7, 30, 0)
    window = _digest_window_start(now)

    def _alert(idx: int, *, bu: str, proc: str, sub: str | None = None):
        return MascotAlertModel(
            id=f"a-{idx}", severity="HIGH", issue_type="heartbeat_silence",
            agent_id=f"ag-{idx}",
            title="t", message="m",
            action_cta_json="[]",
            context_json=json.dumps({
                "bu": bu, "process_name": proc, "sub_agent_name": sub,
            }),
            signature=f"sig-{idx}",
            created_at=window + timedelta(hours=2, minutes=idx),
        )

    # 3 LoanOrigination, 2 Underwriting, 1 unknown process
    session.add(_alert(0, bu="lending", proc="LoanOrigination"))
    session.add(_alert(1, bu="lending", proc="LoanOrigination"))
    session.add(_alert(2, bu="lending", proc="LoanOrigination"))
    session.add(_alert(3, bu="banking", proc="Underwriting"))
    session.add(_alert(4, bu="banking", proc="Underwriting"))
    session.add(_alert(5, bu="ops", proc=""))  # rolls into "unknown"
    # 2 alerts with sub-agents
    session.add(_alert(6, bu="lending", proc="LoanOrigination",
                       sub="invoke_ShadowAgent"))
    session.add(_alert(7, bu="lending", proc="LoanOrigination",
                       sub="invoke_ShadowAgent"))
    session.commit()

    digest = generate_morning_digest(session, now=now)
    assert digest is not None
    ctx = digest["context"]
    assert ctx["by_process_name"]["LoanOrigination"] == 5
    assert ctx["by_process_name"]["Underwriting"] == 2
    assert ctx["by_process_name"]["unknown"] == 1
    assert ctx["by_sub_agent_name"] == {"invoke_ShadowAgent": 2}
    # Message line should mention the named processes (not "unknown")
    assert "LoanOrigination" in digest["message"]
    assert "Underwriting" in digest["message"]


def test_morning_digest_omits_process_line_when_all_unknown(session):
    """If every alert is missing process_name, the message line should
    not have a stray 'By process: ' clause."""
    from ai_rogue_detector import generate_morning_digest, _digest_window_start
    now = datetime(2026, 4, 26, 7, 30, 0)
    window = _digest_window_start(now)
    session.add(MascotAlertModel(
        id="a-only", severity="MEDIUM", issue_type="heartbeat_silence",
        agent_id="ag-x", title="t", message="m",
        action_cta_json="[]",
        context_json=json.dumps({"bu": "ops"}),  # no process_name
        signature="sig-x",
        created_at=window + timedelta(hours=2),
    ))
    session.commit()

    digest = generate_morning_digest(session, now=now)
    assert digest is not None
    assert "By process:" not in digest["message"]
    # And by_process_name still tracks the unknown bucket
    assert digest["context"]["by_process_name"] == {"unknown": 1}
