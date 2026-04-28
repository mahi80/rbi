"""Tests for patch_bundle.py — the zip-upload pipeline's output bundle.

Exercises the real git workflow: git-init a tmp dir, snapshot a baseline,
modify files, then verify the bundle correctly captures the diff +
modified files. No mocking of git or zipfile — the pipeline relies on
both behaving the way the real binaries behave, so testing through them
is more useful than testing the wrappers in isolation.

Tests skip cleanly if `git` is missing on PATH (CI matrix that doesn't
ship git), but the dashboard runtime requires git anyway.
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import zipfile

import pytest


GIT_AVAILABLE = shutil.which("git") is not None
pytestmark = pytest.mark.skipif(not GIT_AVAILABLE, reason="git not installed")


@pytest.fixture
def baseline_repo(tmp_path):
    """A git-init'd temp dir with one baseline commit. Mirrors the state
    the pipeline orchestrator hands to patch_bundle.generate() — git_init_for_diff
    + apply_report() has run, so `git diff HEAD` shows only the apply changes."""
    repo = tmp_path / "extract"
    repo.mkdir()

    # Pre-existing customer file (will be modified by "apply")
    (repo / "agent.py").write_text(
        "from langgraph.graph import StateGraph\n"
        "agent = StateGraph().compile()\n"
    )
    (repo / "requirements.txt").write_text("langgraph==0.1.0\n")

    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@t.test",
        "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@t.test",
    }
    for cmd in (
        ["git", "init", "-q"],
        ["git", "checkout", "-q", "-b", "acp-baseline"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "--allow-empty-message", "-m", "baseline"],
    ):
        r = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, env=env)
        if r.returncode != 0 and "already exists" not in r.stderr:
            pytest.fail(f"git setup failed: {r.stderr}")

    return repo


def _simulate_apply(repo):
    """Stand-in for what acp_apply does — modify an existing file, add new
    files. The bundle generator should pick up all of these via git diff."""
    (repo / "agent.py").write_text(
        "from langgraph.graph import StateGraph\n"
        "from acp import govern  # acp:added\n"
        "agent = govern(StateGraph().compile(), name='demo')\n"
    )
    (repo / "requirements.txt").write_text("langgraph==0.1.0\nacp-sdk>=0.7\n")
    (repo / ".env.acp").write_text("ACP_BU=treasury\nACP_BUDGET=5.0\n")


def test_bundle_contains_diff_modified_files_and_apply_md(baseline_repo):
    import patch_bundle
    _simulate_apply(baseline_repo)

    bundle_bytes, filename = patch_bundle.generate(
        str(baseline_repo),
        agent_code="DEMO", agent_name="Demo", bu="treasury",
        governance_config={"loop_guard": {"max_iterations": 20}},
        sandbox_summary={"total": 30, "passed": 30, "failed": 0, "skipped": 0,
                         "customer_pytest_total": 0},
    )
    assert filename.startswith("acp-patch-demo-") and filename.endswith(".zip")

    zf = zipfile.ZipFile(io.BytesIO(bundle_bytes))
    names = set(zf.namelist())

    # Required scaffolding always present
    assert "APPLY.md" in names
    assert ".acp_patch.diff" in names
    assert "acp_governance_config.yaml" in names

    # Modified files included at original paths
    assert "agent.py" in names
    assert "requirements.txt" in names
    # Newly-added files included
    assert ".env.acp" in names

    # Diff actually contains the changes
    diff = zf.read(".acp_patch.diff").decode()
    assert "from acp import govern" in diff
    assert "acp-sdk" in diff
    assert "+ACP_BU=treasury" in diff or "ACP_BU=treasury" in diff

    # APPLY.md mentions both apply paths so customer can pick
    apply_md = zf.read("APPLY.md").decode()
    assert "git apply" in apply_md
    assert "manual copy" in apply_md.lower()
    assert "DEMO" in apply_md
    # Sandbox summary surfaced for the customer
    assert "30 passed" in apply_md


def test_bundle_modified_file_content_matches_post_apply_state(baseline_repo):
    """The customer should be able to drag-drop the file from the bundle
    into their repo and end up with the post-apply content. So the file
    bytes in the bundle must equal the current on-disk content, not the
    pre-apply baseline.

    Compare bytes (not text) — Windows git can rewrite line endings on
    checkout via core.autocrlf, but patch_bundle reads files raw with
    open(..., "rb") so the bundled bytes match the on-disk bytes verbatim."""
    import patch_bundle
    _simulate_apply(baseline_repo)

    bundle_bytes, _ = patch_bundle.generate(
        str(baseline_repo),
        agent_code="DEMO", agent_name="Demo", bu="treasury",
        governance_config={}, sandbox_summary={},
    )
    zf = zipfile.ZipFile(io.BytesIO(bundle_bytes))
    bundled = zf.read("agent.py")
    on_disk = (baseline_repo / "agent.py").read_bytes()
    assert bundled == on_disk
    assert b"govern(StateGraph()" in bundled


def test_bundle_with_no_changes_still_well_formed(baseline_repo):
    """Edge case: green sandbox + no diff = bundle has only scaffolding,
    no file entries. Shouldn't crash; downstream is safe to surface as 'nothing to apply'."""
    import patch_bundle
    bundle_bytes, _ = patch_bundle.generate(
        str(baseline_repo),
        agent_code="EMPTY", agent_name="Empty", bu="x",
        governance_config={}, sandbox_summary={"total": 0, "passed": 0,
                                                "failed": 0, "skipped": 0},
    )
    zf = zipfile.ZipFile(io.BytesIO(bundle_bytes))
    names = set(zf.namelist())
    assert names == {"APPLY.md", ".acp_patch.diff", "acp_governance_config.yaml"}
    assert zf.read(".acp_patch.diff") == b""


def test_bundle_pytest_results_surfaced_in_apply_md(baseline_repo):
    """When the customer's own pytest ran, APPLY.md should report the
    counts so they know we tested their suite, not just our probes."""
    import patch_bundle
    _simulate_apply(baseline_repo)
    bundle_bytes, _ = patch_bundle.generate(
        str(baseline_repo),
        agent_code="DEMO", agent_name="Demo", bu="treasury",
        governance_config={},
        sandbox_summary={
            "total": 30, "passed": 28, "failed": 0, "skipped": 2,
            "customer_pytest_total": 47, "customer_pytest_passed": 47,
            "customer_pytest_failed": 0,
        },
    )
    zf = zipfile.ZipFile(io.BytesIO(bundle_bytes))
    apply_md = zf.read("APPLY.md").decode()
    assert "47 passed" in apply_md  # customer pytest
    assert "28 passed" in apply_md  # acp probes


def test_bundle_governance_config_yaml_round_trips(baseline_repo):
    """The bundled YAML must be valid YAML so the customer can paste
    it into their own config files if they want."""
    import yaml
    import patch_bundle
    gc = {
        "loop_guard": {"max_iterations": 20, "token_budget": 100000},
        "cost": {"budget_per_task_usd": 5.0, "budget_mode": "soft_only"},
    }
    bundle_bytes, _ = patch_bundle.generate(
        str(baseline_repo), agent_code="DEMO", agent_name="Demo", bu="x",
        governance_config=gc, sandbox_summary={},
    )
    zf = zipfile.ZipFile(io.BytesIO(bundle_bytes))
    parsed = yaml.safe_load(zf.read("acp_governance_config.yaml"))
    assert parsed == gc


def test_changed_files_helper_excludes_deletions(baseline_repo):
    """apply_report doesn't delete files, so the bundle deliberately drops
    deletions — including them would be confusing ('apply this delete'
    doesn't make sense in the manual-copy path)."""
    import patch_bundle
    # Delete a file
    (baseline_repo / "requirements.txt").unlink()
    # Add a file
    (baseline_repo / "new_file.py").write_text("print('new')\n")
    # _changed_files reads the index; the public generate() entry point
    # always calls _stage_all_changes first, so we mirror that here.
    patch_bundle._stage_all_changes(str(baseline_repo))
    paths = patch_bundle._changed_files(str(baseline_repo))
    assert "new_file.py" in paths
    assert "requirements.txt" not in paths  # deletion filtered out
