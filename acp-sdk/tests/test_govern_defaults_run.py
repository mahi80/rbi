"""v0.8.2 — an agent governed with govern() defaults can actually run.

Two pre-existing blockers meant every tool call under the 1-line integration
raised before the tool ran:

* Q30 was closed (default_deny=True) with an EMPTY allowlist → ACP-730.
* The guard signed an intent in pre_tool_call and never passed it to the Q20
  control, which also verified against a *different* authenticator → ACP-720.
"""

from __future__ import annotations

import pytest

from acp import ACPConfig, ACPGuard, ACPViolation, get_guard, govern
from acp.config import AgentAuthConfig
from acp.controls.agent_auth import SignedIntent


class _Agent:
    def __init__(self):
        self.calls = 0
        self.tools = [self.lookup]

    def lookup(self, q: str = "") -> str:
        self.calls += 1
        return f"ok:{q}"


@pytest.fixture(autouse=True)
def _no_dashboard(monkeypatch, tmp_path):
    monkeypatch.setenv("ACP_HOME", str(tmp_path))  # isolate the per-machine agent registry
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    monkeypatch.delenv("ACP_TOOL_ALLOWLIST", raising=False)
    monkeypatch.delenv("ACP_TOOL_DEFAULT_DENY", raising=False)


def test_one_line_govern_lets_a_tool_run():
    a = govern(_Agent(), name="defaults-run", framework="generic")
    assert a.tools[0](q="x") == "ok:x"  # no ACP-730 / ACP-720 with defaults
    assert a.calls == 1
    g = get_guard(a)
    assert g.state.tool_call_count == 1


def test_allowlist_closes_q30():
    a = govern(
        _Agent(),
        name="allowlisted",
        framework="generic",
        governance_config={"tool_permissions": {"allowlist": ["something_else"]}},
    )
    with pytest.raises(ACPViolation) as exc:
        a.tools[0](q="x")
    assert exc.value.code == "ACP-730" and "NOT_IN_ALLOWLIST" in str(exc.value)
    assert a.calls == 0


def test_env_default_deny_closes_q30_without_allowlist(monkeypatch):
    monkeypatch.setenv("ACP_TOOL_DEFAULT_DENY", "true")
    a = govern(_Agent(), name="closed-by-env", framework="generic")
    with pytest.raises(ACPViolation) as exc:
        a.tools[0](q="x")
    assert exc.value.code == "ACP-730"


def test_q20_signs_intent_with_the_agents_own_identity_and_verifies_it():
    g = ACPGuard(
        ACPConfig(
            agent_name="signer",
            agent_auth=AgentAuthConfig(enable_agent_identity=True, enable_intent_signing=True),
        )
    )
    g.pre_tool_call("lookup", {"q": "x"})  # must not raise ACP-720
    starts = [e for e in g.state.events if e.event_type == "tool_call_start"]
    assert starts and starts[-1].data["intent_signature"]
    q20 = next(c for c in g._controls if getattr(c, "Q", None) == "Q20")
    assert q20._auth is g._authenticator  # one identity per agent


def test_q20_still_rejects_a_forged_intent():
    g = ACPGuard(
        ACPConfig(
            agent_name="verifier",
            agent_auth=AgentAuthConfig(enable_agent_identity=True, enable_intent_signing=True),
        )
    )
    q20 = next(c for c in g._controls if getattr(c, "Q", None) == "Q20")
    forged = SignedIntent(agent_id=g._agent_identity.agent_id, action="lookup", target="lookup",
                          args_hash="deadbeef0000", signature="not-a-real-signature")
    with pytest.raises(ACPViolation) as exc:
        q20.pre_check(tool_name="lookup", args={}, user_role=None, intent=forged)
    assert exc.value.code == "ACP-720"


def test_rate_limiter_is_configurable_via_governance_config_and_env(monkeypatch):
    a = govern(_Agent(), name="rl-config", framework="generic",
               governance_config={"rate_limiter": {"global_limit": 5000, "window_seconds": 30}})
    rl = get_guard(a).config.rate_limiter
    assert (rl.global_limit, rl.window_seconds) == (5000, 30)
    monkeypatch.setenv("ACP_RATE_LIMIT", "2500")
    monkeypatch.setenv("ACP_RATE_WINDOW_SEC", "10")
    b = govern(_Agent(), name="rl-env", framework="generic")
    rl = get_guard(b).config.rate_limiter
    assert (rl.global_limit, rl.window_seconds) == (2500, 10)
    monkeypatch.delenv("ACP_RATE_LIMIT"); monkeypatch.delenv("ACP_RATE_WINDOW_SEC")
    c = govern(_Agent(), name="rl-default", framework="generic")
    assert get_guard(c).config.rate_limiter.global_limit == 100  # default unchanged

