"""Tests for onboarding_pipeline.py — sandbox-verify-then-PR orchestrator (v60).

The whole point of this module is "verify before push" — so the load-bearing
test is `test_red_sandbox_does_not_push`. If that passes, the headline
guarantee holds. The other tests cover the failure planes that determine
which status the request lands in (SANDBOX_FAILED / PR_CREATE_FAILED / etc.)
and the retry-pr path.

We mock at the boundaries: subprocess for git, the sandbox runner module,
the github_pr module, and apply_report. The DB is mocked too — we don't
need a real SQLAlchemy session to test orchestration logic.
"""
from __future__ import annotations

import json
import sys
import types
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable
from unittest.mock import MagicMock, patch

import pytest


# ─── Fake DB layer ─────────────────────────────────────────────────────────

@dataclass
class _FakeOnb:
    """Stand-in for OnboardingRequestModel — only the fields the pipeline reads."""
    id: str = "onb-001"
    status: str = "APPROVED"
    repo_url: str = "https://github.com/acme/widget"
    git_branch: str = "main"
    git_token_encrypted: str = "encrypted-token"
    git_provider: str = "github"
    agent_code: str = "DEMO"
    agent_name: str = "Demo Agent"
    bu_name: str = "treasury"
    workflow_budget_usd: float = 5.0
    scan_report_json: str = field(default_factory=lambda: json.dumps({
        "integration_points": [{"file": "agent.py", "line": 10, "current_code": "agent = build()",
                                 "framework": "langgraph", "method": "compile"}],
        "recommended_config": {"agent_name": "demo", "budget": 5.0},
    }))
    governance_config_json: str = field(default_factory=lambda: json.dumps({
        "loop_guard": {"max_iterations": 25},
    }))
    agent_id: str = "agent-001"
    vuln_summary_json: str = field(default_factory=lambda: json.dumps({"HIGH": 1}))
    applied_branch: str = ""
    pr_url: str = ""
    pipeline_run_id: str = ""
    last_error: str = ""
    updated_at: Any = None
    # v60.1 — zip-upload onboarding fields
    source_type: str = "github"
    uploaded_code_zip: bytes = b""
    uploaded_code_filename: str = ""
    patched_bundle_data: bytes = b""
    patched_bundle_filename: str = ""
    applied_confirmed_at: Any = None


@dataclass
class _FakeRun:
    id: str = "run-001"
    status: str = "completed"  # completed | failed | running
    total_probes: int = 30
    passed_probes: int = 30
    failed_probes: int = 0
    skipped_probes: int = 0
    error: str = ""


class _FakeSession:
    """Minimal SQLAlchemy session shim. Only supports get/query/commit/add."""
    def __init__(self, onb: _FakeOnb, run: _FakeRun = None, probe_rows: list = None):
        self.onb = onb
        self.run = run
        self.probe_rows = probe_rows or []
        self.committed = False

    def get(self, model, pk):
        # Route by model __name__ since we don't import the real models
        name = model.__name__ if hasattr(model, "__name__") else str(model)
        if "Onboarding" in name and pk == self.onb.id:
            return self.onb
        if "SandboxTestRun" in name and self.run and pk == self.run.id:
            return self.run
        return None

    def query(self, model):
        return _FakeQuery(self, model)

    def add(self, *args, **kwargs):
        pass

    def commit(self):
        self.committed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class _FakeQuery:
    def __init__(self, session, model):
        self.session = session
        self.model = model

    def filter_by(self, **kwargs):
        return self

    def filter(self, *args):
        return self

    def all(self):
        name = self.model.__name__ if hasattr(self.model, "__name__") else str(self.model)
        if "SandboxProbeResult" in name:
            return self.session.probe_rows
        return []

    def first(self):
        return None


def _fake_session_factory(onb: _FakeOnb, run: _FakeRun = None, probe_rows: list = None):
    """Returns a callable that, when called, returns a context-manager session.
    Mirrors the real `agent_store._Session` shape."""
    @contextmanager
    def factory():
        yield _FakeSession(onb, run, probe_rows)
    return factory


# ─── Stub the `db` module so `from db import OnboardingRequestModel` works ─

@pytest.fixture(autouse=True)
def _stub_db_module(monkeypatch):
    """Inject a fake `db` module so the orchestrator's late-import works
    without us needing a real Postgres or SQLAlchemy stack.

    Real model classes carry __name__; the FakeSession routes lookups by
    that name. So all we need from `db` is a type with the right name."""
    fake_db = types.ModuleType("db")
    fake_db.OnboardingRequestModel = type("OnboardingRequestModel", (), {})
    fake_db.SandboxTestRunModel = type("SandboxTestRunModel", (), {})
    fake_db.SandboxProbeResultModel = type("SandboxProbeResultModel", (), {})
    monkeypatch.setitem(sys.modules, "db", fake_db)


# ─── Stub `app._decrypt_token` ─────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _stub_app_decrypt(monkeypatch):
    fake_app = types.ModuleType("app")
    fake_app._decrypt_token = MagicMock(return_value="ghp_decrypted")
    monkeypatch.setitem(sys.modules, "app", fake_app)


# ─── Stub apply_report ─────────────────────────────────────────────────────

@pytest.fixture
def stub_apply_report(monkeypatch):
    """Replace _run_apply_report so we don't need the SDK on PYTHONPATH."""
    import onboarding_pipeline
    mock = MagicMock(return_value=(True, ""))
    monkeypatch.setattr(onboarding_pipeline, "_run_apply_report", mock)
    return mock


# ─── Stub git clone via subprocess ─────────────────────────────────────────

@pytest.fixture
def stub_git_clone(monkeypatch):
    import onboarding_pipeline
    fake_run = MagicMock(returncode=0, stderr="", stdout="")
    monkeypatch.setattr(onboarding_pipeline.subprocess, "run", MagicMock(return_value=fake_run))
    return fake_run


# ─── Stub run_sandbox to return a known run_id without spawning a thread ──

@pytest.fixture
def stub_run_sandbox(monkeypatch):
    fake_sandbox_runner = types.ModuleType("sandbox_runner")
    fake_sandbox_runner.run_sandbox = MagicMock(return_value="run-001")
    fake_sandbox_runner._broadcast = MagicMock()  # used by _broadcast() helper
    monkeypatch.setitem(sys.modules, "sandbox_runner", fake_sandbox_runner)
    return fake_sandbox_runner.run_sandbox


# ─── Stub github_pr ────────────────────────────────────────────────────────

@pytest.fixture
def stub_github_pr(monkeypatch):
    fake = types.ModuleType("github_pr")

    class FakeInsufficientTokenScopeError(Exception):
        pass

    class FakePROpenError(Exception):
        pass

    fake.InsufficientTokenScopeError = FakeInsufficientTokenScopeError
    fake.PROpenError = FakePROpenError
    fake.open_pr = MagicMock(return_value="https://github.com/acme/widget/pull/42")
    fake.render_pr_body = MagicMock(return_value="PR body")
    monkeypatch.setitem(sys.modules, "github_pr", fake)
    return fake


# ─── Patch _wait_for_sandbox to return synthetic results ──────────────────

@pytest.fixture
def stub_wait_for_sandbox(monkeypatch):
    """Returns a configurable mock so each test can dial a green/red/timeout
    outcome without setting up the full sandbox poll loop."""
    import onboarding_pipeline
    mock = MagicMock(return_value=("completed", {
        "total": 30, "passed": 30, "failed": 0, "skipped": 0,
        "customer_pytest_total": 12, "customer_pytest_passed": 12,
        "customer_pytest_failed": 0,
    }))
    monkeypatch.setattr(onboarding_pipeline, "_wait_for_sandbox", mock)
    return mock


# ─── Tests ─────────────────────────────────────────────────────────────────

def test_green_sandbox_pushes_and_opens_pr(
    stub_apply_report, stub_git_clone, stub_run_sandbox,
    stub_github_pr, stub_wait_for_sandbox,
):
    """Headline happy path: apply succeeds, sandbox green, push + PR fire."""
    import onboarding_pipeline

    onb = _FakeOnb()
    factory = _fake_session_factory(onb, run=_FakeRun(status="completed"))
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory, dashboard_url="https://dash.test",
    )
    assert result.status == "PR_OPEN"
    assert result.pr_url == "https://github.com/acme/widget/pull/42"
    assert result.applied_branch == "acp/govern-demo"
    stub_github_pr.open_pr.assert_called_once()


def test_red_sandbox_does_not_push(
    stub_apply_report, stub_git_clone, stub_run_sandbox,
    stub_github_pr, stub_wait_for_sandbox,
):
    """LOAD-BEARING: red sandbox MUST NOT push or open PR. This is the
    whole point of the verify-then-PR redesign."""
    import onboarding_pipeline
    stub_wait_for_sandbox.return_value = ("failed", {
        "total": 30, "passed": 25, "failed": 5, "skipped": 0,
        "error": "Q1 loop_guard probe failed",
    })

    onb = _FakeOnb()
    factory = _fake_session_factory(onb, run=_FakeRun(status="failed"))
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "SANDBOX_FAILED"
    assert "5 of 30" in result.last_error
    # ZERO calls to open_pr — the customer's repo stays untouched
    stub_github_pr.open_pr.assert_not_called()


def test_sandbox_timeout_marks_failed_no_push(
    stub_apply_report, stub_git_clone, stub_run_sandbox,
    stub_github_pr, stub_wait_for_sandbox,
):
    import onboarding_pipeline
    stub_wait_for_sandbox.return_value = ("timeout", {})

    onb = _FakeOnb()
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "SANDBOX_FAILED"
    assert "wall-clock cap" in result.last_error
    stub_github_pr.open_pr.assert_not_called()


def test_apply_failure_blocks_pipeline(
    stub_git_clone, stub_run_sandbox, stub_github_pr, stub_wait_for_sandbox,
    monkeypatch,
):
    """If apply_report() fails, sandbox should never run and PR never open."""
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "_run_apply_report",
                        MagicMock(return_value=(False, "scanner crashed")))

    onb = _FakeOnb()
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "APPLY_FAILED"
    assert "scanner crashed" in result.last_error
    stub_run_sandbox.assert_not_called()
    stub_github_pr.open_pr.assert_not_called()


def test_push_failure_after_green_sandbox_goes_to_pr_create_failed(
    stub_apply_report, stub_run_sandbox, stub_github_pr, stub_wait_for_sandbox,
    monkeypatch,
):
    """If sandbox is green but git push fails, status should be
    PR_CREATE_FAILED — distinct from SANDBOX_FAILED so the operator knows
    the apply was good."""
    import onboarding_pipeline

    # First subprocess.run = git clone (succeeds), then push attempts fail
    call_count = [0]
    def fake_subprocess_run(cmd, *args, **kwargs):
        call_count[0] += 1
        # First call is the clone — let it pass
        if call_count[0] == 1:
            return MagicMock(returncode=0, stderr="", stdout="")
        # Subsequent (checkout/add/commit/push) fail
        return MagicMock(returncode=1, stderr="permission denied", stdout="")
    monkeypatch.setattr(onboarding_pipeline.subprocess, "run", fake_subprocess_run)

    onb = _FakeOnb()
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "PR_CREATE_FAILED"
    assert "permission denied" in result.last_error
    # PR open never called because push failed first
    stub_github_pr.open_pr.assert_not_called()


def test_insufficient_token_scope_surfaces_clearly(
    stub_apply_report, stub_git_clone, stub_run_sandbox,
    stub_wait_for_sandbox, stub_github_pr,
):
    """When github_pr raises InsufficientTokenScopeError, the orchestrator
    must surface 'INSUFFICIENT_TOKEN_SCOPE' in last_error so the dashboard
    can show the customer-facing 'regenerate your PAT' guidance."""
    import onboarding_pipeline
    stub_github_pr.open_pr.side_effect = stub_github_pr.InsufficientTokenScopeError(
        "needs `repo` scope"
    )

    onb = _FakeOnb()
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "PR_CREATE_FAILED"
    assert "INSUFFICIENT_TOKEN_SCOPE" in result.last_error


def test_reverify_mode_skips_push_even_on_green(
    stub_apply_report, stub_git_clone, stub_run_sandbox,
    stub_github_pr, stub_wait_for_sandbox,
):
    """For the 6h loan-canary cron: green sandbox → no push, no PR.
    Just confirms verification passed."""
    import onboarding_pipeline

    onb = _FakeOnb()
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="reverify", push_on_green=False,
        db_session_factory=factory,
    )
    assert result.status == "ACTIVE"
    stub_github_pr.open_pr.assert_not_called()


def test_no_repo_url_marks_apply_failed():
    import onboarding_pipeline
    onb = _FakeOnb(repo_url="")
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "APPLY_FAILED"
    assert "no repo_url" in result.last_error


def test_no_integration_points_marks_apply_failed():
    import onboarding_pipeline
    onb = _FakeOnb(scan_report_json=json.dumps({"integration_points": []}))
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "APPLY_FAILED"
    assert "integration_points" in result.last_error


# ─── retry_pr_only ─────────────────────────────────────────────────────────


def test_retry_pr_only_happy_path(stub_github_pr):
    """retry-pr from PR_CREATE_FAILED + applied_branch set → re-attempt PR."""
    import onboarding_pipeline
    onb = _FakeOnb(
        status="PR_CREATE_FAILED",
        applied_branch="acp/govern-demo",
        last_error="prior PR call failed",
    )
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.retry_pr_only(
        "onb-001", db_session_factory=factory,
    )
    assert result.status == "PR_OPEN"
    assert result.pr_url == "https://github.com/acme/widget/pull/42"


def test_retry_pr_only_rejects_wrong_status(stub_github_pr):
    """Calling retry-pr from any state other than PR_CREATE_FAILED must
    no-op — protects against operator clicking it on a SANDBOX_FAILED row."""
    import onboarding_pipeline
    onb = _FakeOnb(status="SANDBOX_FAILED")
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.retry_pr_only(
        "onb-001", db_session_factory=factory,
    )
    assert result.status == "SANDBOX_FAILED"
    assert "PR_CREATE_FAILED" in result.last_error
    stub_github_pr.open_pr.assert_not_called()


def test_retry_pr_only_rejects_missing_branch(stub_github_pr):
    """If applied_branch is empty, retry-pr can't run — there's no
    pushed branch to open a PR against."""
    import onboarding_pipeline
    onb = _FakeOnb(status="PR_CREATE_FAILED", applied_branch="")
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.retry_pr_only(
        "onb-001", db_session_factory=factory,
    )
    assert result.status == "PR_CREATE_FAILED"
    assert "no applied_branch" in result.last_error
    stub_github_pr.open_pr.assert_not_called()


# ─── v60.1 zip-upload pipeline tests ───────────────────────────────────────

@pytest.fixture
def stub_zip_extract(monkeypatch):
    """Stub the zip extract so the test doesn't need a real zip file —
    we just need the pipeline to think extraction succeeded."""
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "extract_zip_safe", MagicMock(return_value=12345))
    return onboarding_pipeline.extract_zip_safe


@pytest.fixture
def stub_git_init_for_diff(monkeypatch):
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "git_init_for_diff", MagicMock(return_value=(True, "")))
    return onboarding_pipeline.git_init_for_diff


@pytest.fixture
def stub_synthesize_dockerfile(monkeypatch):
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "synthesize_dockerfile_if_missing",
                        MagicMock(return_value=False))
    return onboarding_pipeline.synthesize_dockerfile_if_missing


@pytest.fixture
def stub_patch_bundle(monkeypatch):
    """Stub patch_bundle.generate so we don't need real git in tests."""
    fake_module = types.ModuleType("patch_bundle")
    fake_module.generate = MagicMock(return_value=(b"FAKE_BUNDLE_BYTES", "acp-patch-demo-X.zip"))
    monkeypatch.setitem(sys.modules, "patch_bundle", fake_module)
    return fake_module.generate


def test_zip_source_green_sandbox_produces_patch_ready_no_push(
    stub_apply_report, stub_run_sandbox, stub_github_pr, stub_wait_for_sandbox,
    stub_zip_extract, stub_git_init_for_diff, stub_synthesize_dockerfile,
    stub_patch_bundle,
):
    """LOAD-BEARING for v60.1: zip-source path must NEVER push or open a PR,
    even on a green sandbox. The customer uploaded a zip *because* they don't
    want us writing to their repo. Output is a PATCH_READY status + bundle
    bytes on the request row."""
    import onboarding_pipeline
    onb = _FakeOnb(
        source_type="zip",
        repo_url="",  # zip path has no remote
        uploaded_code_zip=b"PK\x03\x04fake-zip-bytes",
        uploaded_code_filename="my-agent.zip",
        git_token_encrypted="",  # no PAT for zip path
    )
    factory = _fake_session_factory(onb, run=_FakeRun(status="completed"))
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "PATCH_READY"
    # Bundle was generated
    stub_patch_bundle.assert_called_once()
    # ZERO push, ZERO PR — the whole point of the zip path
    stub_github_pr.open_pr.assert_not_called()


def test_zip_source_red_sandbox_no_bundle_no_push(
    stub_apply_report, stub_run_sandbox, stub_github_pr, stub_wait_for_sandbox,
    stub_zip_extract, stub_git_init_for_diff, stub_synthesize_dockerfile,
    stub_patch_bundle,
):
    """If the sandbox fails on a zip-source request: SANDBOX_FAILED, no
    bundle generated. Customer gets nothing to download — can't accidentally
    apply broken code to their repo."""
    import onboarding_pipeline
    stub_wait_for_sandbox.return_value = ("failed", {
        "total": 30, "passed": 25, "failed": 5, "skipped": 0,
        "error": "Q1 loop_guard probe failed",
    })

    onb = _FakeOnb(source_type="zip", repo_url="", uploaded_code_zip=b"PK\x03\x04",
                   git_token_encrypted="")
    factory = _fake_session_factory(onb, run=_FakeRun(status="failed"))
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "SANDBOX_FAILED"
    stub_patch_bundle.assert_not_called()
    stub_github_pr.open_pr.assert_not_called()


def test_zip_source_extract_failure_marks_apply_failed(
    stub_apply_report, stub_run_sandbox, stub_github_pr, stub_wait_for_sandbox,
    stub_git_init_for_diff, stub_synthesize_dockerfile, stub_patch_bundle,
    monkeypatch,
):
    """Malicious or malformed zip should land APPLY_FAILED with a clear
    last_error — sandbox must NEVER run on a corrupt extract."""
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "extract_zip_safe",
                        MagicMock(side_effect=onboarding_pipeline.ZipExtractError(
                            "path traversal attempt: '../etc/passwd'")))

    onb = _FakeOnb(source_type="zip", repo_url="", uploaded_code_zip=b"PK\x03\x04evil",
                   git_token_encrypted="")
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "APPLY_FAILED"
    assert "path traversal" in result.last_error
    stub_run_sandbox.assert_not_called()
    stub_patch_bundle.assert_not_called()


def test_zip_source_skips_token_decrypt(
    stub_apply_report, stub_run_sandbox, stub_github_pr, stub_wait_for_sandbox,
    stub_zip_extract, stub_git_init_for_diff, stub_synthesize_dockerfile,
    stub_patch_bundle, monkeypatch,
):
    """The zip path has no PAT — _decrypt_token must never be called.
    Tests guard against a regression where the orchestrator forgets to
    branch on source_type before the decrypt step."""
    import onboarding_pipeline
    fake_decrypt = MagicMock(side_effect=AssertionError("_decrypt_token should not be called for zip source"))
    sys.modules["app"]._decrypt_token = fake_decrypt

    onb = _FakeOnb(source_type="zip", repo_url="", uploaded_code_zip=b"PK\x03\x04",
                   git_token_encrypted="")
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    # Should reach PATCH_READY without ever hitting decrypt
    assert result.status == "PATCH_READY"
    fake_decrypt.assert_not_called()


def test_zip_source_missing_upload_marks_apply_failed():
    """source_type=zip with no uploaded bytes is operator/wizard error —
    must NOT silently fall through to a clone attempt."""
    import onboarding_pipeline
    onb = _FakeOnb(source_type="zip", repo_url="", uploaded_code_zip=b"",
                   git_token_encrypted="")
    factory = _fake_session_factory(onb)
    result = onboarding_pipeline.run_pipeline(
        "onb-001", mode="onboard", push_on_green=True,
        db_session_factory=factory,
    )
    assert result.status == "APPLY_FAILED"
    assert "uploaded_code_zip" in result.last_error
