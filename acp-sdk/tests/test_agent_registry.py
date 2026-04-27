"""Tests for ACP Agent Registry — per-machine 5-agent cap for Community tier."""

import json
import pytest

from acp.agent_registry import register_agent, list_agent_names, _registry_path
from acp.errors import ACPLicenseLimitError


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    """Every test gets a fresh ~/.acp/ inside tmp_path so the developer's
    real registry is never touched and tests don't pollute each other."""
    monkeypatch.setenv("ACP_HOME", str(tmp_path))
    yield


def test_register_first_agent_returns_count_1():
    assert register_agent("loan-app", max_agents=5) == 1
    assert list_agent_names() == ["loan-app"]


def test_register_existing_agent_idempotent():
    register_agent("loan-app", max_agents=5)
    # Re-registering the same name does not increment and does not raise
    assert register_agent("loan-app", max_agents=5) == 1
    assert register_agent("loan-app", max_agents=5) == 1
    assert list_agent_names() == ["loan-app"]


def test_register_5_distinct_agents_under_cap_succeeds():
    for i, n in enumerate(["a", "b", "c", "d", "e"], start=1):
        assert register_agent(n, max_agents=5) == i
    assert sorted(list_agent_names()) == ["a", "b", "c", "d", "e"]


def test_register_6th_distinct_agent_raises():
    for n in ["a", "b", "c", "d", "e"]:
        register_agent(n, max_agents=5)
    with pytest.raises(ACPLicenseLimitError):
        register_agent("f", max_agents=5)
    # Failed registration must not have been persisted
    assert "f" not in list_agent_names()
    assert len(list_agent_names()) == 5


def test_error_message_contains_upgrade_url():
    for n in ["a", "b", "c", "d", "e"]:
        register_agent(n, max_agents=5)
    with pytest.raises(ACPLicenseLimitError) as exc_info:
        register_agent("f", max_agents=5)
    msg = str(exc_info.value)
    assert "https://acpgovernance.com/upgrade" in msg
    assert "ACP_LICENSE_KEY" in msg


def test_higher_max_agents_allows_6th():
    """License-key bypass: caller passes the higher cap that PRO/ENTERPRISE returns."""
    for n in ["a", "b", "c", "d", "e"]:
        register_agent(n, max_agents=5)
    # Now the same registry, but caller has a license that raised the cap to 50
    assert register_agent("f", max_agents=50) == 6
    assert register_agent("g", max_agents=50) == 7


def test_idempotent_existing_name_under_cap_does_not_check_cap():
    """Re-registering an existing name when count == max_agents must not raise."""
    for n in ["a", "b", "c", "d", "e"]:
        register_agent(n, max_agents=5)
    # We're at the cap; re-registering an existing name is a no-op, not a violation
    assert register_agent("a", max_agents=5) == 5


def test_persistence_across_calls():
    register_agent("a", max_agents=5)
    register_agent("b", max_agents=5)
    register_agent("c", max_agents=5)
    # Simulate a fresh process by reading via list_agent_names() (re-loads file)
    assert sorted(list_agent_names()) == ["a", "b", "c"]


def test_corrupt_json_recovers_with_empty_registry():
    # First write something so the file exists
    register_agent("seed", max_agents=5)
    # Now corrupt it
    p = _registry_path()
    p.write_text("{not valid json", encoding="utf-8")
    # Reading recovers gracefully
    assert list_agent_names() == []
    # Subsequent registration works (registry is rebuilt fresh)
    assert register_agent("post-recovery", max_agents=5) == 1
    assert list_agent_names() == ["post-recovery"]


def test_missing_registry_file_returns_empty():
    """Brand-new install: ~/.acp/agents.json does not exist yet."""
    assert list_agent_names() == []


def test_registry_file_contains_first_seen_timestamp():
    register_agent("loan-app", max_agents=5)
    p = _registry_path()
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["agents"][0]["name"] == "loan-app"
    assert "first_seen" in data["agents"][0]
    # ISO 8601 with timezone: e.g. "2026-04-27T18:42:01.123456+00:00"
    assert "T" in data["agents"][0]["first_seen"]
