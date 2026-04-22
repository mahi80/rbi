"""Tests for the four P1 control depth-pass upgrades (2026-04-22, v21).

Covers:
  - Q14 FairnessChecker.enforce_decision() — 4/5ths rule + audit emit
  - Q21 StateManager — filesystem + in-memory backends, RTO/RPO metrics,
    audit emit on save/restore
  - Q25 PIIScanner — emission on scan/block/redact/clean
  - Q26 DataResidencyGuard — emission on allow + block
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from acp.config import FairnessConfig
from acp.controls.data_residency import DataResidencyGuard, DataResidencyException
from acp.controls.disaster_recovery import (
    FilesystemBackend,
    InMemoryBackend,
    StateManager,
)
from acp.controls.fairness import (
    FairnessChecker,
    FairnessDecision,
    FairnessViolation,
)
from acp.controls.pii_scanner import PIIScanner, PIIViolation


# ── Helper: a dummy guard that captures emitted events ─────────────────


class _Tenant:
    business_unit = "test-bu"


class _Config:
    agent_name = "test-agent"
    tenant = _Tenant()


class _FakeGuard:
    """Minimal guard substitute: exposes ``_emit`` + a config shim so
    emit_tool_audit() can walk guard.config.agent_name and
    guard.config.tenant.business_unit without crashing."""

    def __init__(self) -> None:
        self.events: list = []
        self.config = _Config()

    def _emit(self, event) -> None:
        self.events.append(event)


# ── Q14 Fairness ───────────────────────────────────────────────────────


def test_q14_enforce_allows_when_below_sample_floor():
    """First N decisions are always allowed (not enough data to judge)."""
    fc = FairnessChecker(FairnessConfig())
    g = _FakeGuard()
    # 5 decisions < default min_outcomes_before_enforcing=30
    for i in range(5):
        d = fc.enforce_decision("hire", "group_a", positive=True, guard=g)
        assert d.allowed
    assert len(g.events) == 5


def test_q14_enforce_blocks_when_4_5ths_rule_violated():
    """Once sample size is sufficient, a grant pushing ratio below 0.8 blocks."""
    fc = FairnessChecker(FairnessConfig())
    # Seed: group_a gets 40 positives / 40 total (rate 1.0)
    #       group_b gets 5 positives / 40 total (rate 0.125)
    # Ratio B/A = 0.125 → well below 0.8 → any additional positive for B
    # or negative for B (which still leaves ratio low) should block.
    for _ in range(40):
        fc.record_outcome("hire", "group_a", positive=True)
    for _ in range(5):
        fc.record_outcome("hire", "group_b", positive=True)
    for _ in range(35):
        fc.record_outcome("hire", "group_b", positive=False)

    # Now try to GRANT a positive to group_b — ratio would still be ~0.15
    # after this hypothetical, below threshold.
    # But wait: granting a positive to B RAISES B's rate, which RAISES the
    # ratio. So the violation case is trying to grant to a group that
    # stays below threshold. Let's instead test denying a positive to B
    # which would keep ratio low — actually enforce_decision only tracks
    # whether the hypothetical outcome itself keeps the group below 4/5ths.
    d = fc.enforce_decision(
        "hire", "group_b", positive=False,
        guard=_FakeGuard(), raise_on_violation=False,
    )
    assert not d.allowed
    assert d.disparate_impact_ratio < 0.8
    assert "4/5ths rule violated" in d.reason


def test_q14_enforce_raises_on_violation_by_default():
    fc = FairnessChecker(FairnessConfig())
    for _ in range(40):
        fc.record_outcome("loan", "group_a", positive=True)
    for _ in range(40):
        fc.record_outcome("loan", "group_b", positive=False)
    with pytest.raises(FairnessViolation):
        fc.enforce_decision("loan", "group_b", positive=False, guard=_FakeGuard())


def test_q14_emits_audit_event_on_every_decision():
    fc = FairnessChecker(FairnessConfig())
    g = _FakeGuard()
    fc.enforce_decision("promo", "group_a", positive=True, guard=g)
    fc.enforce_decision("promo", "group_b", positive=True, guard=g)
    assert len(g.events) == 2
    # event.data should carry our custom tool_name + control Q
    data = g.events[0].data
    assert "q14_fairness" in data.get("tool", "")


# ── Q21 Disaster Recovery ──────────────────────────────────────────────


def test_q21_inmemory_backend_roundtrip():
    sm = StateManager(agent_name="a1", backend=InMemoryBackend())
    sm.save_checkpoint("cp1", step=1, state={"messages": ["hi"]})
    sm.save_checkpoint("cp2", step=2, state={"messages": ["hi", "there"]})
    restored = sm.restore_latest()
    assert restored == {"messages": ["hi", "there"]}


def test_q21_filesystem_backend_survives_new_manager(tmp_path: Path):
    """Critical DR property: a fresh StateManager instance can restore
    checkpoints written by a prior one. Tests the persistence contract."""
    root = tmp_path / "acp-cp"
    sm1 = StateManager(agent_name="a1", backend=FilesystemBackend(str(root)))
    sm1.save_checkpoint("cp1", step=1, state={"k": "v"})
    # Simulate a process restart — build a fresh manager pointed at same dir
    sm2 = StateManager(agent_name="a1", backend=FilesystemBackend(str(root)))
    assert sm2.restore_latest() == {"k": "v"}


def test_q21_dr_metrics_populated(tmp_path: Path):
    sm = StateManager(agent_name="a1", backend=FilesystemBackend(str(tmp_path)))
    sm.save_checkpoint("cp1", step=1, state={"k": "v"})
    sm.restore_latest()
    m = sm.dr_metrics()
    assert m["checkpoints_saved"] == 1
    assert m["checkpoints_restored"] == 1
    assert m["last_save_duration_ms"] >= 0
    assert m["last_restore_duration_ms_rto"] >= 0
    assert m["rpo_seconds_at_last_restore"] >= 0
    assert m["backend_type"] == "FilesystemBackend"


def test_q21_emits_on_save_and_restore():
    g = _FakeGuard()
    sm = StateManager(agent_name="a1", backend=InMemoryBackend(), guard=g)
    sm.save_checkpoint("cp1", step=1, state={"k": "v"})
    sm.restore_latest()
    tools = [e.data.get("tool", "") for e in g.events]
    assert any("q21_dr.checkpoint_save" in t for t in tools)
    assert any("q21_dr.checkpoint_restore" in t for t in tools)


def test_q21_clear_old_keeps_last_n(tmp_path: Path):
    sm = StateManager(agent_name="a1", backend=FilesystemBackend(str(tmp_path)))
    for i in range(7):
        sm.save_checkpoint(f"cp{i}", step=i, state={"i": i})
    removed = sm.clear_old(keep_last=3)
    assert removed == 4
    assert len(sm.list_checkpoints()) == 3


def test_q21_filesystem_survives_corrupt_checkpoint(tmp_path: Path):
    """A corrupt JSON file on disk should not crash load()."""
    sm = StateManager(agent_name="a1", backend=FilesystemBackend(str(tmp_path)))
    sm.save_checkpoint("cp_good", step=1, state={"k": "v"})
    # Corrupt a newer checkpoint
    bad = tmp_path / "a1" / "cp_bad.json"
    bad.write_text("{ this is not json", encoding="utf-8")
    # restore_latest should still recover cp_good (bad one filters out)
    assert sm.restore_latest() == {"k": "v"}


# ── Q25 PII Scanner ────────────────────────────────────────────────────


def test_q25_emits_on_clean_scan():
    """Clean text still emits so the operator can prove the scanner ran."""
    g = _FakeGuard()
    scanner = PIIScanner(mode="log", guard=g)
    scanner.check_and_enforce("hello there nothing sensitive", context="output")
    assert len(g.events) == 1
    assert g.events[0].data["result"]["has_pii"] is False


def test_q25_emits_on_redact():
    g = _FakeGuard()
    scanner = PIIScanner(mode="redact", guard=g)
    out = scanner.check_and_enforce("Email: user@example.com", context="output")
    assert "REDACTED" in out
    assert len(g.events) == 1
    assert g.events[0].data["result"]["has_pii"] is True


def test_q25_emits_on_block_then_raises():
    g = _FakeGuard()
    scanner = PIIScanner(mode="block", guard=g)
    with pytest.raises(PIIViolation):
        # Aadhaar pattern: 12 digits in 4-4-4 groups
        scanner.check_and_enforce("Customer aadhaar: 1234 5678 9012", context="input")
    assert len(g.events) == 1
    assert g.events[0].data["result"]["has_pii"] is True
    assert "block" in g.events[0].data["tool"]


def test_q25_scan_without_enforce_is_still_safe():
    """scan() alone shouldn't emit (no policy decision made yet)."""
    g = _FakeGuard()
    scanner = PIIScanner(mode="log", guard=g)
    scanner.scan("Email: user@example.com")
    # scan is a pure function; emission only on check_and_enforce
    assert g.events == []


# ── Q26 Data Residency ────────────────────────────────────────────────


def test_q26_emits_on_allowed_endpoint():
    g = _FakeGuard()
    drg = DataResidencyGuard(agent_region="IN", guard=g)
    result = drg.check_endpoint("https://api.ap-south-1.amazonaws.com/data", context="llm_call")
    assert result is None  # allowed
    assert len(g.events) == 1
    assert g.events[0].data["result"]["allowed"] is True


def test_q26_emits_on_blocked_endpoint():
    g = _FakeGuard()
    drg = DataResidencyGuard(agent_region="IN", guard=g)
    result = drg.check_endpoint("https://api.eu-west-1.amazonaws.com/data", context="llm_call")
    assert result is not None  # blocked
    assert len(g.events) == 1
    assert g.events[0].data["result"]["allowed"] is False


def test_q26_enforce_raises_and_emits():
    g = _FakeGuard()
    drg = DataResidencyGuard(agent_region="EU", guard=g)
    with pytest.raises(DataResidencyException):
        drg.enforce("https://api.us-east-1.amazonaws.com/data", context="tool_call")
    # One emit from the inner check_endpoint call
    assert len(g.events) == 1
    assert g.events[0].data["result"]["allowed"] is False


def test_q26_localhost_is_always_allowed():
    g = _FakeGuard()
    drg = DataResidencyGuard(agent_region="IN", guard=g)
    assert drg.check_endpoint("http://localhost:8000/x") is None
    assert g.events[0].data["result"]["allowed"] is True
