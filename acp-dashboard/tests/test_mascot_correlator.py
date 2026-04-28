"""v58.4 — multi-signal correlation engine tests.

Gates:
  1. Single signal NEVER triggers a correlated pattern (the whole point)
  2. Two required signals on the SAME agent within window → meta-alert
  3. Same two signals on DIFFERENT agents do NOT trigger (when same_agent=True)
  4. Outside-window signals do NOT trigger
  5. Correlated meta-alert references the constituent alert ids
  6. Signature is dedup-keyed per (pattern, agent, ISO-week) so re-running
     the detector with the same buffer doesn't double-emit
  7. Correlated_pattern + morning_digest are EXCLUDED from the lookback
     buffer (no recursion on our own output, no signal noise from digests)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import mascot_correlator as corr  # noqa: E402
from db import Base, MascotAlertModel  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _make_row(*, alert_id: str, issue_type: str, agent_id: str | None,
              created_at: datetime, severity: str = "HIGH",
              context: dict | None = None):
    """Synthetic alert object — duck-typed for `find_correlations`."""
    return SimpleNamespace(
        id=alert_id,
        issue_type=issue_type,
        agent_id=agent_id,
        severity=severity,
        title=f"{issue_type} on {agent_id}",
        context_json=json.dumps(context or {"agent_name": agent_id, "bu": "lending"}),
        created_at=created_at,
    )


# ── Gate 1: lone signal does NOT trigger ────────────────────────────────

def test_single_control_spike_alone_does_not_correlate():
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-1", created_at=now - timedelta(minutes=2)),
    ]
    out = corr.find_correlations(rows, now=now)
    assert out == []


# ── Gate 2: two required signals on same agent → meta-alert ────────────

def test_compromised_pattern_fires_when_both_signals_same_agent():
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-1", created_at=now - timedelta(minutes=3)),
        _make_row(alert_id="a2", issue_type="budget_runaway",
                  agent_id="ag-1", created_at=now - timedelta(minutes=2)),
    ]
    out = corr.find_correlations(rows, now=now)
    matched = [a for a in out if a["context"]["pattern_name"] == "agent_compromised_suspect"]
    assert len(matched) == 1
    meta = matched[0]
    assert meta["severity"] == "CRITICAL"
    assert meta["issue_type"] == "correlated_pattern"
    assert meta["agent_id"] == "ag-1"
    # Verify the constituent ids surfaced to the operator
    constituent_ids = meta["context"]["constituent_alert_ids"]
    assert set(constituent_ids) == {"a1", "a2"}


def test_attack_silenced_pattern_fires_critical():
    """heartbeat_silence + threat_detection_open on same agent → CRITICAL."""
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="hb1", issue_type="heartbeat_silence",
                  agent_id="ag-2", created_at=now - timedelta(minutes=1)),
        _make_row(alert_id="td1", issue_type="threat_detection_open",
                  agent_id="ag-2", created_at=now - timedelta(minutes=2)),
    ]
    out = corr.find_correlations(rows, now=now)
    matches = [a for a in out if a["context"]["pattern_name"] == "active_attack_silenced_agent"]
    assert len(matches) == 1
    assert matches[0]["severity"] == "CRITICAL"


# ── Gate 3: signals on DIFFERENT agents must NOT trigger ───────────────

def test_signals_on_different_agents_do_not_correlate():
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-A", created_at=now - timedelta(minutes=1)),
        _make_row(alert_id="a2", issue_type="budget_runaway",
                  agent_id="ag-B", created_at=now - timedelta(minutes=1)),
    ]
    out = corr.find_correlations(rows, now=now)
    assert all(o["context"]["pattern_name"] != "agent_compromised_suspect" for o in out)


# ── Gate 4: outside-window signals do NOT trigger ──────────────────────

def test_outside_window_signals_do_not_correlate():
    """The two signals are on the same agent but separated by 60 min —
    the agent_compromised_suspect window is 10 min, so it must NOT fire."""
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-1", created_at=now - timedelta(minutes=60)),
        _make_row(alert_id="a2", issue_type="budget_runaway",
                  agent_id="ag-1", created_at=now - timedelta(minutes=1)),
    ]
    out = corr.find_correlations(rows, now=now)
    assert all(o["context"]["pattern_name"] != "agent_compromised_suspect" for o in out)


# ── Gate 5: meta-alert carries the constituent ids ─────────────────────

def test_meta_alert_carries_constituent_summary():
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="x1", issue_type="control_spike",
                  agent_id="ag-9", created_at=now),
        _make_row(alert_id="x2", issue_type="budget_runaway",
                  agent_id="ag-9", created_at=now),
    ]
    out = corr.find_correlations(rows, now=now)
    meta = next(a for a in out if a["context"]["pattern_name"] == "agent_compromised_suspect")
    summary = meta["context"]["constituents"]
    assert {s["id"] for s in summary} == {"x1", "x2"}
    assert {s["issue_type"] for s in summary} == {"control_spike", "budget_runaway"}


# ── Gate 6: signature dedup-keyed per (pattern, agent, week) ───────────

def test_signature_is_per_pattern_per_agent_per_week():
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-1", created_at=now),
        _make_row(alert_id="a2", issue_type="budget_runaway",
                  agent_id="ag-1", created_at=now),
    ]
    out = corr.find_correlations(rows, now=now)
    sig = out[0]["signature"]
    iso_year, iso_week, _ = now.isocalendar()
    assert sig.startswith("correlated:agent_compromised_suspect:ag-1:")
    assert f"{iso_year}-W{iso_week:02d}" in sig


# ── Gate 7: detector excludes meta-alerts + digests from buffer ────────

def test_detector_skips_correlated_pattern_alerts_in_buffer(session):
    """If a previous tick already wrote a `correlated_pattern` row, the
    new detector tick MUST NOT recurse on it. Same for morning_digest
    cards (informational, not signal)."""
    now = datetime.utcnow()
    # Seed one of each that should be EXCLUDED:
    session.add(MascotAlertModel(
        id="meta_old", severity="CRITICAL", issue_type="correlated_pattern",
        agent_id="ag-1", title="t", message="m", action_cta_json="[]",
        context_json="{}", signature="correlated:x:ag-1:2026-W01",
        created_at=now - timedelta(minutes=5),
    ))
    session.add(MascotAlertModel(
        id="digest_old", severity="INFO", issue_type="morning_digest",
        agent_id=None, title="t", message="m", action_cta_json="[]",
        context_json="{}", signature="morning_digest:2026-04-26T08:00:00",
        created_at=now - timedelta(minutes=5),
    ))
    # Seed two signals that WOULD trigger agent_compromised_suspect.
    session.add(MascotAlertModel(
        id="sp1", severity="HIGH", issue_type="control_spike",
        agent_id="ag-1", title="t", message="m", action_cta_json="[]",
        context_json=json.dumps({"agent_name": "ag-1"}),
        signature="control_spike:ag-1:PII", created_at=now - timedelta(minutes=2),
    ))
    session.add(MascotAlertModel(
        id="br1", severity="HIGH", issue_type="budget_runaway",
        agent_id="ag-1", title="t", message="m", action_cta_json="[]",
        context_json=json.dumps({"agent_name": "ag-1"}),
        signature="budget_runaway:ag-1", created_at=now - timedelta(minutes=1),
    ))
    session.commit()

    out = corr.detect_correlated_signals(session, now=now)
    # Should produce exactly one meta-alert for agent_compromised_suspect
    matches = [a for a in out if a["context"]["pattern_name"] == "agent_compromised_suspect"]
    assert len(matches) == 1
    # Verify NOTHING references the meta_old or digest_old ids in constituents
    constituent_ids = matches[0]["context"]["constituent_alert_ids"]
    assert "meta_old" not in constituent_ids
    assert "digest_old" not in constituent_ids


# ── Bonus: extra_filter veto ───────────────────────────────────────────

def test_extra_filter_can_veto_a_match():
    """A pattern with extra_filter that returns False must NOT fire even
    when issue_types align."""
    veto_pattern = corr.CorrelationPattern(
        name="veto_test",
        issue_types=frozenset({"control_spike", "budget_runaway"}),
        severity="HIGH",
        same_agent=True,
        window_minutes=10,
        extra_filter=lambda alerts: False,  # always veto
    )
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-1", created_at=now),
        _make_row(alert_id="a2", issue_type="budget_runaway",
                  agent_id="ag-1", created_at=now),
    ]
    out = corr.find_correlations(rows, now=now, patterns=(veto_pattern,))
    assert out == []


# ── v59.6 — deterministic priority ordering ─────────────────────────────


def test_priority_orders_overlapping_pattern_emits():
    """When two patterns can match the same constituent set, the one
    with lower `priority` (higher-priority) emits first in the result
    list. Each pattern still emits its own dedup-keyed meta-alert; this
    test only locks the order so log review and operator UIs are
    deterministic.
    """
    high_priority = corr.CorrelationPattern(
        name="critical_pattern",
        issue_types=frozenset({"control_spike", "budget_runaway"}),
        severity="CRITICAL",
        same_agent=True,
        window_minutes=10,
        priority=10,
    )
    low_priority = corr.CorrelationPattern(
        name="info_pattern",
        issue_types=frozenset({"control_spike", "budget_runaway"}),
        severity="INFO",
        same_agent=True,
        window_minutes=10,
        priority=90,
    )
    now = datetime.utcnow()
    rows = [
        _make_row(alert_id="a1", issue_type="control_spike",
                  agent_id="ag-1", created_at=now),
        _make_row(alert_id="a2", issue_type="budget_runaway",
                  agent_id="ag-1", created_at=now),
    ]
    # Pass low first, high second — priority sort must reorder them.
    out = corr.find_correlations(
        rows, now=now, patterns=(low_priority, high_priority),
    )
    assert len(out) == 2
    assert out[0]["context"]["pattern_name"] == "critical_pattern"
    assert out[1]["context"]["pattern_name"] == "info_pattern"


def test_default_patterns_have_distinct_priorities():
    """Built-in patterns each declare an explicit priority so emit
    order is deterministic without relying on declaration order."""
    priorities = [p.priority for p in corr._DEFAULT_PATTERNS]
    assert len(set(priorities)) == len(priorities), \
        f"_DEFAULT_PATTERNS have duplicate priorities: {priorities}"
    # Sanity: at least one CRITICAL pattern is at the head of the
    # priority order.
    head = sorted(corr._DEFAULT_PATTERNS, key=lambda p: p.priority)[0]
    assert head.severity == "CRITICAL"


# ── v59.7 — cross-BU correlation (same_bu + min_count_per_type) ────────


def test_bu_wide_cost_shock_fires_on_3_agents_same_bu():
    """3 lending agents hit budget_runaway in 15 min → bu_wide_cost_shock
    meta-alert at HIGH. Single budget_runaway should NOT fire it."""
    now = datetime.utcnow()
    rows_3 = [
        _make_row(
            alert_id=f"br_{i}", issue_type="budget_runaway",
            agent_id=f"ag_lending_{i}", created_at=now,
            context={"bu": "lending", "agent_name": f"LendBot{i}"},
        )
        for i in range(3)
    ]
    out = corr.find_correlations(rows_3, now=now)
    matches = [a for a in out if a["context"]["pattern_name"] == "bu_wide_cost_shock"]
    assert len(matches) == 1
    assert matches[0]["severity"] == "HIGH"
    assert "lending" in (matches[0]["title"] + matches[0]["message"]).lower()
    # 3 distinct agents in constituents
    assert len(set(matches[0]["context"]["constituent_alert_ids"])) == 3


def test_bu_wide_cost_shock_silent_below_threshold():
    """Only 2 agents → below min_count_per_type=3 → no fire."""
    now = datetime.utcnow()
    rows_2 = [
        _make_row(
            alert_id=f"br_{i}", issue_type="budget_runaway",
            agent_id=f"ag_lending_{i}", created_at=now,
            context={"bu": "lending"},
        )
        for i in range(2)
    ]
    out = corr.find_correlations(rows_2, now=now)
    assert all(
        a["context"]["pattern_name"] != "bu_wide_cost_shock" for a in out
    )


def test_bu_wide_cost_shock_silent_when_split_across_bus():
    """3 agents but each in a different BU → not a BU-wide shock,
    so the pattern shouldn't fire."""
    now = datetime.utcnow()
    rows_split = [
        _make_row(
            alert_id="br_l", issue_type="budget_runaway",
            agent_id="ag_l", created_at=now,
            context={"bu": "lending"},
        ),
        _make_row(
            alert_id="br_t", issue_type="budget_runaway",
            agent_id="ag_t", created_at=now,
            context={"bu": "treasury"},
        ),
        _make_row(
            alert_id="br_o", issue_type="budget_runaway",
            agent_id="ag_o", created_at=now,
            context={"bu": "ops"},
        ),
    ]
    out = corr.find_correlations(rows_split, now=now)
    assert all(
        a["context"]["pattern_name"] != "bu_wide_cost_shock" for a in out
    )
