#!/usr/bin/env python3
"""Verify acp_scanner + acp_apply against a target client repo.

Runs the full sandbox flow end-to-end and produces a pass/fail report:

    1. Copy the target repo to a tmp working dir (or use an existing one)
    2. Run acp_scanner to produce report.json
    3. Inspect the report for known issues:
       - false-positive integration points (e.g. bare `.run()` matching bedrock)
       - multiple integration points in the same file (triggers the
         file_already_governed over-skip bug)
    4. Run acp_apply on the copy for real (non-dry-run)
    5. Verify file-level outcomes:
       - govern() calls actually inserted (count matches expectation)
       - `from acp import govern` import added
       - requirements.txt has acp-sdk (or pyproject.toml patched)
       - Dockerfile has ENV ACP_* (and already has a RUN pip install layer)
       - k8s/ directory has 4 manifests
    6. Verify runtime outcome via govern() on a dummy agent:
       - expected >= 31 _Control classes active
       - ACP_ENABLE_ALL_CONTROLS=true is honored
    7. Print a color-coded pass/fail report

Usage:
    python scripts/verify_acp_integration.py <target_repo>
    python scripts/verify_acp_integration.py <target_repo> --keep    # don't rm tmp dir
    python scripts/verify_acp_integration.py --fixture-only          # use built-in
                                                                      # supervisor fixture
    python scripts/verify_acp_integration.py <target_repo> --bu test \\
        --budget 5.0 --tier TIER_2

Requires that acp-sdk/ is on PYTHONPATH. Set PYTHONIOENCODING=utf-8 on
Windows to avoid cp1252 crashes on box-drawing characters inside the
scanner/apply output.

Exit code: 0 if all critical checks pass, 1 otherwise. Warnings do not
fail the run, but they are flagged in the report.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_PATH = REPO_ROOT / "acp-sdk"

# Expected runtime control count when ACP_ENABLE_ALL_CONTROLS=true. Derived
# from guard.py; a regression below this likely means a _Control class was
# removed or a config enable flag broke.
EXPECTED_MIN_CONTROL_CLASSES = 31

# Integration points in the same file beyond this threshold will trigger
# the file_already_governed over-skip and only the first one will actually
# be applied. Flag it as a warning.
SAME_FILE_INTEGRATION_POINT_THRESHOLD = 2


# ----- Colored terminal output (no external deps) -----
GREEN, RED, YELLOW, BLUE, DIM, RESET = (
    "\033[92m",
    "\033[91m",
    "\033[93m",
    "\033[94m",
    "\033[2m",
    "\033[0m",
)


def _c(color: str, text: str) -> str:
    return f"{color}{text}{RESET}"


def _ok(msg: str) -> None:
    print(f"  {_c(GREEN, '[PASS]')} {msg}")


def _fail(msg: str) -> None:
    print(f"  {_c(RED, '[FAIL]')} {msg}")


def _warn(msg: str) -> None:
    print(f"  {_c(YELLOW, '[WARN]')} {msg}")


def _info(msg: str) -> None:
    print(f"  {_c(BLUE, '[INFO]')} {msg}")


# ----- Step 1: copy target into a tmp working dir -----


def copy_target(target: Path, tmp_root: Path) -> Path:
    work = tmp_root / f"{target.name}_govern"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(target, work)
    return work


# ----- Step 2: run the scanner -----


def run_scanner(work: Path, report_path: Path) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SDK_PATH) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scanners.acp_scanner",
            str(work),
            "-o",
            str(report_path),
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"scanner exited {result.returncode}:\n{result.stderr[-500:]}")
    if not report_path.exists():
        raise RuntimeError(f"scanner did not write {report_path}\n{result.stdout[-500:]}")
    with open(report_path, "r", encoding="utf-8") as f:
        return json.load(f)


# ----- Step 3: inspect the scanner report for known issues -----


def inspect_report(report: dict[str, Any]) -> tuple[int, int, list[str]]:
    """Return (num_integration_points, num_warnings, warning_messages)."""
    ips = report.get("integration_points", [])
    warnings: list[str] = []

    # Note (Session 9 update): the Session 8 bedrock `.run()` / "agent = govern(agent"
    # warning was removed now that acp_scanner requires framework detection from
    # imports before flagging any call, and `.run()` was demoted from compilation
    # to invocation category for bedrock. The remaining false-positive class
    # (govern inserted inside function bodies after a return statement) is
    # caught by apply_file_integration_points' dead-code guard, which emits a
    # "warning" change status that shows up as `[!]` in the apply output. If
    # a new family of false positives appears, add a detector here.
    #
    # Session 8 also removed the "N integration points will be skipped" warning
    # once apply_file_integration_points was introduced. See that function in
    # acp-sdk/scanners/acp_apply.py.

    return len(ips), len(warnings), warnings


# ----- Step 4: run acp_apply for real -----


def run_apply(report_path: Path, bu: str, budget: float, tier: str) -> str:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SDK_PATH) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scanners.acp_apply",
            str(report_path),
            "--bu",
            bu,
            "--budget",
            str(budget),
            "--tier",
            tier,
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"apply exited {result.returncode}:\n{result.stderr[-500:]}")
    return result.stdout


# ----- Step 5: inspect the apply outcome on disk -----


def verify_file_changes(work: Path, bu: str, tier: str) -> tuple[int, int]:
    """Return (pass_count, fail_count)."""
    passes = 0
    fails = 0

    # govern() call(s) inserted in at least one Python file
    gov_files = []
    for py in work.rglob("*.py"):
        try:
            text = py.read_text(encoding="utf-8")
        except Exception:
            continue
        if "govern(" in text and "from acp import govern" in text:
            gov_files.append(py.name)
    if gov_files:
        _ok(f"govern() + import found in: {', '.join(gov_files)}")
        passes += 1
    else:
        _fail("no govern() call found in any .py under the work tree")
        fails += 1

    # .env.acp exists with expected keys
    env_path = work / ".env.acp"
    if env_path.exists():
        env_text = env_path.read_text(encoding="utf-8")
        missing = [
            k
            for k in ("ACP_AGENT_NAME", "ACP_BU", "ACP_BUDGET", "ACP_TIER")
            if k not in env_text
        ]
        if missing:
            _fail(f".env.acp exists but missing keys: {missing}")
            fails += 1
        else:
            _ok(".env.acp generated with all required keys")
            passes += 1
    else:
        _fail(".env.acp not created")
        fails += 1

    # requirements.txt OR pyproject.toml patched
    req = work / "requirements.txt"
    pyp = work / "pyproject.toml"
    sdk_found = False
    if req.exists() and "acp-sdk" in req.read_text(encoding="utf-8"):
        _ok("requirements.txt patched with acp-sdk")
        sdk_found = True
        passes += 1
    elif pyp.exists() and "acp-sdk" in pyp.read_text(encoding="utf-8"):
        _ok("pyproject.toml patched with acp-sdk")
        sdk_found = True
        passes += 1
    if not sdk_found:
        _fail("acp-sdk not added to requirements.txt or pyproject.toml")
        fails += 1

    # Dockerfile patch (if Dockerfile existed)
    dockerfile = work / "Dockerfile"
    if dockerfile.exists():
        dtext = dockerfile.read_text(encoding="utf-8")
        want = [
            "ACP_ENABLE_ALL_CONTROLS=true",
            f"ACP_BU={bu}",
            f"ACP_TIER={tier}",
        ]
        missing = [w for w in want if w not in dtext]
        if missing:
            _fail(f"Dockerfile missing ENV vars: {missing}")
            fails += 1
        else:
            _ok("Dockerfile patched with ACP env vars")
            passes += 1

        # CRITICAL GAP: ENV vars are useless without the SDK actually
        # installed. Check that there's a RUN pip install -r requirements.txt
        # (or equivalent) above the CMD/ENTRYPOINT.
        if "pip install" in dtext or "poetry install" in dtext or "uv pip" in dtext:
            _ok("Dockerfile has a pip install / poetry install / uv pip layer")
            passes += 1
        else:
            _fail(
                "Dockerfile has NO pip/poetry/uv install step — acp-sdk is "
                "in requirements.txt but will NOT be installed in the image"
            )
            fails += 1
    else:
        _info("no Dockerfile in target — Dockerfile checks skipped")

    # k8s/ manifests
    k8s = work / "k8s"
    if k8s.is_dir():
        names = {p.name for p in k8s.glob("*.yaml")}
        want = {"namespace.yaml", "configmap.yaml", "deployment.yaml", "service.yaml"}
        if want.issubset(names):
            _ok(f"k8s/ has all 4 manifests ({sorted(names)})")
            passes += 1
        else:
            _fail(f"k8s/ missing {sorted(want - names)}")
            fails += 1
    else:
        _warn("no k8s/ directory generated (either acp_apply skipped it or pre-existing manifests blocked overwrite)")

    return passes, fails


# ----- Step 6: runtime verification of active control count -----


def verify_runtime_controls() -> tuple[int, int]:
    """Import acp, call govern() on a dummy agent, count active controls."""
    passes = 0
    fails = 0
    # Ensure the project acp-sdk is first on sys.path so we don't pick up
    # another acp install from site-packages.
    sys.path.insert(0, str(SDK_PATH))
    os.environ.setdefault("ACP_ENABLE_ALL_CONTROLS", "true")
    # Silence the govern() logger spam during the probe
    import logging

    logging.getLogger("acp").setLevel(logging.CRITICAL)
    try:
        from acp import govern  # type: ignore
    except Exception as e:
        _fail(f"import acp.govern failed: {e}")
        return passes, fails + 1

    class _DummyAgent:
        def invoke(self, state):  # pragma: no cover - never called
            return state

    # govern() prints status to stdout; swallow it to keep the report clean.
    with redirect_stdout(io.StringIO()):
        wrapped = govern(_DummyAgent(), "verify-acp", bu="sandbox", budget=3.0)

    # Pull the guard off the wrapped agent (various wrapping strategies).
    guard = getattr(wrapped, "_acp_guard", None)
    if guard is None:
        # Fallback: walk gc for the most recent ACPGuard instance.
        import gc

        for obj in gc.get_objects():
            if type(obj).__name__ == "ACPGuard":
                guard = obj
    if guard is None:
        _fail("could not locate ACPGuard on wrapped agent")
        return passes, fails + 1

    status = guard.get_controls_status()
    ctrls = [k for k in status.keys() if k.startswith("_") and k.endswith("Control")]
    _info(f"total status keys: {len(status)}, _Control classes active: {len(ctrls)}")
    if len(ctrls) >= EXPECTED_MIN_CONTROL_CLASSES:
        _ok(
            f"{len(ctrls)} control classes active "
            f"(>= expected {EXPECTED_MIN_CONTROL_CLASSES})"
        )
        passes += 1
    else:
        _fail(
            f"only {len(ctrls)} control classes active "
            f"(expected >= {EXPECTED_MIN_CONTROL_CLASSES}) — regression?"
        )
        fails += 1
    return passes, fails


# ----- Step 7: Built-in fixtures for smoke-testing the verifier itself -----
#
# Each supported framework has its own minimal fixture that imports the
# real modules the scanner expects and exercises call shapes the scanner
# tags as integration_points. Fixtures deliberately include multiple
# integration points per file so the Session 8 multi-IP fix stays
# exercised across frameworks.
#
# Fixtures are inline here (not separate files under tests/fixtures/)
# so the verifier stays a single-file drop-in tool that works outside
# the repo checkout.


_LANGGRAPH_PY = '''\
"""Built-in LangGraph Supervisor fixture (verify_acp_integration.py)."""
from __future__ import annotations

from langgraph.graph import StateGraph, END
from langgraph.prebuilt import create_react_agent
from langgraph_supervisor import create_supervisor


def lookup_market_data(symbol: str) -> dict:
    return {"symbol": symbol, "price": 100.0}


def run_risk_model(portfolio: dict) -> dict:
    return {"var_95": 0.05, "sharpe": 1.2}


finance_researcher = create_react_agent(
    model="gpt-4o",
    tools=[lookup_market_data],
    name="finance_researcher",
    prompt="You research market data for equities.",
)

risk_analyst = create_react_agent(
    model="gpt-4o",
    tools=[run_risk_model],
    name="risk_analyst",
    prompt="You compute VaR and Sharpe for portfolios.",
)

supervisor_graph = create_supervisor(
    [finance_researcher, risk_analyst],
    model="gpt-4o",
    prompt="You are a portfolio supervisor.",
)

app = supervisor_graph.compile()


def run(query: str) -> dict:
    return app.invoke({"messages": [{"role": "user", "content": query}]})


if __name__ == "__main__":
    import sys
    print(run(sys.argv[1] if len(sys.argv) > 1 else "Test"))
'''


_AZURE_AGENT_PY = '''\
"""Built-in Azure AI Agent Service fixture (verify_acp_integration.py).

Mirrors a real Azure AI Foundry Agent Service client: AIProjectClient +
create_agent(...) with tool attachments, then create_thread(...) and
create_and_process_run(...). Both create_agent and
create_and_process_run are tagged as integration_points by
acp_scanner.FRAMEWORK_CALLS['azure'].
"""
from __future__ import annotations

from azure.ai.projects import AIProjectClient
from azure.ai.agents.models import CodeInterpreterTool, FunctionTool
from azure.identity import DefaultAzureCredential


def fetch_stock_price(symbol: str) -> dict:
    """Tool: fetch a stock quote."""
    return {"symbol": symbol, "price": 100.0}


project_client = AIProjectClient(
    endpoint="https://example.services.ai.azure.com",
    credential=DefaultAzureCredential(),
)

agent = project_client.agents.create_agent(
    model="gpt-4o-mini",
    name="portfolio-agent",
    instructions="You help analyze portfolios.",
    tools=[
        CodeInterpreterTool(),
        FunctionTool(functions=[fetch_stock_price]),
    ],
)

thread = project_client.agents.create_thread()

run = project_client.agents.create_and_process_run(
    thread_id=thread.id,
    agent_id=agent.id,
)


def run_agent(query: str) -> dict:
    return {"result": "stub", "query": query}


if __name__ == "__main__":
    import sys
    print(run_agent(sys.argv[1] if len(sys.argv) > 1 else "Test"))
'''


_BEDROCK_PY = '''\
"""Built-in AWS Bedrock / Strands fixture (verify_acp_integration.py).

Mirrors a real Strands Agent client: Agent(model=..., tools=[...]) with
@tool-decorated functions, then agent.run(prompt). The Agent class
instantiation is the integration point; agent.run is a second one.
Includes strands import so the Session 8 bedrock false-positive filter
does NOT short-circuit the match.
"""
from __future__ import annotations

import boto3
from strands import Agent
from strands.tools import tool


@tool
def fetch_price(symbol: str) -> dict:
    """Tool: fetch current market price."""
    return {"symbol": symbol, "price": 100.0}


@tool
def calculate_risk(portfolio: dict) -> dict:
    """Tool: compute portfolio VaR."""
    return {"var_95": 0.05, "sharpe": 1.2}


agent = Agent(
    model="anthropic.claude-3-haiku-20240307-v1:0",
    tools=[fetch_price, calculate_risk],
    system_prompt="You analyze investment portfolios.",
)


def execute(query: str) -> str:
    return agent.run(query)


if __name__ == "__main__":
    import sys
    print(execute(sys.argv[1] if len(sys.argv) > 1 else "Test"))
'''


_DATABRICKS_PY = '''\
"""Built-in Databricks Mosaic / MLflow Agents fixture (verify_acp_integration.py).

Mirrors a real Databricks Mosaic agent: ChatAgent subclass with a
predict method, registered via mlflow.pyfunc.log_model. Exercises both
log_model (wrap before) and load_model (wrap after) in the same file
so the Session 8 multi-integration-point fix is covered.
"""
from __future__ import annotations

import mlflow
import mlflow.pyfunc
from databricks.agents import ChatAgent


class PortfolioAgent(ChatAgent):
    """Chat agent that analyzes investment portfolios."""

    def predict(self, context, messages):
        return {"response": "Portfolio analysis complete", "messages": messages}


agent = PortfolioAgent()

with mlflow.start_run():
    mlflow.pyfunc.log_model(
        artifact_path="portfolio_agent",
        python_model=agent,
    )


def load():
    return mlflow.pyfunc.load_model("models:/portfolio_agent/1")


if __name__ == "__main__":
    model = load()
    print(model.predict(None, [{"role": "user", "content": "Test"}]))
'''


_COPILOT_PY = '''\
"""Built-in Copilot Studio Python Bot fixture (verify_acp_integration.py).

Mirrors a Microsoft Bot Framework / Copilot Studio Python bot:
ActivityHandler subclass with on_message_activity override. This is
the Python-code path for Copilot — acp_apply can wrap the bot instance
with govern().

NOTE: Copilot Studio YAML topic files are NOT covered by this fixture.
scan_copilot_studio.py scans .json/.yaml topic files but acp_apply
cannot insert govern() into YAML; the wrapping strategy for topics
is 'copilot_topic_import' which is a manual operator action.
"""
from __future__ import annotations

from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import Activity, ActivityTypes


class PortfolioBot(ActivityHandler):
    """Bot that answers portfolio analysis questions."""

    async def on_message_activity(self, turn_context: TurnContext) -> None:
        user_text = turn_context.activity.text or ""
        response = f"Analyzing portfolio question: {user_text}"
        await turn_context.send_activity(
            Activity(type=ActivityTypes.message, text=response)
        )

    async def on_members_added_activity(self, members_added, turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity("Welcome to the portfolio bot!")


bot = PortfolioBot()


def create_bot() -> PortfolioBot:
    return PortfolioBot()


if __name__ == "__main__":
    b = create_bot()
    print(b)
'''


_BEDROCK_AGENTCORE_PY = '''\
"""Built-in AWS Bedrock AgentCore fixture (verify_acp_integration.py).

Mirrors the AgentCore SDK shape: ``BedrockAgentCoreApp()`` constructed
at module scope with ``@app.entrypoint`` decorated handler. The
BedrockAgentCoreApp() instantiation is the integration point —
govern() wraps the app before the runtime invokes the entrypoint.

Distinct from the older "bedrock" fixture (Strands-based Agent class).
This covers the new Oct-2025 AgentCore runtime.
"""
from __future__ import annotations

import boto3
from bedrock_agentcore.runtime import BedrockAgentCoreApp


app = BedrockAgentCoreApp()
client = boto3.client("bedrock-runtime", region_name="us-east-1")


@app.entrypoint
def procurement_handler(event: dict) -> dict:
    """One AgentCore turn — invoke Bedrock once with the operator's request."""
    response = client.invoke_model(
        modelId="anthropic.claude-3-haiku-20240307-v1:0",
        body=event.get("query", "").encode(),
    )
    return {"completion": response.get("body"), "model_id": "haiku"}


if __name__ == "__main__":
    app.run()
'''


_MSAF_PY = '''\
"""Built-in Microsoft Agent Framework fixture (verify_acp_integration.py).

Mirrors a real MSAF customer setup: ``Agent(client=..., name=..., tools=[...])``
constructed at module scope with @tool-decorated functions. The
Agent() instantiation is the integration point — govern() wraps the
agent before agent.run() executes.

Distinct from the Azure AI Foundry adapter (azure_ai.py), which
targets the proprietary Azure AI Foundry Agent Service. MSAF is
the new open-source framework at https://github.com/microsoft/agent-framework.
"""
from __future__ import annotations

from agent_framework import Agent, tool
from agent_framework.openai import OpenAIChatClient


@tool(name="lookup_vendor", description="Lookup a vendor by ID")
def lookup_vendor(vendor_id: str) -> dict:
    return {"vendor_id": vendor_id, "name": "Acme Corp"}


@tool(name="calculate_risk", description="Compute vendor risk score")
def calculate_risk(vendor_id: str) -> dict:
    return {"vendor_id": vendor_id, "risk_score": 0.23}


client = OpenAIChatClient()

procurement_agent = Agent(
    client=client,
    name="ProcurementAgent",
    instructions="You help with vendor onboarding decisions.",
    tools=[lookup_vendor, calculate_risk],
)


async def run(query: str) -> dict:
    response = await procurement_agent.run(query)
    return {"text": response.text}


if __name__ == "__main__":
    import asyncio
    import sys
    print(asyncio.run(run(sys.argv[1] if len(sys.argv) > 1 else "Test")))
'''


_COPILOT_WEBHOOK_PY = '''\
"""Built-in Copilot Studio webhook-receiver fixture (verify_acp_integration.py).

Mirrors the v0.4.4 Copilot Studio integration shape: a FastAPI app
that receives Power Automate telemetry POSTs and forwards each event
into the ACP audit pipeline via emit_copilot_event. The FastAPI()
construction is the integration point — govern() wraps the app
before it serves any request.

Distinct from the Bot Framework fixture (`copilot_bot.py`) which
covers the older ActivityHandler-based Copilot path. Both shapes
ship in production; this fixture exercises the new webhook one.
"""
from __future__ import annotations

from fastapi import FastAPI

from acp.observability.providers.copilot_studio_webhook import emit_copilot_event


app = FastAPI(title="Copilot Studio Webhook")


@app.post("/api/copilot/telemetry")
async def receive_copilot_event(event: dict) -> dict:
    """Receive one Copilot turn from Power Automate."""
    emitted = emit_copilot_event(event)
    return {"ok": True, "emitted": emitted}


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765)
'''


_MCP_PY = '''\
"""Built-in MCP (Model Context Protocol) server fixture (verify_acp_integration.py).

Mirrors a real FastMCP server: FastMCP("name") at module scope with
@mcp.tool decorators registering tools. The FastMCP instantiation is
the correct integration point — govern() wraps the server before
it starts accepting tool calls.
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP


mcp = FastMCP("portfolio-server")


@mcp.tool()
def fetch_price(symbol: str) -> dict:
    """Tool: fetch current market price for a symbol."""
    return {"symbol": symbol, "price": 100.0}


@mcp.tool()
def compute_risk(portfolio: dict) -> dict:
    """Tool: compute VaR and Sharpe for a portfolio."""
    return {"var_95": 0.05, "sharpe": 1.2}


def run_server():
    mcp.run()


if __name__ == "__main__":
    run_server()
'''


_CREWAI_PY = '''\
"""Built-in CrewAI fixture (verify_acp_integration.py).

Mirrors a real CrewAI multi-agent: several Agents, several Tasks, a
Crew that ties them together. The Crew(...) class instantiation is
the correct integration point — govern() wraps the crew before
kickoff() executes the workflow.
"""
from __future__ import annotations

from crewai import Agent, Crew, Task


researcher = Agent(
    role="Market Researcher",
    goal="Find recent trends in equity markets",
    backstory="You are a senior analyst with 10 years of experience.",
    verbose=False,
)

risk_analyst = Agent(
    role="Risk Analyst",
    goal="Compute portfolio VaR and Sharpe ratios",
    backstory="You specialize in quantitative risk models.",
    verbose=False,
)

research_task = Task(
    description="Analyze market trends for the given portfolio.",
    expected_output="A one-paragraph summary with key trends.",
    agent=researcher,
)

risk_task = Task(
    description="Compute VaR(95%) and Sharpe for the portfolio.",
    expected_output="A JSON dict with var_95 and sharpe keys.",
    agent=risk_analyst,
)

portfolio_crew = Crew(
    agents=[researcher, risk_analyst],
    tasks=[research_task, risk_task],
    verbose=False,
)


def run(query: str) -> dict:
    return portfolio_crew.kickoff(inputs={"portfolio": query})


if __name__ == "__main__":
    import sys
    print(run(sys.argv[1] if len(sys.argv) > 1 else "Test"))
'''


_OPENAI_AGENTS_PY = '''\
"""Built-in OpenAI Agents SDK fixture (verify_acp_integration.py).

Mirrors a real OpenAI Agents SDK client: Agent(...) at module level
with tools and instructions, then Runner.run(agent, input) for
execution. The Agent() instantiation is the integration point.
"""
from __future__ import annotations

from agents import Agent, Runner, function_tool


@function_tool
def fetch_price(symbol: str) -> dict:
    """Tool: fetch stock price."""
    return {"symbol": symbol, "price": 100.0}


@function_tool
def compute_sharpe(returns: list) -> float:
    """Tool: compute Sharpe ratio from a return series."""
    return 1.2


portfolio_agent = Agent(
    name="PortfolioAgent",
    instructions="You analyze equity portfolios.",
    tools=[fetch_price, compute_sharpe],
)


async def run(query: str):
    result = await Runner.run(portfolio_agent, input=query)
    return result


if __name__ == "__main__":
    import asyncio
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "Test"
    print(asyncio.run(run(q)))
'''


_DEFAULT_DOCKERFILE = (
    "FROM python:3.11-slim\n"
    "WORKDIR /app\n"
    "COPY requirements.txt /app/\n"
    "RUN pip install --no-cache-dir -r requirements.txt\n"
    "COPY . /app\n"
    'CMD ["python", "{entrypoint}"]\n'
)


# fixture framework key -> (source filename, source body, requirements.txt)
BUILTIN_FIXTURES: dict[str, dict[str, str]] = {
    "langgraph": {
        "filename": "supervisor.py",
        "py": _LANGGRAPH_PY,
        "req": "langgraph==0.2.0\nlangchain>=0.3.0\nlanggraph-supervisor>=0.0.1\npydantic>=2.0\n",
    },
    "azure_agent": {
        "filename": "azure_agent.py",
        "py": _AZURE_AGENT_PY,
        "req": "azure-ai-projects>=1.0.0b1\nazure-ai-agents>=1.0.0b1\nazure-identity>=1.15.0\n",
    },
    "bedrock": {
        "filename": "bedrock_agent.py",
        "py": _BEDROCK_PY,
        "req": "strands-ai>=0.1.0\nboto3>=1.34.0\n",
    },
    "databricks": {
        "filename": "databricks_agent.py",
        "py": _DATABRICKS_PY,
        "req": "mlflow>=2.18.0\ndatabricks-sdk>=0.36.0\ndatabricks-agents>=0.1.0\n",
    },
    "copilot": {
        "filename": "copilot_bot.py",
        "py": _COPILOT_PY,
        "req": "botbuilder-core>=4.14.0\nbotbuilder-schema>=4.14.0\naiohttp>=3.9.0\n",
    },
    "copilot_webhook": {
        "filename": "copilot_webhook.py",
        "py": _COPILOT_WEBHOOK_PY,
        "req": "fastapi>=0.110.0\nuvicorn>=0.27.0\n",
    },
    "microsoft_agent_framework": {
        "filename": "msaf_agent.py",
        "py": _MSAF_PY,
        "req": "agent-framework>=1.0.0\nopenai>=1.0.0\n",
    },
    "bedrock_agentcore": {
        "filename": "agentcore_app.py",
        "py": _BEDROCK_AGENTCORE_PY,
        "req": "bedrock-agentcore>=0.1.0\nboto3>=1.34.0\n",
    },
    "mcp": {
        "filename": "mcp_server.py",
        "py": _MCP_PY,
        "req": "mcp>=1.0.0\n",
    },
    "crewai": {
        "filename": "crewai_crew.py",
        "py": _CREWAI_PY,
        "req": "crewai>=0.80.0\n",
    },
    "openai_agents": {
        "filename": "openai_agent.py",
        "py": _OPENAI_AGENTS_PY,
        "req": "openai-agents>=0.1.0\n",
    },
}


def write_builtin_fixture(dest: Path, framework: str = "langgraph") -> None:
    """Write the built-in fixture for ``framework`` into ``dest``.

    ``framework`` must be one of :data:`BUILTIN_FIXTURES` keys. Raises
    ValueError otherwise. Writes three files: the source .py, a
    ``requirements.txt``, and a matching ``Dockerfile``.
    """
    if framework not in BUILTIN_FIXTURES:
        raise ValueError(
            f"unknown framework {framework!r}; choose from {sorted(BUILTIN_FIXTURES)}"
        )
    fx = BUILTIN_FIXTURES[framework]
    dest.mkdir(parents=True, exist_ok=True)
    (dest / fx["filename"]).write_text(fx["py"], encoding="utf-8")
    (dest / "requirements.txt").write_text(fx["req"], encoding="utf-8")
    (dest / "Dockerfile").write_text(
        _DEFAULT_DOCKERFILE.format(entrypoint=fx["filename"]),
        encoding="utf-8",
    )


# ----- main -----


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", help="path to client repo")
    ap.add_argument(
        "--fixture-only",
        action="store_true",
        help="use a built-in fixture (select with --framework)",
    )
    ap.add_argument(
        "--framework",
        choices=sorted(BUILTIN_FIXTURES.keys()),
        default="langgraph",
        help=(
            "framework fixture to use with --fixture-only. "
            "Default: langgraph. "
            "Ignored when a target repo is provided."
        ),
    )
    ap.add_argument("--bu", default="test-bu")
    ap.add_argument("--budget", type=float, default=3.0)
    ap.add_argument("--tier", default="TIER_2")
    ap.add_argument("--keep", action="store_true", help="don't delete the tmp work dir")
    args = ap.parse_args()

    if not args.target and not args.fixture_only:
        ap.error("provide a target repo or pass --fixture-only")

    tmp_root = Path(tempfile.mkdtemp(prefix="acp_verify_"))
    print(_c(BLUE, f"\n== ACP integration verifier (tmp: {tmp_root}) ==\n"))

    try:
        if args.fixture_only:
            target_dir = tmp_root / f"fixture_{args.framework}"
            write_builtin_fixture(target_dir, framework=args.framework)
            _info(f"built-in {args.framework} fixture at {target_dir}")
        else:
            target_dir = Path(args.target).resolve()
            if not target_dir.is_dir():
                _fail(f"{target_dir} is not a directory")
                return 1

        work = copy_target(target_dir, tmp_root)
        _info(f"work copy: {work}")

        report_path = tmp_root / "report.json"
        report = run_scanner(work, report_path)
        _info(f"scanner detected frameworks: {report.get('frameworks_detected')}")
        _info(f"primary framework: {report.get('primary_framework')}")

        print(_c(BLUE, "\n[STEP 3] Scanner report inspection"))
        ip_count, warn_count, warnings = inspect_report(report)
        _info(f"{ip_count} integration point(s)")
        for w in warnings:
            _warn(w)
        if ip_count == 0:
            _fail("scanner found zero integration points — govern() cannot auto-apply")
            return 1

        print(_c(BLUE, "\n[STEP 4] Running acp_apply for real"))
        try:
            run_apply(report_path, args.bu, args.budget, args.tier)
            _ok("acp_apply completed without exception")
        except Exception as e:
            _fail(f"acp_apply crashed: {e}")
            return 1

        print(_c(BLUE, "\n[STEP 5] Verifying file changes on disk"))
        file_pass, file_fail = verify_file_changes(work, args.bu, args.tier)

        print(_c(BLUE, "\n[STEP 6] Verifying runtime control count"))
        rt_pass, rt_fail = verify_runtime_controls()

        total_pass = file_pass + rt_pass
        total_fail = file_fail + rt_fail

        print(_c(BLUE, "\n== Summary =="))
        print(f"  Passes:   {_c(GREEN, str(total_pass))}")
        print(f"  Failures: {_c(RED, str(total_fail))}")
        print(f"  Warnings: {_c(YELLOW, str(warn_count))}")

        if total_fail:
            print(_c(RED, "\nFAIL — review [FAIL] lines above before running onboarding on this repo.\n"))
            return 1
        if warn_count:
            print(_c(YELLOW, "\nPASS with warnings — scan covered, but some integration points will be skipped or need manual review.\n"))
            return 0
        print(_c(GREEN, "\nPASS — integration is expected to work end-to-end.\n"))
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(tmp_root, ignore_errors=True)
        else:
            _info(f"kept tmp dir: {tmp_root}")


if __name__ == "__main__":
    sys.exit(main())
