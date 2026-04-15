"""E2E tests for scanners/acp_apply.py.

Covers the full flow: scanner report JSON -> govern() insertion +
.env.acp + requirements.txt patch + Dockerfile patch + k8s/ manifests.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from scanners.acp_apply import apply_report


FIXTURES_DIR = Path(__file__).parent / "fixtures" / "mock_repo"


def _build_report(project_root: Path) -> dict:
    """Build a scanner report dict pointing at project_root.

    Target line 9 in agent.py = `agent = build_agent()`.
    """
    return {
        "project_root": str(project_root),
        "primary_framework": "langgraph",
        "integration_points": [
            {
                "file": "agent.py",
                "line": 9,
                "framework": "langgraph",
                "current_code": "agent = build_agent()",
                "code_to_add": (
                    "from acp import govern\n"
                    'agent = govern(agent, bu="your-bu", budget=3.0)'
                ),
                "insert_after": True,
            }
        ],
        "recommended_config": {
            "agent_name": "mock-agent",
            "max_iterations": 15,
        },
        "sdk_requirements": {
            "wrapping_strategy": "compiled-graph",
            "node_count": 1,
            "tool_count": 0,
        },
        "agents": [
            {
                "name": "mock-agent",
                "framework": "langgraph",
                "agent_type": "langgraph",
                "node_count": 1,
                "tool_count": 0,
            }
        ],
    }


def _setup_temp_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Copy mock_repo fixture into tmp_path/repo and write report.json.

    Returns (repo_dir, report_json_path).
    """
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURES_DIR, repo)
    report = _build_report(repo)
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report))
    return repo, report_path


def test_apply_dry_run_makes_no_changes(tmp_path):
    """Dry run should plan changes but not write anything to disk."""
    repo, report_path = _setup_temp_repo(tmp_path)

    agent_before = (repo / "agent.py").read_text()
    dockerfile_before = (repo / "Dockerfile").read_text()
    req_before = (repo / "requirements.txt").read_text()

    apply_report(
        str(report_path),
        bu="test-bu",
        budget=5.0,
        tier="TIER_1",
        dry_run=True,
    )

    assert (repo / "agent.py").read_text() == agent_before
    assert (repo / "Dockerfile").read_text() == dockerfile_before
    assert (repo / "requirements.txt").read_text() == req_before
    assert not (repo / ".env.acp").exists()
    assert not (repo / "k8s").exists()


def test_apply_full_produces_all_artifacts(tmp_path):
    """Full apply: govern() insertion + env + deps + Dockerfile + k8s manifests."""
    repo, report_path = _setup_temp_repo(tmp_path)

    apply_report(
        str(report_path),
        bu="test-bu",
        budget=5.0,
        tier="TIER_1",
        dry_run=False,
    )

    # agent.py: govern() call inserted + import added
    agent_content = (repo / "agent.py").read_text()
    assert "from acp import govern" in agent_content
    assert "govern(agent" in agent_content
    assert 'bu="test-bu"' in agent_content  # placeholder replaced with CLI arg
    assert "budget=5.0" in agent_content

    # .env.acp generated with full config
    env_path = repo / ".env.acp"
    assert env_path.exists()
    env = env_path.read_text()
    assert "ACP_BU=test-bu" in env
    assert "ACP_BUDGET=5.0" in env
    assert "ACP_TIER=TIER_1" in env
    assert "ACP_AGENT_NAME=mock-agent" in env
    assert "ACP_MAX_ITERATIONS=15" in env

    # requirements.txt: acp-sdk appended, existing deps preserved
    req = (repo / "requirements.txt").read_text()
    assert "acp-sdk" in req
    assert "langgraph" in req

    # Dockerfile: ACP env vars injected before CMD
    dockerfile = (repo / "Dockerfile").read_text()
    assert "ACP_ENABLE_ALL_CONTROLS=true" in dockerfile
    assert "ACP_BU=test-bu" in dockerfile
    assert "ACP_TIER=TIER_1" in dockerfile
    # The CMD should still be present after the patch
    assert 'CMD ["python", "agent.py"]' in dockerfile

    # k8s/ generated with 4 manifests, namespace derived from bu
    k8s = repo / "k8s"
    assert k8s.is_dir()
    assert (k8s / "namespace.yaml").exists()
    assert (k8s / "configmap.yaml").exists()
    assert (k8s / "deployment.yaml").exists()
    assert (k8s / "service.yaml").exists()

    ns_content = (k8s / "namespace.yaml").read_text()
    assert "name: test-bu" in ns_content

    configmap_content = (k8s / "configmap.yaml").read_text()
    assert 'ACP_BU: "test-bu"' in configmap_content
    assert 'ACP_TIER: "TIER_1"' in configmap_content


def test_apply_idempotent_on_rerun(tmp_path):
    """Re-running apply on an already-governed file should skip without adding a second govern()."""
    repo, report_path = _setup_temp_repo(tmp_path)

    # First apply
    apply_report(
        str(report_path),
        bu="test-bu",
        budget=5.0,
        tier="TIER_1",
        dry_run=False,
    )

    agent_after_first = (repo / "agent.py").read_text()
    first_count = agent_after_first.count("govern(agent")
    assert first_count == 1

    # Second apply — should detect existing govern() and skip the file
    apply_report(
        str(report_path),
        bu="test-bu",
        budget=5.0,
        tier="TIER_1",
        dry_run=False,
    )

    agent_after_second = (repo / "agent.py").read_text()
    assert agent_after_second.count("govern(agent") == 1, (
        "re-apply must not add a second govern() call"
    )
    # requirements.txt also idempotent — acp-sdk should appear exactly once
    req = (repo / "requirements.txt").read_text()
    assert req.count("acp-sdk") == 1
