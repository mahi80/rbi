"""Tests for the security boundary around customer pytest execution.

Two load-bearing properties (regression-locked here):

  1. The pytest container is launched with `network_mode="none"` by
     default. A hostile customer test_command must NOT be able to reach
     acp-postgres, acp-redis-cache, the license server, or any other
     service on the dashboard's docker network. The earlier code passed
     `network=acp-net` which co-located the test runner with prod
     services — exactly the network position you don't want untrusted
     code to occupy.

  2. The env allowlist must NOT bypass the sensitive-suffix /
     sensitive-prefix block. A customer's acp_sandbox.yaml that lists
     ACP_LICENSE_KEY in env_allowlist used to punch through the suffix
     filter; now it gets dropped silently with a debug log.
"""
from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock

import pytest


# ─── H4: pytest container network isolation ──────────────────────────────


def _stub_docker(monkeypatch):
    """Inject a fake `docker` module so the test doesn't need a real daemon."""
    fake_module = types.ModuleType("docker")
    fake_client = MagicMock()
    fake_container = MagicMock()
    fake_container.wait.return_value = {"StatusCode": 0}
    fake_client.containers.run.return_value = fake_container
    fake_client.images.build.return_value = (MagicMock(id="sha256:fake"), iter([]))
    fake_module.from_env = MagicMock(return_value=fake_client)
    sys.modules["docker"] = fake_module
    return fake_module, fake_client, fake_container


def test_customer_pytest_runs_with_network_none_by_default(monkeypatch, tmp_path):
    """Default pytest container network MUST be `none` — co-locating
    untrusted customer code with acp-postgres/acp-redis on `acp-net` is
    exactly the bug the H4 fix closes. This test regression-locks it."""
    import sandbox_runner
    _, fake_client, _ = _stub_docker(monkeypatch)
    monkeypatch.delenv("SANDBOX_PYTEST_NETWORK", raising=False)

    # Create a minimal pytest discovery target so the heuristic fires
    (tmp_path / "pytest.ini").write_text("[pytest]\n")

    # Force the image-build helper to short-circuit (we're not exercising it)
    monkeypatch.setattr(sandbox_runner, "_apply_clone_build_image",
                        MagicMock(return_value="acp-applyclone-img"))
    # Stub junit parsing so the helper returns early without needing a real file
    monkeypatch.setattr(sandbox_runner, "_parse_junit", MagicMock(return_value=[]))

    sandbox_runner._run_customer_pytest(
        ctx={"run_id": "test123", "agent_code": "demo"},
        local_repo_path=str(tmp_path),
    )

    fake_client.containers.run.assert_called_once()
    kwargs = fake_client.containers.run.call_args.kwargs
    assert kwargs.get("network_mode") == "none", (
        f"customer pytest container must default to network_mode=none — "
        f"got {kwargs.get('network_mode')!r}. This is a SECURITY regression: "
        f"see tests/test_customer_pytest_isolation.py docstring."
    )
    # Also verify network= (the older shared-network knob) is NOT passed
    assert "network" not in kwargs


def test_customer_pytest_network_overrideable_via_env(monkeypatch, tmp_path):
    """An installer who genuinely needs network for tests can opt in via
    SANDBOX_PYTEST_NETWORK — that's the explicit, documented escape hatch.
    Default-deny + opt-in is the right shape."""
    import sandbox_runner
    _, fake_client, _ = _stub_docker(monkeypatch)
    monkeypatch.setenv("SANDBOX_PYTEST_NETWORK", "acp-pytest-isolated")
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    monkeypatch.setattr(sandbox_runner, "_apply_clone_build_image",
                        MagicMock(return_value="acp-applyclone-img"))
    monkeypatch.setattr(sandbox_runner, "_parse_junit", MagicMock(return_value=[]))

    sandbox_runner._run_customer_pytest(
        ctx={"run_id": "test123", "agent_code": "demo"},
        local_repo_path=str(tmp_path),
    )
    kwargs = fake_client.containers.run.call_args.kwargs
    assert kwargs.get("network_mode") == "acp-pytest-isolated"


# ─── M3: env allowlist bypass closed ──────────────────────────────────────


def test_filter_env_drops_sensitive_suffix_even_when_allowlisted(monkeypatch):
    """Before the M3 fix, listing ACP_LICENSE_KEY in env_allowlist would
    short-circuit the sensitive-suffix block. Now suffix wins. This test
    catches anyone who accidentally re-orders the loop in the future."""
    import sandbox_runner
    monkeypatch.setenv("ACP_LICENSE_KEY", "lic-secret-shouldnt-leak")
    monkeypatch.setenv("MY_API_TOKEN", "should-be-dropped")
    monkeypatch.setenv("MY_API_PASSWORD", "should-be-dropped")
    monkeypatch.setenv("HARMLESS_VAR", "fine-to-pass")

    out = sandbox_runner._filter_env_for_pytest(
        allowlist=["ACP_LICENSE_KEY", "MY_API_TOKEN", "HARMLESS_VAR"]
    )
    # Sensitive ones MUST be dropped despite allowlist
    assert "ACP_LICENSE_KEY" not in out
    assert "MY_API_TOKEN" not in out
    assert "MY_API_PASSWORD" not in out
    # Non-sensitive allowlisted entry passes through
    assert out.get("HARMLESS_VAR") == "fine-to-pass"


def test_filter_env_drops_acp_prefix_even_when_allowlisted(monkeypatch):
    """ACP_* env vars carry our own license/dashboard config — never
    expose them to customer pytest even on explicit request."""
    import sandbox_runner
    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dashboard.acpgovernance.com")
    out = sandbox_runner._filter_env_for_pytest(allowlist=["ACP_DASHBOARD_URL"])
    assert "ACP_DASHBOARD_URL" not in out


def test_filter_env_passes_non_sensitive_essentials(monkeypatch):
    """PATH / HOME / LANG must always pass through so the container can
    actually run pytest. Without these, the test runner fails with cryptic
    'no such file or directory' errors."""
    import sandbox_runner
    monkeypatch.setenv("PATH", "/usr/local/bin:/usr/bin")
    monkeypatch.setenv("HOME", "/root")
    monkeypatch.setenv("LANG", "C.UTF-8")
    out = sandbox_runner._filter_env_for_pytest(allowlist=[])
    assert out.get("PATH") == "/usr/local/bin:/usr/bin"
    assert out.get("HOME") == "/root"
    assert out.get("LANG") == "C.UTF-8"
