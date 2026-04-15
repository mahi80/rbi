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


# ═══════════════════════════════════════════════════════════
# Session 8 regression tests (Scope D hardening)
# ═══════════════════════════════════════════════════════════


_SUPERVISOR_PY = '''\
"""Multi-agent fixture -- LangGraph Supervisor pattern."""
from __future__ import annotations
from langgraph.graph import StateGraph
from langgraph.prebuilt import create_react_agent
from langgraph_supervisor import create_supervisor


def lookup(x): return {"x": x}
def risk_model(p): return {"risk": 0.1}


finance = create_react_agent(model="gpt-4o", tools=[lookup], name="finance")
risk = create_react_agent(model="gpt-4o", tools=[risk_model], name="risk")

supervisor_graph = create_supervisor([finance, risk], model="gpt-4o")
app = supervisor_graph.compile()


def run(q):
    return app.invoke({"query": q})
'''


def _build_multi_ip_report(project_root: Path) -> dict:
    """Report with 4 integration points in the same file — the LangGraph
    Supervisor pattern that the old file_already_governed check silently
    dropped. Target lines correspond to the lines in _SUPERVISOR_PY above.
    """
    return {
        "project_root": str(project_root),
        "primary_framework": "langgraph",
        "integration_points": [
            {
                "file": "supervisor.py",
                "line": 12,
                "current_code": "finance = create_react_agent(",
                "framework": "langgraph",
                "method": "create_react_agent",
                "code_to_add": (
                    "from acp import govern\n"
                    'finance = govern(finance, "client", bu="{{ACP_BU}}", budget={{ACP_BUDGET}})'
                ),
                "insert_after": True,
            },
            {
                "file": "supervisor.py",
                "line": 13,
                "current_code": "risk = create_react_agent(",
                "framework": "langgraph",
                "method": "create_react_agent",
                "code_to_add": (
                    "from acp import govern\n"
                    'risk = govern(risk, "client", bu="{{ACP_BU}}", budget={{ACP_BUDGET}})'
                ),
                "insert_after": True,
            },
            {
                "file": "supervisor.py",
                "line": 15,
                "current_code": "supervisor_graph = create_supervisor(",
                "framework": "langgraph",
                "method": "create_supervisor",
                "code_to_add": (
                    "from acp import govern\n"
                    'supervisor_graph = govern(supervisor_graph, "client", bu="{{ACP_BU}}", budget={{ACP_BUDGET}})'
                ),
                "insert_after": True,
            },
            {
                "file": "supervisor.py",
                "line": 16,
                "current_code": "app = supervisor_graph.compile()",
                "framework": "langgraph",
                "method": "compile",
                "code_to_add": (
                    "from acp import govern\n"
                    'app = govern(app, "client", bu="{{ACP_BU}}", budget={{ACP_BUDGET}})'
                ),
                "insert_after": True,
            },
        ],
        "recommended_config": {"agent_name": "supervisor-client", "max_iterations": 15},
        "sdk_requirements": {"wrapping_strategy": "pregel_node_invoke"},
        "agents": [],
    }


def test_apply_wraps_all_integration_points_in_one_file(tmp_path):
    """Session 8 regression: multi-agent LangGraph Supervisor file.

    Previously acp_apply inserted one govern() call and the file-level
    file_already_governed check then short-circuited every subsequent
    integration point in the same file, leaving the other N-1 agents
    unwrapped. The new per-file atomic apply processes them bottom-up
    so every integration point lands.
    """
    import ast as _ast

    repo = tmp_path / "multi_repo"
    repo.mkdir()
    (repo / "supervisor.py").write_text(_SUPERVISOR_PY, encoding="utf-8")
    (repo / "requirements.txt").write_text("langgraph==0.2.0\n", encoding="utf-8")

    report = _build_multi_ip_report(repo)
    report_path = tmp_path / "multi_report.json"
    report_path.write_text(json.dumps(report))

    apply_report(
        str(report_path),
        bu="acme",
        budget=5.0,
        tier="TIER_2",
        dry_run=False,
    )

    content = (repo / "supervisor.py").read_text()

    # Import added exactly once, at the top
    assert content.count("from acp import govern") == 1

    # All four agents wrapped, on their own lines, with the correct LHS
    assert "finance = govern(finance, " in content
    assert "risk = govern(risk, " in content
    assert "supervisor_graph = govern(supervisor_graph, " in content
    assert "app = govern(app, " in content

    # Total govern() calls = 4 (one per agent). No accidental extras.
    assert content.count("= govern(") == 4

    # CLI args replaced correctly
    assert 'bu="acme"' in content
    assert "budget=5.0" in content
    assert "{{ACP_BU}}" not in content
    assert "{{ACP_BUDGET}}" not in content

    # Resulting file is still syntactically valid Python (the scanner's
    # false-positive and drift bugs used to produce invalid code).
    _ast.parse(content)


def test_apply_injects_pip_install_when_dockerfile_has_no_install_layer(tmp_path):
    """Session 8 regression: Dockerfile without a pip/poetry/uv install layer.

    Previously patch_dockerfile only injected ENV vars, leaving acp-sdk
    in requirements.txt but never installed into the image. The fix
    detects the missing install layer and injects an explicit
    RUN pip install acp-sdk step.
    """
    repo, report_path = _setup_temp_repo(tmp_path)

    # Replace the fixture Dockerfile with a distroless-style one that
    # has NO install layer at all — just COPY + CMD.
    (repo / "Dockerfile").write_text(
        "FROM gcr.io/distroless/python3\n"
        "COPY . /app\n"
        "WORKDIR /app\n"
        'CMD ["agent.py"]\n'
    )

    apply_report(
        str(report_path),
        bu="acme",
        budget=5.0,
        tier="TIER_2",
        dry_run=False,
    )

    dockerfile = (repo / "Dockerfile").read_text()
    assert "RUN pip install --no-cache-dir acp-sdk" in dockerfile
    assert "ACP_ENABLE_ALL_CONTROLS=true" in dockerfile
    assert "ACP_BU=acme" in dockerfile
    # ENV block inserted before the CMD marker, not after
    env_idx = dockerfile.find("ENV ACP_ENABLE_ALL_CONTROLS")
    cmd_idx = dockerfile.find('CMD ["agent.py"]')
    assert env_idx != -1 and cmd_idx != -1
    assert env_idx < cmd_idx


def test_apply_leaves_existing_install_layer_alone(tmp_path):
    """Inverse: when the Dockerfile already has pip install, do NOT inject a second one."""
    repo, report_path = _setup_temp_repo(tmp_path)

    apply_report(
        str(report_path),
        bu="acme",
        budget=5.0,
        tier="TIER_2",
        dry_run=False,
    )

    dockerfile = (repo / "Dockerfile").read_text()
    assert dockerfile.count("RUN pip install") == 1, (
        "should reuse the fixture's existing pip install layer"
    )
    assert "ACP_ENABLE_ALL_CONTROLS=true" in dockerfile


def test_govern_activates_32_control_classes_with_enable_all(monkeypatch):
    """Session 8 regression: ACP_ENABLE_ALL_CONTROLS=true must activate
    all 32 _Control classes, including the previously-dormant
    _ToolPermissionControl (Q30). Was 31 before the govern.py fix.
    """
    import io
    import contextlib
    import gc

    monkeypatch.setenv("ACP_ENABLE_ALL_CONTROLS", "true")
    monkeypatch.setenv("ACP_BU", "sandbox")

    from acp import govern

    class _Dummy:
        def invoke(self, state):
            return state

    # Silence govern() stdout so pytest output stays clean
    with contextlib.redirect_stdout(io.StringIO()):
        wrapped = govern(_Dummy(), "smoke-32", bu="sandbox", budget=3.0)

    guard = getattr(wrapped, "_acp_guard", None)
    if guard is None:
        for obj in gc.get_objects():
            if type(obj).__name__ == "ACPGuard":
                guard = obj
                break
    assert guard is not None, "could not locate ACPGuard on wrapped agent"

    status = guard.get_controls_status()
    control_classes = [
        k for k in status.keys() if k.startswith("_") and k.endswith("Control")
    ]
    assert "_ToolPermissionControl" in control_classes, (
        "Q30 _ToolPermissionControl must be active under ACP_ENABLE_ALL_CONTROLS=true"
    )
    assert len(control_classes) >= 32, (
        f"expected >=32 active control classes, got {len(control_classes)}: "
        f"{sorted(control_classes)}"
    )
