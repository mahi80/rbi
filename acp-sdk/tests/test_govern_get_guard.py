"""v0.8.2 — govern() hands the guard back for custom agents."""

from __future__ import annotations

import pytest

from acp import ACPGuard, ACPViolation, get_guard, govern


class _Orchestrator:
    """A custom agent with nothing auto-wrappable (no .tools, no tool-ish methods)."""

    def handle(self, alert):
        return {"alert": alert}


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch, tmp_path):
    monkeypatch.setenv("ACP_HOME", str(tmp_path))  # isolate the per-machine agent registry


class _Slotted:
    __slots__ = ("x",)

    def __init__(self):
        self.x = 1


def test_govern_attaches_guard_and_get_guard_returns_it(monkeypatch):
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    orch = _Orchestrator()
    governed = govern(orch, name="soc-test", bu="security", framework="generic", budget=1.0)
    assert governed is orch
    guard = get_guard(governed)
    assert isinstance(guard, ACPGuard)
    assert guard.config.agent_name == "soc-test"


def test_guard_handle_is_usable_for_manual_tool_calls(monkeypatch):
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    orch = govern(
        _Orchestrator(),
        name="soc-test2",
        framework="generic",
        max_iterations=2,
        # govern() runs Q30 closed (default-deny): a custom agent names its tools up front
        governance_config={"tool_permissions": {"allowlist": ["specialist.auth.investigate"]}},
    )
    guard = get_guard(orch)
    guard.pre_tool_call("specialist.auth.investigate", {"alert_id": "a1"})
    guard.post_tool_call("specialist.auth.investigate", result={}, success=True)
    guard.pre_tool_call("specialist.auth.investigate", {"alert_id": "a2"})
    guard.post_tool_call("specialist.auth.investigate", result={}, success=True)
    with pytest.raises(ACPViolation):  # Q1 loop guard trips on the 3rd call
        guard.pre_tool_call("specialist.auth.investigate", {"alert_id": "a3"})


def test_get_guard_is_none_for_ungoverned_object():
    assert get_guard(_Orchestrator()) is None
    assert get_guard(None) is None


def test_govern_survives_objects_that_refuse_attributes(monkeypatch):
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    obj = _Slotted()
    assert govern(obj, name="slotted", framework="generic") is obj
    assert get_guard(obj) is None  # no handle, but govern() did not fail
