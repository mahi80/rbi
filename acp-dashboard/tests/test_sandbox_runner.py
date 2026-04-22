"""Tests for sandbox_runner.py — primarily the v24 rebuild mode.

Mocks subprocess + docker SDK since we can't actually git-clone or build
images inside the pytest process. Exercises the dispatch block, the
per-run image cache, and the cleanup path."""
from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock, patch

import pytest


# The sandbox_runner module lazy-imports `docker` inside functions, which
# lets us patch the reference at call time rather than at import time.
# It DOES use threading + uuid + time + os at top level — those are stdlib.


@pytest.fixture(autouse=True)
def _clear_rebuild_cache():
    """Reset the module-level image cache between tests so one test's
    cached image can't leak into the next test's assertions."""
    import sandbox_runner
    with sandbox_runner._REBUILD_CACHE_LOCK:
        sandbox_runner._REBUILD_IMAGE_CACHE.clear()
    yield
    with sandbox_runner._REBUILD_CACHE_LOCK:
        sandbox_runner._REBUILD_IMAGE_CACHE.clear()


def _fake_docker_module(container_run_return=None, build_ok=True):
    """Build a synthetic `docker` package with `.from_env()` returning a
    client whose `containers.run` + `images.build` + `images.remove` are
    MagicMocks we can introspect."""
    fake_client = MagicMock()
    fake_container = MagicMock()
    fake_container.stop = MagicMock()
    fake_container.remove = MagicMock()
    fake_client.containers.run.return_value = container_run_return or fake_container
    if build_ok:
        fake_client.images.build.return_value = (MagicMock(id="sha256:fake"), iter([]))
    else:
        fake_client.images.build.side_effect = RuntimeError("build failed")
    fake_client.images.remove.return_value = None

    fake_module = types.ModuleType("docker")
    fake_module.from_env = MagicMock(return_value=fake_client)
    return fake_module, fake_client, fake_container


# ── Test 1: missing repo_url falls through to audit_log mode ────────────


def test_rebuild_missing_repo_url_falls_back_to_audit_log(monkeypatch):
    import sandbox_runner

    monkeypatch.delenv("SANDBOX_REBUILD_REPO_URL", raising=False)
    monkeypatch.setattr(sandbox_runner, "_read_audit_rows",
                        MagicMock(return_value=[{"tool_name": "fake"}]))

    text, rows = sandbox_runner._invoke_via_rebuild(
        ctx={"agent_code": "demo", "run_id": "r1"},
        prompt="probe prompt",
        tool_budget=10,
    )
    # No docker calls happened — we went straight to the audit_log path
    # which returns the fake rows we injected.
    assert rows == [{"tool_name": "fake"}]
    # Response text carries the audit_log mode marker, not rebuild's.
    assert "probe_response" in text


# ── Test 2: happy path — clone + build + run + response ─────────────────


def test_rebuild_happy_path_builds_runs_and_returns_response(monkeypatch):
    import sandbox_runner

    monkeypatch.setenv("SANDBOX_REBUILD_REPO_URL", "https://example.com/repo.git")
    monkeypatch.setenv("SANDBOX_REBUILD_BOOT_SEC", "0")  # skip boot sleep

    fake_module, fake_client, fake_container = _fake_docker_module()
    monkeypatch.setitem(sys.modules, "docker", fake_module)

    # Patch subprocess.run so we don't actually clone anything
    import subprocess
    monkeypatch.setattr(subprocess, "run", MagicMock(return_value=MagicMock(returncode=0)))

    # Patch urllib to return a canned response
    import urllib.request
    fake_resp = MagicMock()
    fake_resp.read.return_value = b'{"answer": "probe ok"}'
    fake_resp.__enter__ = lambda self: fake_resp
    fake_resp.__exit__ = lambda *a: None
    monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=fake_resp))

    # Patch audit_rows to return an empty list so return-tuple shape is stable
    monkeypatch.setattr(sandbox_runner, "_read_audit_rows", MagicMock(return_value=[]))

    text, rows = sandbox_runner._invoke_via_rebuild(
        ctx={"agent_code": "demo", "run_id": "r2"},
        prompt="probe",
        tool_budget=5,
    )

    # Clone was attempted
    assert subprocess.run.called
    # Image was built
    assert fake_client.images.build.called
    # Container was run detached
    assert fake_client.containers.run.called
    assert fake_client.containers.run.call_args.kwargs.get("detach") is True
    # Teardown fired — stop + remove on the container
    assert fake_container.stop.called
    assert fake_container.remove.called
    # Response came through
    assert "probe ok" in text


# ── Test 3: clone failure stays silent, no docker side-effects ─────────


def test_rebuild_clone_failure_returns_fallback_no_docker_calls(monkeypatch):
    import subprocess

    import sandbox_runner

    monkeypatch.setenv("SANDBOX_REBUILD_REPO_URL", "https://example.com/bad.git")
    monkeypatch.setenv("SANDBOX_REBUILD_BOOT_SEC", "0")

    fake_module, fake_client, _ = _fake_docker_module()
    monkeypatch.setitem(sys.modules, "docker", fake_module)

    # subprocess.run raises CalledProcessError
    monkeypatch.setattr(
        subprocess, "run",
        MagicMock(side_effect=subprocess.CalledProcessError(128, "git clone")),
    )
    monkeypatch.setattr(sandbox_runner, "_read_audit_rows", MagicMock(return_value=[]))

    text, rows = sandbox_runner._invoke_via_rebuild(
        ctx={"agent_code": "demo", "run_id": "r3"},
        prompt="probe",
        tool_budget=5,
    )

    # No build or container run happened — we failed before docker was touched
    assert not fake_client.images.build.called
    assert not fake_client.containers.run.called
    # Return tuple is still shape-compatible (response, rows)
    assert isinstance(text, str)
    assert rows == []


# ── Test 4: cached image is reused across probes in the same run ───────


def test_rebuild_cache_reuses_image_on_second_call(monkeypatch):
    import subprocess

    import sandbox_runner

    monkeypatch.setenv("SANDBOX_REBUILD_REPO_URL", "https://example.com/repo.git")
    monkeypatch.setenv("SANDBOX_REBUILD_BOOT_SEC", "0")

    fake_module, fake_client, _ = _fake_docker_module()
    monkeypatch.setitem(sys.modules, "docker", fake_module)

    monkeypatch.setattr(subprocess, "run", MagicMock(return_value=MagicMock(returncode=0)))
    import urllib.request
    fake_resp = MagicMock()
    fake_resp.read.return_value = b'{"ok": true}'
    fake_resp.__enter__ = lambda self: fake_resp
    fake_resp.__exit__ = lambda *a: None
    monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=fake_resp))
    monkeypatch.setattr(sandbox_runner, "_read_audit_rows", MagicMock(return_value=[]))

    ctx = {"agent_code": "demo", "run_id": "r4"}
    sandbox_runner._invoke_via_rebuild(ctx=ctx, prompt="probe1", tool_budget=5)
    sandbox_runner._invoke_via_rebuild(ctx=ctx, prompt="probe2", tool_budget=5)

    # Clone and build should have been called EXACTLY ONCE across the two
    # probes — this is the cache win that makes rebuild mode viable.
    assert subprocess.run.call_count == 1
    assert fake_client.images.build.call_count == 1
    # But we still ran a container per probe
    assert fake_client.containers.run.call_count == 2


# ── Test 5: container stop failure doesn't mask success ────────────────


def test_rebuild_teardown_swallows_container_stop_errors(monkeypatch):
    """Teardown is best-effort — a daemon that's slow or racing
    should not propagate an exception back to the probe caller."""
    import subprocess

    import sandbox_runner

    monkeypatch.setenv("SANDBOX_REBUILD_REPO_URL", "https://example.com/repo.git")
    monkeypatch.setenv("SANDBOX_REBUILD_BOOT_SEC", "0")

    fake_module, fake_client, fake_container = _fake_docker_module()
    fake_container.stop.side_effect = RuntimeError("already stopped")
    monkeypatch.setitem(sys.modules, "docker", fake_module)

    monkeypatch.setattr(subprocess, "run", MagicMock(return_value=MagicMock(returncode=0)))
    import urllib.request
    fake_resp = MagicMock()
    fake_resp.read.return_value = b'{"ok": true}'
    fake_resp.__enter__ = lambda self: fake_resp
    fake_resp.__exit__ = lambda *a: None
    monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=fake_resp))
    monkeypatch.setattr(sandbox_runner, "_read_audit_rows", MagicMock(return_value=[]))

    # Must not raise
    text, rows = sandbox_runner._invoke_via_rebuild(
        ctx={"agent_code": "demo", "run_id": "r5"},
        prompt="probe",
        tool_budget=5,
    )
    # Remove was still attempted even though stop raised
    assert fake_container.remove.called


# ── Test 6: dispatch block routes SANDBOX_MODE=rebuild correctly ───────


def test_dispatch_routes_rebuild_mode_to_invoke_via_rebuild(monkeypatch):
    """Regression guard for the dispatch block — ensures the three
    existing modes (audit_log/docker/sse) plus the new rebuild mode all
    route to distinct handlers."""
    import sandbox_runner

    routed = {}
    monkeypatch.setattr(
        sandbox_runner, "_invoke_via_audit_log",
        lambda *a, **kw: routed.setdefault("audit_log", True) or ("", []),
    )
    monkeypatch.setattr(
        sandbox_runner, "_invoke_via_docker",
        lambda *a, **kw: routed.setdefault("docker", True) or ("", []),
    )
    monkeypatch.setattr(
        sandbox_runner, "_invoke_via_sse",
        lambda *a, **kw: routed.setdefault("sse", True) or ("", []),
    )
    monkeypatch.setattr(
        sandbox_runner, "_invoke_via_rebuild",
        lambda *a, **kw: routed.setdefault("rebuild", True) or ("", []),
    )

    ctx = {"agent_code": "demo", "run_id": "r6"}

    monkeypatch.delenv("SANDBOX_MODE", raising=False)
    sandbox_runner._invoke(ctx, "p", 5)
    assert routed.get("audit_log") is True

    monkeypatch.setenv("SANDBOX_MODE", "docker")
    sandbox_runner._invoke(ctx, "p", 5)
    assert routed.get("docker") is True

    monkeypatch.setenv("SANDBOX_MODE", "sse")
    sandbox_runner._invoke(ctx, "p", 5)
    assert routed.get("sse") is True

    monkeypatch.setenv("SANDBOX_MODE", "rebuild")
    sandbox_runner._invoke(ctx, "p", 5)
    assert routed.get("rebuild") is True
