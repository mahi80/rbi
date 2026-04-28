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
    # requirements.txt also idempotent — the acp-sdk dependency line should
    # appear exactly once. The package is installed from a git subdirectory
    # so the full line is:
    #   acp-sdk @ git+https://github.com/.../rbi.git#subdirectory=acp-sdk
    # That line contains the substring "acp-sdk" twice (package name +
    # subdirectory fragment), so we count requirement LINES, not substring
    # occurrences, to detect dedup correctly.
    req = (repo / "requirements.txt").read_text()
    acp_lines = [line for line in req.splitlines() if line.strip().startswith("acp-sdk")]
    assert len(acp_lines) == 1, (
        f"re-apply must not add a duplicate acp-sdk line — found {len(acp_lines)}: {acp_lines}"
    )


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
    # Pip install line uses the git+ dependency spec so the full line is:
    #   RUN pip install --no-cache-dir 'acp-sdk @ git+https://.../#subdirectory=acp-sdk'
    # Assert on the stable prefix + the package marker so refactors of the
    # repo URL fragment don't break the test.
    assert "RUN pip install --no-cache-dir" in dockerfile
    assert "acp-sdk @ git+" in dockerfile
    assert "subdirectory=acp-sdk" in dockerfile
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


def test_govern_activates_36_control_classes_with_enable_all(monkeypatch):
    """v59.6 regression: ACP_ENABLE_ALL_CONTROLS=true must activate at
    least 36 _Control classes — the original 32 plus the four new
    wrappers Q20 (_AgentAuthControl), Q25 (_PIIScannerControl), Q27
    (_IncidentManagerControl), Q36 (_MCPServerTrustControl). Q26
    (_DataResidencyControl) is region-gated via ACP_AGENT_REGION and is
    intentionally NOT in this count when no region is set.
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
    assert len(control_classes) >= 36, (
        f"expected >=36 active control classes, got {len(control_classes)}: "
        f"{sorted(control_classes)}"
    )


# ═══════════════════════════════════════════════════════════
# Session 9 regression tests (Scope D multi-framework verification)
# ═══════════════════════════════════════════════════════════
#
# These tests run the real UniversalScanner against inline fixtures
# for each of the 4 frameworks that Session 9 enabled end-to-end
# (Azure AI Agent Service, AWS Bedrock/Strands, Databricks Mosaic,
# Copilot Studio Python Bot Framework). Each test asserts that
# acp_apply produces syntactically-valid Python with the expected
# govern() wraps and that no dead code is left behind in function
# bodies (the regression the Session 9 dead-code guard fixed).
#
# The 5th framework, LangGraph, already has dedicated tests earlier
# in this file from Session 8. It is covered implicitly by every
# Session 9 change running through the same pipeline.


_AZURE_AGENT_FIXTURE = '''\
"""Inline Azure AI Agent Service fixture for test_apply_azure_agent."""
from __future__ import annotations

from azure.ai.projects import AIProjectClient
from azure.ai.agents.models import CodeInterpreterTool, FunctionTool
from azure.identity import DefaultAzureCredential


def fetch_stock_price(symbol: str) -> dict:
    return {"symbol": symbol, "price": 100.0}


project_client = AIProjectClient(
    endpoint="https://example.services.ai.azure.com",
    credential=DefaultAzureCredential(),
)

agent = project_client.agents.create_agent(
    model="gpt-4o-mini",
    name="portfolio-agent",
    instructions="You help analyze portfolios.",
    tools=[CodeInterpreterTool(), FunctionTool(functions=[fetch_stock_price])],
)

thread = project_client.agents.create_thread()

run = project_client.agents.create_and_process_run(
    thread_id=thread.id,
    agent_id=agent.id,
)
'''


_BEDROCK_FIXTURE = '''\
"""Inline Bedrock / Strands fixture for test_apply_bedrock."""
from __future__ import annotations

import boto3
from strands import Agent
from strands.tools import tool


@tool
def fetch_price(symbol: str) -> dict:
    return {"symbol": symbol, "price": 100.0}


agent = Agent(
    model="anthropic.claude-3-haiku-20240307-v1:0",
    tools=[fetch_price],
    system_prompt="You analyze portfolios.",
)


def execute(query: str) -> str:
    return agent.run(query)
'''


_DATABRICKS_FIXTURE = '''\
"""Inline Databricks Mosaic / MLflow fixture for test_apply_databricks."""
from __future__ import annotations

import mlflow
import mlflow.pyfunc
from databricks.agents import ChatAgent


class PortfolioAgent(ChatAgent):
    def predict(self, context, messages):
        return {"response": "ok"}


agent = PortfolioAgent()

with mlflow.start_run():
    mlflow.pyfunc.log_model(artifact_path="portfolio_agent", python_model=agent)


def reload_model():
    return mlflow.pyfunc.load_model("models:/portfolio_agent/1")
'''


_COPILOT_FIXTURE = '''\
"""Inline Copilot Studio Python Bot fixture for test_apply_copilot."""
from __future__ import annotations

from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import Activity, ActivityTypes


class PortfolioBot(ActivityHandler):
    async def on_message_activity(self, turn_context: TurnContext) -> None:
        await turn_context.send_activity(
            Activity(type=ActivityTypes.message, text="Analyzing...")
        )


bot = PortfolioBot()


def create_bot() -> PortfolioBot:
    return PortfolioBot()
'''


def _write_fixture(repo: Path, filename: str, source: str) -> None:
    """Drop a single-file fixture + minimal Dockerfile + requirements.txt."""
    repo.mkdir(parents=True, exist_ok=True)
    (repo / filename).write_text(source, encoding="utf-8")
    (repo / "requirements.txt").write_text("# framework deps omitted at test time\n", encoding="utf-8")
    (repo / "Dockerfile").write_text(
        "FROM python:3.11-slim\n"
        "WORKDIR /app\n"
        "COPY requirements.txt /app/\n"
        "RUN pip install --no-cache-dir -r requirements.txt\n"
        "COPY . /app\n"
        f'CMD ["python", "{filename}"]\n',
        encoding="utf-8",
    )


def _scan_and_apply(repo: Path, tmp_path: Path, bu: str = "test-bu") -> Path:
    """Run UniversalScanner + apply_report on ``repo`` and return the
    modified source file path. Uses the in-process scanner (no
    subprocess) so tests stay hermetic and fast.
    """
    from scanners.acp_scanner import UniversalScanner
    from dataclasses import asdict

    scanner = UniversalScanner(str(repo))
    report = scanner.scan()
    report_dict = asdict(report)
    # project_root in the report must point at the repo the apply will
    # modify in place — the scanner sets it to scanner.root.
    report_dict["project_root"] = str(repo)
    report_path = tmp_path / "scan.json"
    report_path.write_text(json.dumps(report_dict, default=str), encoding="utf-8")

    apply_report(
        str(report_path),
        bu=bu,
        budget=5.0,
        tier="TIER_2",
        dry_run=False,
    )

    return report_dict


def test_apply_azure_agent_service(tmp_path):
    """Azure AI Agent Service: create_agent + create_and_process_run both wrap."""
    import ast as _ast

    repo = tmp_path / "azure_repo"
    _write_fixture(repo, "azure_agent.py", _AZURE_AGENT_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "azure" in report["frameworks_detected"], (
        f"scanner did not detect azure: {report['frameworks_detected']}"
    )
    # Both create_agent and create_and_process_run are compilation IPs
    azure_ips = [
        ip for ip in report["integration_points"] if ip["framework"] == "azure"
    ]
    assert len(azure_ips) >= 2, f"expected >=2 azure IPs, got {azure_ips}"

    content = (repo / "azure_agent.py").read_text()
    assert "from acp import govern" in content
    assert "agent = govern(agent," in content
    assert "run = govern(run," in content
    _ast.parse(content)


def test_apply_bedrock_strands(tmp_path):
    """Bedrock: Agent() wraps at module scope, agent.run() left alone inside function."""
    import ast as _ast

    repo = tmp_path / "bedrock_repo"
    _write_fixture(repo, "bedrock_agent.py", _BEDROCK_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "bedrock" in report["frameworks_detected"]

    content = (repo / "bedrock_agent.py").read_text()
    assert "from acp import govern" in content
    # Module-level Agent() wrapped
    assert "agent = govern(agent," in content
    # No dead code: the `return agent.run(query)` inside execute() should
    # NOT be followed by a govern insertion, which would be unreachable.
    # Count govern() calls — should be exactly 1 (the module-level Agent).
    assert content.count("= govern(") == 1, (
        "bedrock should have exactly 1 govern() wrap at module level; "
        "if >1, the dead-code guard regressed"
    )
    # Syntactically valid
    _ast.parse(content)


def test_apply_databricks_mlflow(tmp_path):
    """Databricks: ChatAgent subclass detected; scanner treats mlflow
    log/load as compilation. Assert at least one govern() landed and the
    resulting file is syntactically valid — we do NOT assert a specific
    wrap pattern because databricks wrapping semantics are the subject
    of Session 10 work (the ideal wrap is at `agent = PortfolioAgent()`
    but the scanner currently only flags mlflow.*.log_model as the
    integration point).
    """
    import ast as _ast

    repo = tmp_path / "databricks_repo"
    _write_fixture(repo, "databricks_agent.py", _DATABRICKS_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "databricks" in report["frameworks_detected"]

    content = (repo / "databricks_agent.py").read_text()
    assert "from acp import govern" in content
    assert "= govern(" in content
    _ast.parse(content)


def test_apply_copilot_bot_framework(tmp_path):
    """Copilot Studio Python Bot: ActivityHandler subclass detected via
    visit_ClassDef; the module-level `bot = PortfolioBot()` is flagged
    as the real integration point, and the function-body copy inside
    `create_bot()` is NOT wrapped (dead-code guard in apply)."""
    import ast as _ast

    repo = tmp_path / "copilot_repo"
    _write_fixture(repo, "copilot_bot.py", _COPILOT_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "copilot" in report["frameworks_detected"]

    content = (repo / "copilot_bot.py").read_text()
    assert "from acp import govern" in content
    # Module-level bot wrap should be present
    assert "bot = govern(bot," in content
    # The dead-code guard should have prevented a second govern inside
    # create_bot() after the `return PortfolioBot()` statement.
    # At most one `= govern(` should appear in the output.
    assert content.count("= govern(") <= 1, (
        "copilot should wrap only the module-level bot; any extra "
        "govern() inside create_bot() is dead code after a return"
    )
    _ast.parse(content)


# ═══════════════════════════════════════════════════════════
# Session 10 regression tests (Scope D completion — 3 new frameworks + Terraform)
# ═══════════════════════════════════════════════════════════


_MCP_FIXTURE = '''\
"""Inline MCP server fixture."""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP


mcp = FastMCP("portfolio-server")


@mcp.tool()
def fetch_price(symbol: str) -> dict:
    return {"symbol": symbol, "price": 100.0}


if __name__ == "__main__":
    mcp.run()
'''


_CREWAI_FIXTURE = '''\
"""Inline CrewAI fixture."""
from __future__ import annotations

from crewai import Agent, Crew, Task


researcher = Agent(
    role="Researcher",
    goal="Find trends",
    backstory="Senior analyst",
)

research_task = Task(
    description="Analyze trends.",
    expected_output="Summary",
    agent=researcher,
)

portfolio_crew = Crew(
    agents=[researcher],
    tasks=[research_task],
)


def run(q):
    return portfolio_crew.kickoff(inputs={"q": q})
'''


_OPENAI_AGENTS_FIXTURE = '''\
"""Inline OpenAI Agents SDK fixture."""
from __future__ import annotations

from agents import Agent, Runner


portfolio_agent = Agent(
    name="PortfolioAgent",
    instructions="You analyze portfolios.",
)


async def run(q):
    return await Runner.run(portfolio_agent, input=q)
'''


def test_apply_mcp_server(tmp_path):
    """MCP: FastMCP(name) class instantiation wraps at module scope."""
    import ast as _ast

    repo = tmp_path / "mcp_repo"
    _write_fixture(repo, "mcp_server.py", _MCP_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "mcp" in report["frameworks_detected"], (
        f"scanner did not detect mcp: {report['frameworks_detected']}"
    )

    content = (repo / "mcp_server.py").read_text()
    assert "from acp import govern" in content
    assert "mcp = govern(mcp," in content
    # Exactly one wrap — no spurious matches from other frameworks
    assert content.count("= govern(") == 1
    _ast.parse(content)


def test_apply_crewai_crew(tmp_path):
    """CrewAI: Crew(...) class instantiation wraps at module scope;
    kickoff() inside run() is NOT wrapped (dead-code guard)."""
    import ast as _ast

    repo = tmp_path / "crewai_repo"
    _write_fixture(repo, "crewai_crew.py", _CREWAI_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "crewai" in report["frameworks_detected"]
    # Import gate + class-name removal should mean NO bedrock false positive
    assert "bedrock" not in report["frameworks_detected"]
    assert "openai_agents" not in report["frameworks_detected"]

    content = (repo / "crewai_crew.py").read_text()
    assert "from acp import govern" in content
    assert "portfolio_crew = govern(portfolio_crew," in content
    # Agent() and Task() are not in crewai FRAMEWORK_CALLS; only Crew()
    # is the integration point. Exactly 1 wrap.
    assert content.count("= govern(") == 1
    _ast.parse(content)


def test_apply_openai_agents_sdk(tmp_path):
    """OpenAI Agents SDK: Agent(name=…) class instantiation wraps."""
    import ast as _ast

    repo = tmp_path / "openai_agents_repo"
    _write_fixture(repo, "openai_agent.py", _OPENAI_AGENTS_FIXTURE)

    report = _scan_and_apply(repo, tmp_path)
    assert "openai_agents" in report["frameworks_detected"]
    # Import gate should have killed bedrock / crewai false positives
    assert "bedrock" not in report["frameworks_detected"]
    assert "crewai" not in report["frameworks_detected"]

    content = (repo / "openai_agent.py").read_text()
    assert "from acp import govern" in content
    assert "portfolio_agent = govern(portfolio_agent," in content
    assert content.count("= govern(") == 1
    _ast.parse(content)


# ─── Terraform tests ────────────────────────────────────────


_TERRAFORM_LAMBDA_FIXTURE = '''\
resource "aws_lambda_function" "portfolio_agent" {
  function_name = "portfolio-agent"
  handler       = "agent.handler"
  runtime       = "python3.11"
  role          = "arn:aws:iam::123:role/lambda"

  environment {
    variables = {
      LOG_LEVEL = "INFO"
    }
  }
}
'''


_TERRAFORM_NO_ENV_FIXTURE = '''\
resource "aws_lambda_function" "minimal" {
  function_name = "minimal"
  handler       = "agent.handler"
  runtime       = "python3.11"
  role          = "arn:aws:iam::123:role/lambda"
}
'''


_TERRAFORM_MIXED_FIXTURE = '''\
resource "aws_lambda_function" "my_agent" {
  function_name = "my-agent"
  handler       = "agent.handler"
  runtime       = "python3.11"
  role          = "arn:aws:iam::123:role/lambda"

  environment {
    variables = {
      FOO = "bar"
    }
  }
}

resource "google_cloud_run_v2_service" "my_service" {
  name     = "my-service"
  location = "us-central1"

  template {
    containers {
      image = "gcr.io/project/agent:latest"
      env {
        name  = "FOO"
        value = "bar"
      }
    }
  }
}

resource "aws_ecs_task_definition" "my_ecs" {
  family                = "my-agent"
  container_definitions = jsonencode([{ name = "agent" }])
}
'''


def test_patch_terraform_lambda_with_existing_environment(tmp_path):
    """aws_lambda_function with existing environment.variables block —
    ACP env vars are appended inside the same block, no duplication."""
    from scanners.acp_apply import patch_terraform

    (tmp_path / "main.tf").write_text(_TERRAFORM_LAMBDA_FIXTURE, encoding="utf-8")
    result = patch_terraform(
        str(tmp_path),
        bu="acme",
        tier="TIER_2",
        dashboard_url="https://dashboard.example",
        dry_run=False,
    )
    assert "Patched 1 aws_lambda_function" in result
    content = (tmp_path / "main.tf").read_text()
    assert "LOG_LEVEL" in content  # existing var preserved
    assert 'ACP_ENABLE_ALL_CONTROLS = "true"' in content
    assert 'ACP_BU = "acme"' in content
    assert 'ACP_TIER = "TIER_2"' in content
    assert 'ACP_DASHBOARD_URL = "https://dashboard.example"' in content


def test_patch_terraform_lambda_without_environment_block(tmp_path):
    """aws_lambda_function with NO environment block — patch_terraform
    creates one before the closing brace."""
    from scanners.acp_apply import patch_terraform

    (tmp_path / "main.tf").write_text(_TERRAFORM_NO_ENV_FIXTURE, encoding="utf-8")
    result = patch_terraform(str(tmp_path), bu="acme", tier="TIER_2", dry_run=False)
    assert "Patched 1 aws_lambda_function" in result
    content = (tmp_path / "main.tf").read_text()
    assert "environment {" in content
    assert 'ACP_ENABLE_ALL_CONTROLS = "true"' in content
    assert 'ACP_BU = "acme"' in content


def test_patch_terraform_idempotent(tmp_path):
    """Running patch_terraform twice should not duplicate ACP vars."""
    from scanners.acp_apply import patch_terraform

    (tmp_path / "main.tf").write_text(_TERRAFORM_LAMBDA_FIXTURE, encoding="utf-8")
    patch_terraform(str(tmp_path), bu="acme", tier="TIER_2", dry_run=False)
    first_content = (tmp_path / "main.tf").read_text()
    first_count = first_content.count("ACP_ENABLE_ALL_CONTROLS")

    patch_terraform(str(tmp_path), bu="acme", tier="TIER_2", dry_run=False)
    second_content = (tmp_path / "main.tf").read_text()
    second_count = second_content.count("ACP_ENABLE_ALL_CONTROLS")

    assert first_count == 1
    assert second_count == 1, "second patch must be a no-op"


def test_patch_terraform_mixed_resources_only_patches_lambda(tmp_path):
    """Mixed Terraform file: Lambda gets patched, Cloud Run and ECS
    are detected but not patched (scope D note)."""
    from scanners.acp_apply import patch_terraform

    (tmp_path / "main.tf").write_text(_TERRAFORM_MIXED_FIXTURE, encoding="utf-8")
    result = patch_terraform(str(tmp_path), bu="acme", tier="TIER_2", dry_run=False)
    assert "Patched 1 aws_lambda_function" in result
    assert "non-Lambda resource" in result
    assert "google_cloud_run_v2_service" in result or "aws_ecs_task_definition" in result

    content = (tmp_path / "main.tf").read_text()
    # Lambda was patched
    assert 'ACP_BU = "acme"' in content
    # Cloud Run was NOT patched (no ACP env inside its env block)
    cloud_run_section = content[content.find("google_cloud_run_v2_service"):content.find("aws_ecs_task_definition")]
    assert "ACP_BU" not in cloud_run_section, (
        "Cloud Run should not have been modified in this Scope D release"
    )
    # ECS was NOT patched
    ecs_section = content[content.find("aws_ecs_task_definition"):]
    assert "ACP_BU" not in ecs_section


def test_scan_terraform_finds_all_resource_types(tmp_path):
    """scan_terraform_tree returns findings for lambda, cloud_run, ecs."""
    from scanners.scan_terraform import scan_terraform_tree

    (tmp_path / "main.tf").write_text(_TERRAFORM_MIXED_FIXTURE, encoding="utf-8")
    findings = scan_terraform_tree(str(tmp_path))
    types = sorted({f.resource_type for f in findings})
    assert types == [
        "aws_ecs_task_definition",
        "aws_lambda_function",
        "google_cloud_run_v2_service",
    ]

    # Lambda is safe_to_patch, ECS is not
    lambda_finding = next(f for f in findings if f.resource_type == "aws_lambda_function")
    assert lambda_finding.safe_to_patch is True
    ecs_finding = next(f for f in findings if f.resource_type == "aws_ecs_task_definition")
    assert ecs_finding.safe_to_patch is False
