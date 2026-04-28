"""Tests for github_pr.py — the PyGithub wrapper.

The PyGithub library itself is mocked. We exercise:
  - _parse_owner_repo handles all the URL shapes onboarding accepts
  - open_pr surfaces InsufficientTokenScopeError on 403/404 (so the
    operator gets a clear "regenerate the token with `repo` scope"
    message instead of a generic GithubException)
  - open_pr surfaces PROpenError on 422 (head/base mismatch — a fixable
    workflow problem, NOT a token issue)
  - render_pr_body composes a valid PR body without HTTP calls
"""
from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock, patch

import pytest


def _install_fake_github(create_pull_side_effect=None, create_pull_return=None):
    """Stub the PyGithub `github` module so import inside open_pr() works
    without the real package installed.

    Returns the fake module + the mock create_pull so callers can inspect."""
    fake_pull = MagicMock()
    fake_pull.html_url = create_pull_return or "https://github.com/owner/repo/pull/42"
    fake_repo = MagicMock()
    if create_pull_side_effect:
        fake_repo.create_pull.side_effect = create_pull_side_effect
    else:
        fake_repo.create_pull.return_value = fake_pull
    fake_gh = MagicMock()
    fake_gh.get_repo.return_value = fake_repo

    fake_module = types.ModuleType("github")
    fake_module.Github = MagicMock(return_value=fake_gh)
    fake_exc_module = types.ModuleType("github.GithubException")

    class FakeGithubException(Exception):
        def __init__(self, status, data):
            self.status = status
            self.data = data
            super().__init__(str(data))

    fake_exc_module.GithubException = FakeGithubException
    fake_module.GithubException = fake_exc_module

    sys.modules["github"] = fake_module
    sys.modules["github.GithubException"] = fake_exc_module
    return fake_module, fake_repo.create_pull, FakeGithubException


# ── _parse_owner_repo ───────────────────────────────────────────────────


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/acme/widget", ("acme", "widget")),
    ("https://github.com/acme/widget.git", ("acme", "widget")),
    ("https://github.com/acme/widget/tree/main/sub", ("acme", "widget")),
    ("git@github.com:acme/widget.git", ("acme", "widget")),
    ("git@github.com:acme/widget", ("acme", "widget")),
    ("https://oauth2:ghp_xyz@github.com/acme/widget.git", ("acme", "widget")),
    ("acme/widget", ("acme", "widget")),
])
def test_parse_owner_repo_accepts_all_supported_shapes(url, expected):
    import github_pr
    assert github_pr._parse_owner_repo(url) == expected


def test_parse_owner_repo_rejects_garbage():
    import github_pr
    with pytest.raises(github_pr.PROpenError):
        github_pr._parse_owner_repo("not a url")


def test_parse_owner_repo_rejects_empty():
    import github_pr
    with pytest.raises(github_pr.PROpenError):
        github_pr._parse_owner_repo("")


# ── open_pr happy path ──────────────────────────────────────────────────


def test_open_pr_happy_path_returns_html_url():
    _install_fake_github(create_pull_return="https://github.com/acme/widget/pull/7")
    import importlib
    import github_pr
    importlib.reload(github_pr)  # make sure import sees the fake module

    url = github_pr.open_pr(
        repo_url="https://github.com/acme/widget",
        token="ghp_test",
        head_branch="acp/govern-demo",
        base_branch="main",
        title="[ACP] Inject govern() — DEMO",
        body="hello",
    )
    assert url == "https://github.com/acme/widget/pull/7"


# ── 403 → InsufficientTokenScopeError ───────────────────────────────────


def test_open_pr_403_raises_insufficient_token_scope():
    _, _, FakeExc = _install_fake_github()
    import importlib
    import github_pr
    importlib.reload(github_pr)

    # Re-stub create_pull to raise the 403 (after reload)
    sys.modules["github"].Github.return_value.get_repo.return_value.create_pull.side_effect = (
        FakeExc(403, {"message": "Resource not accessible by integration"})
    )

    with pytest.raises(github_pr.InsufficientTokenScopeError) as exc_info:
        github_pr.open_pr(
            repo_url="https://github.com/acme/widget",
            token="ghp_readonly",
            head_branch="acp/govern-demo",
            base_branch="main",
            title="x", body="y",
        )
    # Operator-facing message must mention `repo` scope and regeneration
    assert "repo" in str(exc_info.value)
    assert "regenerate" in str(exc_info.value).lower()


# ── 404 also routes to InsufficientTokenScope (token can't see the repo) ─


def test_open_pr_404_routes_to_insufficient_token_scope():
    _, _, FakeExc = _install_fake_github()
    import importlib
    import github_pr
    importlib.reload(github_pr)

    sys.modules["github"].Github.return_value.get_repo.side_effect = (
        FakeExc(404, {"message": "Not Found"})
    )

    with pytest.raises(github_pr.InsufficientTokenScopeError):
        github_pr.open_pr(
            repo_url="https://github.com/acme/widget",
            token="ghp_token", head_branch="x", base_branch="main",
            title="x", body="y",
        )


# ── 422 → PROpenError (NOT a scope issue) ──────────────────────────────


def test_open_pr_422_raises_pr_open_error_not_scope_error():
    _, _, FakeExc = _install_fake_github()
    import importlib
    import github_pr
    importlib.reload(github_pr)

    sys.modules["github"].Github.return_value.get_repo.return_value.create_pull.side_effect = (
        FakeExc(422, {"message": "Validation Failed: head invalid"})
    )

    with pytest.raises(github_pr.PROpenError) as exc_info:
        github_pr.open_pr(
            repo_url="https://github.com/acme/widget",
            token="ghp_token", head_branch="missing-branch", base_branch="main",
            title="x", body="y",
        )
    # 422 is fixable workflow state — must NOT be a scope error
    assert not isinstance(exc_info.value, github_pr.InsufficientTokenScopeError)
    assert "422" in str(exc_info.value)


# ── empty token rejected before any HTTP call ──────────────────────────


def test_open_pr_empty_token_rejected_immediately():
    import github_pr
    with pytest.raises(github_pr.PROpenError) as exc_info:
        github_pr.open_pr(
            repo_url="https://github.com/acme/widget",
            token="", head_branch="x", base_branch="main",
            title="x", body="y",
        )
    assert "token" in str(exc_info.value).lower()


def test_open_pr_empty_head_branch_rejected_immediately():
    import github_pr
    with pytest.raises(github_pr.PROpenError) as exc_info:
        github_pr.open_pr(
            repo_url="https://github.com/acme/widget",
            token="ghp_xyz", head_branch="", base_branch="main",
            title="x", body="y",
        )
    assert "head_branch" in str(exc_info.value)


# ── render_pr_body ─────────────────────────────────────────────────────


def test_render_pr_body_includes_required_sections():
    import github_pr

    body = github_pr.render_pr_body(
        agent_code="DEMO",
        agent_name="Demo Agent",
        bu="treasury",
        dashboard_url="https://dashboard.acpgovernance.com",
        onboarding_request_id="onb-abc123",
        aegis_summary={"HIGH": 2, "MEDIUM": 5, "LOW": 1},
        sandbox_summary={
            "total": 30, "passed": 28, "failed": 0, "skipped": 2,
            "customer_pytest_total": 12, "customer_pytest_passed": 12,
            "customer_pytest_failed": 0,
        },
        governance_config_yaml="loop_guard:\n  max_iterations: 25\n",
    )
    assert "DEMO" in body
    assert "Demo Agent" in body
    assert "treasury" in body
    assert "onb-abc123" in body
    # AEGIS table rendered
    assert "HIGH" in body and "| 2 |" in body
    # Sandbox summary rendered
    assert "28 passed" in body
    assert "12 passed" in body  # pytest split
    # governance config rendered as YAML
    assert "loop_guard" in body
    # backlink to dashboard
    assert "dashboard.acpgovernance.com" in body
    assert "/onboarding/onb-abc123" in body


def test_render_pr_body_handles_no_pytest_discovered():
    import github_pr
    body = github_pr.render_pr_body(
        agent_code="DEMO", agent_name="Demo", bu="x",
        dashboard_url="", onboarding_request_id="r1",
        aegis_summary={},
        sandbox_summary={"total": 30, "passed": 30, "failed": 0, "skipped": 0,
                         "customer_pytest_total": 0},
        governance_config_yaml="{}",
    )
    assert "not discovered" in body
    assert "No vulnerabilities" in body or "No vulnerabilities flagged" in body
