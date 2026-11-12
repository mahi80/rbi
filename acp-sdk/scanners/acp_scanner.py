#!/usr/bin/env python3
"""ACP Universal Agent Scanner — Detect any AI agent framework and generate integration report.

Scans a Python project for AI agent patterns across ALL supported frameworks
and produces a JSON report showing exactly where to integrate ACP governance.

Supported Frameworks:
  - LangGraph / LangGraph Supervisor
  - Azure AI Foundry / Azure AI Agent
  - AWS Bedrock AgentCore / Strands
  - Databricks Mosaic AI / MLflow Agents
  - Microsoft Copilot Studio / Power Platform
  - CrewAI
  - OpenAI Agents SDK
  - Generic Python agents

Usage:
    python acp_scanner.py /path/to/project
    python acp_scanner.py /path/to/project -o scan_report.json
    python acp_scanner.py /path/to/project --diff previous_report.json
    python acp_scanner.py /path/to/project --skills        # also scan agent skills / plugins (needs SkillSpector)

Requirements: Python 3.8+ (stdlib only — zero external dependencies)
Output: JSON report with NO source code (only metadata: paths, line numbers, patterns)

Copyright (c) 2026 ACP Governance Platform — onecontrol.ai
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field


# Force UTF-8 on stdout/stderr so box-drawing and arrow characters used in
# the CLI output do not crash on Windows cp1252 terminals. Runs at import
# time so every entry point is covered — CLI (main), programmatic
# (UniversalScanner) from the dashboard onboarding flow, and tests. No-op
# when streams are already UTF-8 or do not support reconfigure.
try:
    for _stream in (sys.stdout, sys.stderr):
        _enc = (getattr(_stream, "encoding", None) or "").lower()
        if _enc and _enc != "utf-8" and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


# ═══════════════════════════════════════════════════════════
# DATA MODELS
# ═══════════════════════════════════════════════════════════

@dataclass
class Finding:
    file: str
    line: int
    pattern: str
    category: str       # import | definition | compilation | invocation | tool | config
    framework: str      # langgraph | azure | bedrock | databricks | copilot | crewai | openai | generic
    detail: str
    severity: str       # integration_point | info | warning


@dataclass
class AgentInfo:
    name: str
    framework: str
    file: str
    line: int
    agent_type: str     # graph | agent | crew | endpoint | bot | function
    execution_mode: str # sync | async | both | unknown
    node_count: int = 0
    tool_count: int = 0


@dataclass
class IntegrationPoint:
    file: str
    line: int
    current_code: str
    framework: str
    method: str         # govern | topic_import | adapter_config
    code_to_add: str
    insert_after: bool = True


@dataclass
class ScanReport:
    scan_version: str = "1.0.0"
    scan_time: str = ""
    project_root: str = ""
    python_files_scanned: int = 0
    json_files_scanned: int = 0
    frameworks_detected: List[str] = field(default_factory=list)
    primary_framework: str = ""
    agents: List[Dict[str, Any]] = field(default_factory=list)
    integration_points: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    sdk_requirements: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Dict[str, Any] = field(default_factory=dict)
    workflow_edges: List[Dict[str, Any]] = field(default_factory=list)
    workflow_nodes: List[str] = field(default_factory=list)
    multi_agent: Dict[str, Any] = field(default_factory=dict)
    # Agent skills / plugins found in the project and their pre-install scan (populated with --skills)
    skills: Dict[str, Any] = field(default_factory=dict)
    # Diff fields (populated when --diff is used)
    diff: Optional[Dict[str, Any]] = None


# ═══════════════════════════════════════════════════════════
# FRAMEWORK PATTERN DEFINITIONS
# ═══════════════════════════════════════════════════════════

FRAMEWORK_IMPORTS = {
    "langgraph": [
        "langgraph", "langgraph.graph", "langgraph.prebuilt",
        "langgraph.graph.state", "langgraph.checkpoint",
    ],
    "azure": [
        "azure.ai.projects", "azure.ai.agents", "azure.ai.inference",
        "azure.identity", "azure.ai.evaluation",
        "agent_framework_azure_ai",
    ],
    "bedrock": [
        "strands", "strands.tools", "strands.multiagent",
        "boto3",
    ],
    "databricks": [
        "mlflow", "mlflow.pyfunc", "mlflow.langchain",
        "databricks.sdk", "databricks.agents",
    ],
    "crewai": [
        "crewai",
    ],
    "openai_agents": [
        "agents", "openai.agents",
    ],
    "copilot": [
        "botbuilder", "microsoft.agents", "botframework",
        # v0.4.4: customers can also host the Copilot telemetry webhook
        # receiver as a FastAPI app — the integration point in that
        # shape is the FastAPI() construction. Detected by the import
        # of emit_copilot_event from the acp helper.
        "acp.observability.providers.copilot_studio_webhook",
    ],
    "mcp": [
        "mcp", "mcp.server", "mcp.client", "mcp.server.fastmcp",
        "fastapi_mcp", "langchain_mcp",
        "toolbox_core", "toolbox_langchain", "toolbox_llamaindex",
    ],
    "a2a": [
        "a2a", "google.adk", "google.adk.a2a", "google.adk.agents",
        "google.adk.tools", "google.adk.runners", "google.adk.apps",
        "a2a_sdk",
    ],
    "evoagentx": [
        "evoagentx", "evoagentx.workflow", "evoagentx.agents",
        "evoagentx.models", "evoagentx.workflow.workflow_graph",
    ],
    "microsoft_agent_framework": [
        # PyPI: agent-framework, repo: microsoft/agent-framework
        "agent_framework", "agent_framework.agents",
        "agent_framework.foundry", "agent_framework.openai",
        "agent_framework.workflows",
    ],
    "bedrock_agentcore": [
        # PyPI: bedrock-agentcore (new Oct-2025 AWS runtime). Distinct
        # from the older "bedrock" framework (Strands-based) above.
        "bedrock_agentcore", "bedrock_agentcore.runtime",
    ],
}

FRAMEWORK_CLASSES = {
    "langgraph": {"StateGraph", "CompiledGraph", "CompiledStateGraph"},
    "azure": {"AIProjectClient", "AgentsClient", "AzureOpenAI", "AzureAIAgentClient"},
    "bedrock": {"Agent"},  # Strands Agent
    "databricks": {"ChatAgent", "ResponsesAgent"},
    "crewai": {"Agent", "Crew", "Task"},
    "openai_agents": {"Agent", "Runner"},
    "mcp": {"Server", "FastMCP", "MCPServer", "ClientSession", "MCPClient", "ToolboxClient"},
    "a2a": {"A2AClient", "A2AServer", "AgentCard", "Agent", "App", "InMemoryRunner"},
    "evoagentx": {"WorkFlowGraph", "WorkFlowNode", "WorkFlowEdge", "WorkFlow", "CustomizeAgent", "AgentManager"},
    "microsoft_agent_framework": {"BaseAgent", "AgentExecutor", "ChatAgent"},
    "bedrock_agentcore": {"BedrockAgentCoreApp"},
}

FRAMEWORK_CALLS = {
    "langgraph": {
        "compile": ("compilation", "Graph compilation — add govern() here"),
        "create_react_agent": ("compilation", "Prebuilt ReAct agent — add govern() here"),
        "create_supervisor": ("compilation", "LangGraph Supervisor — add govern() here"),
        "add_node": ("definition", "Node registration"),
        "add_edge": ("definition", "Edge definition"),
        "add_conditional_edges": ("definition", "Conditional routing"),
        "invoke": ("invocation", "Sync execution"),
        "ainvoke": ("invocation", "Async execution"),
        "stream": ("invocation", "Sync streaming"),
        "astream": ("invocation", "Async streaming"),
        "astream_events": ("invocation", "Event streaming"),
    },
    "azure": {
        "create_agent": ("compilation", "Agent creation — add govern() here"),
        "create_and_process_run": ("compilation", "Agent run — add govern() here"),
        "create_thread": ("invocation", "Thread creation"),
        "create_run": ("invocation", "Run execution"),
        "submit_tool_outputs": ("invocation", "Tool output submission"),
        "get_messages": ("invocation", "Message retrieval"),
    },
    "bedrock": {
        # Strands Agent class instantiation — this is the correct
        # wrapping point (the Agent object is the stateful thing).
        "Agent": ("compilation", "Strands Agent creation — add govern() here"),
        # Agent.run(prompt) is an invocation, not a compilation.
        "run": ("invocation", "Agent execution"),
        "serve_a2a": ("config", "Agent-to-Agent deployment"),
        # boto3 Bedrock patterns
        "invoke_agent": ("invocation", "Bedrock agent invocation"),
        "create_agent": ("compilation", "Bedrock agent creation — add govern() here"),
    },
    "databricks": {
        # MLflow model methods live on module functions, not on variables.
        # Wrapping them produces malformed code like
        #   `mlflow.pyfunc.log_model(artifact_path = govern(...))`
        # because the scanner can't extract a sensible LHS identifier.
        # These are demoted to invocation so they appear in the findings
        # list for observability but do not become integration_points.
        # The real integration point for Databricks Mosaic is the ChatAgent
        # / ResponsesAgent SUBCLASS instantiation, detected via
        # visit_ClassDef + visit_Call (same pattern as Copilot bots).
        "log_model": ("invocation", "MLflow model registration"),
        "save_model": ("invocation", "MLflow model save"),
        "load_model": ("invocation", "MLflow model load"),
        "set_model": ("invocation", "MLflow model entrypoint"),
        "predict": ("invocation", "Model prediction"),
        "predict_proba": ("invocation", "Model probability prediction"),
        "deploy": ("config", "Endpoint deployment"),
    },
    "crewai": {
        # Session 10: Crew(agents=[...], tasks=[...]) class instantiation
        # is the correct integration point — it's a module-level stateful
        # object that govern() wraps before kickoff. `kickoff()` itself is
        # a method invocation (same dead-code-inside-function risk as
        # bedrock `.run()` and copilot `bot = MyBot()` inside helpers).
        "Crew": ("compilation", "CrewAI Crew creation — add govern() here"),
        "kickoff": ("invocation", "Crew execution"),
        "execute_task": ("invocation", "Task execution"),
    },
    "mcp": {
        # Session 10: FastMCP("name") / Server("name") / MCPServer("name")
        # class instantiation is the correct integration point for MCP
        # servers. `call_tool` and `list_tools` are runtime invocations.
        "FastMCP": ("compilation", "FastMCP server creation — add govern() here"),
        "Server": ("compilation", "MCP Server creation — add govern() here"),
        "MCPServer": ("compilation", "MCP Server creation — add govern() here"),
        "call_tool": ("invocation", "MCP tool call"),
        "list_tools": ("invocation", "MCP tool discovery"),
        "mount": ("config", "FastAPI MCP server mount"),
    },
    "openai_agents": {
        # Session 10: OpenAI Agents SDK — Agent(name=..., instructions=...,
        # tools=[...]) is the class instantiation, Runner.run(agent) is
        # the execution invocation.
        "Agent": ("compilation", "OpenAI Agent creation — add govern() here"),
    },
    "a2a": {
        "send_task": ("compilation", "A2A task dispatch — add govern() here"),
        "send_message": ("invocation", "A2A message send"),
        "serve_a2a": ("config", "A2A server deployment"),
        "get_task": ("invocation", "A2A task retrieval"),
        # Google ADK patterns
        "Agent": ("compilation", "Google ADK Agent creation — add govern() here"),
        "App": ("compilation", "Google ADK App creation — add govern() here"),
    },
    "evoagentx": {
        "execute": ("compilation", "Workflow execution — add govern() here"),
        "add_agent": ("definition", "Agent registration"),
    },
    "copilot": {
        # FastAPI() construction is the integration point when the
        # customer is hosting a Copilot telemetry webhook receiver.
        # Gated by the import-detection rule below — only fires when
        # acp.observability.providers.copilot_studio_webhook (or one
        # of the Bot Framework imports) is present.
        "FastAPI": ("compilation", "Copilot Studio webhook host — add govern() here"),
    },
    "microsoft_agent_framework": {
        # MSAF's user-facing Agent class is the integration point —
        # it's the stateful module-level object that govern() wraps
        # before agent.run() executes. AgentExecutor wraps an Agent
        # for use inside Workflows and is also a valid wrap target.
        "Agent": ("compilation", "MSAF Agent — add govern() here"),
        "AgentExecutor": ("compilation", "MSAF AgentExecutor — add govern() here"),
        # `agent.run` and `agent.run_stream` are invocation, not the
        # right wrap target. Listed for observability findings only.
        "run": ("invocation", "MSAF agent execution"),
        "run_stream": ("invocation", "MSAF agent streaming"),
    },
    "bedrock_agentcore": {
        # BedrockAgentCoreApp() construction is the integration point —
        # govern() wraps the app before @app.entrypoint runs.
        "BedrockAgentCoreApp": ("compilation", "AgentCore App — add govern() here"),
    },
}


# ═══════════════════════════════════════════════════════════
# AST VISITOR
# ═══════════════════════════════════════════════════════════

class UniversalVisitor(ast.NodeVisitor):
    """Walks Python AST detecting patterns across all frameworks."""

    def __init__(self, rel_path: str):
        self.rel_path = rel_path
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.integration_points: List[IntegrationPoint] = []
        self.detected_frameworks: Set[str] = set()
        self.node_names: List[str] = []
        self.edge_list: List[Dict[str, Any]] = []   # {source, target, type, condition?}
        self.crew_process: str = ""                   # "sequential" | "hierarchical"
        self.tool_count = 0
        self.has_partial = False
        self.has_async = False
        self.has_sync = False
        # Multi-agent detection
        self.sub_agent_names: List[str] = []
        self.multi_agent_type: Optional[str] = None   # "supervisor" | "crew" | "orchestrator"

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._check_import(alias.name, node.lineno)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        self._check_import(module, node.lineno)
        names = [a.name for a in (node.names or [])]
        # Session 10: do NOT add frameworks based on imported class names.
        # The same class name (Agent, Crew, Task, Server) appears across
        # multiple frameworks (bedrock, crewai, openai_agents, mcp) so
        # matching on class name produces cross-framework false positives.
        # Framework detection now flows exclusively from the IMPORTED
        # MODULE path via _check_import above. FRAMEWORK_CLASSES is still
        # used by visit_ClassDef for base-class detection (ChatAgent,
        # ActivityHandler, etc.) which is unambiguous because it checks
        # explicit inheritance, not a bare name.
        # Check functools.partial
        if module == "functools" and "partial" in names:
            self.has_partial = True
        # Check @tool decorator from strands
        if module.startswith("strands") and "tool" in names:
            self.detected_frameworks.add("bedrock")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func_name = self._get_call_name(node.func)

        # Check against all framework call patterns
        for fw, patterns in FRAMEWORK_CALLS.items():
            if func_name in patterns:
                category, detail = patterns[func_name]

                # ──────────────────────────────────────────────────────────
                # Session 9 generic false-positive guard — import-based gate
                # ──────────────────────────────────────────────────────────
                # Most framework call patterns use generic verbs like run,
                # execute, compile, predict, log_model, kickoff. These names
                # collide across frameworks and with ordinary Python. Before
                # flagging a call as a framework integration point, require
                # the framework to have ALREADY been detected from an import
                # statement on an earlier line of the same file. AST traversal
                # visits Import / ImportFrom before module-level calls, so by
                # the time we reach a Call at module scope, self.detected_
                # frameworks is populated from imports.
                #
                # This replaces the Session 8 bedrock-specific `.run()`
                # filter with a universal rule: no call match for a framework
                # that was not actually imported. Bedrock's extra receiver
                # checks (asyncio.run, subprocess.run, etc.) still run below
                # because those are independently useful for bare `.run()`
                # shadowing even when bedrock IS imported.
                if fw not in self.detected_frameworks:
                    continue

                # Bedrock-specific `.run()` false positives (Session 8, kept).
                # Now that the import gate above already requires bedrock to
                # be imported, these extra checks catch the remaining edge
                # cases: bare `run(x)` (not an attribute), and well-known
                # stdlib receivers named `.run()` that live alongside a real
                # bedrock import in the same file.
                if func_name == "run" and fw == "bedrock":
                    if not isinstance(node.func, ast.Attribute):
                        continue
                    receiver = self._get_call_name(node.func.value) if hasattr(node.func, 'value') else ""
                    if receiver in ("asyncio", "subprocess", "os", "unittest", "pytest", "loop"):
                        continue

                # Filter false positives: .compile() must be on a graph-like object, not re.compile()
                if func_name == "compile" and isinstance(node.func, ast.Attribute):
                    receiver = self._get_call_name(node.func.value) if hasattr(node.func, 'value') else ""
                    # Skip re.compile(), pattern.compile(), etc.
                    if receiver in ("re", "pattern", "regex") or not receiver:
                        continue
                    # Only match if receiver looks like a graph/builder variable
                    if not any(kw in receiver.lower() for kw in ("graph", "builder", "workflow", "chain", "supervisor", "app")):
                        continue

                # No self.detected_frameworks.add(fw) here — the gate above
                # already required it to be present. Detection happens in
                # visit_Import / visit_ImportFrom, not in visit_Call.

                is_async = func_name.startswith("a") and func_name not in ("add_node", "add_edge", "add_conditional_edges")
                if is_async:
                    self.has_async = True
                elif category == "invocation":
                    self.has_sync = True

                sev = "integration_point" if category == "compilation" else "info"
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f".{func_name}()",
                    category, fw, detail, sev,
                ))

                # Track integration points
                if category == "compilation":
                    self.integration_points.append(IntegrationPoint(
                        file=self.rel_path, line=node.lineno,
                        current_code="", framework=fw,
                        method=func_name, code_to_add="",
                    ))

        # Copilot Studio Python Bot: if the callable is a class that
        # subclasses ActivityHandler (tracked in visit_ClassDef), the
        # instantiation `bot = MyBot()` is a legitimate integration
        # point — wrap the bot instance with govern().
        if (
            "copilot" in self.detected_frameworks
            and func_name in getattr(self, "_copilot_bot_classes", set())
        ):
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"{func_name}()",
                "compilation", "copilot",
                "ActivityHandler subclass instantiation — add govern() here",
                "integration_point",
            ))
            self.integration_points.append(IntegrationPoint(
                file=self.rel_path, line=node.lineno,
                current_code="", framework="copilot",
                method=func_name, code_to_add="",
            ))

        # Databricks Mosaic: same subclass pattern as Copilot. A class
        # subclassing ChatAgent/ResponsesAgent (tracked in visit_ClassDef)
        # becomes an integration point at its instantiation call
        # `agent = MyAgent()`. This replaces the previous attempt to wrap
        # mlflow.pyfunc.log_model() which produced broken code because
        # mlflow's model methods don't have a sensible LHS to wrap.
        if (
            "databricks" in self.detected_frameworks
            and func_name in getattr(self, "_databricks_agent_classes", set())
        ):
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"{func_name}()",
                "compilation", "databricks",
                "ChatAgent/ResponsesAgent subclass instantiation — add govern() here",
                "integration_point",
            ))
            self.integration_points.append(IntegrationPoint(
                file=self.rel_path, line=node.lineno,
                current_code="", framework="databricks",
                method=func_name, code_to_add="",
            ))

        # Track LangGraph nodes
        if func_name == "add_node" and isinstance(node.func, ast.Attribute):
            if node.args and isinstance(node.args[0], ast.Constant):
                self.node_names.append(str(node.args[0].value))
            if len(node.args) > 1:
                arg = node.args[1]
                if isinstance(arg, ast.Call) and self._get_call_name(arg.func) == "partial":
                    self.has_partial = True

        # Track LangGraph edges: add_edge(source, target)
        if func_name == "add_edge" and isinstance(node.func, ast.Attribute):
            if len(node.args) >= 2:
                src = self._extract_const(node.args[0])
                tgt = self._extract_const(node.args[1])
                if src and tgt:
                    self.edge_list.append({"source": src, "target": tgt, "type": "edge"})

        # Track LangGraph conditional edges: add_conditional_edges(source, path_func, path_map)
        if func_name == "add_conditional_edges" and isinstance(node.func, ast.Attribute):
            src = self._extract_const(node.args[0]) if node.args else None
            if src:
                # path_map can be the 2nd or 3rd arg (depending on whether path_func is given)
                for arg in node.args[1:]:
                    if isinstance(arg, ast.Dict):
                        for val in arg.values:
                            tgt = self._extract_const(val)
                            if tgt:
                                self.edge_list.append({"source": src, "target": tgt, "type": "conditional"})
                # Also check keyword: path_map={...}
                for kw in node.keywords:
                    if kw.arg == "path_map" and isinstance(kw.value, ast.Dict):
                        for val in kw.value.values:
                            tgt = self._extract_const(val)
                            if tgt:
                                self.edge_list.append({"source": src, "target": tgt, "type": "conditional"})

        # Track CrewAI process type and agent list: Crew(agents=[...], process=...)
        if func_name == "Crew":
            for kw in node.keywords:
                if kw.arg == "process":
                    val = self._extract_const(kw.value)
                    if val:
                        self.crew_process = val.lower().replace("process.", "")
                    elif isinstance(kw.value, ast.Attribute):
                        self.crew_process = kw.value.attr.lower()
                if kw.arg == "tasks" and isinstance(kw.value, ast.List):
                    for elt in kw.value.elts:
                        name = self._extract_const(elt)
                        if name and name not in self.node_names:
                            self.node_names.append(name)
                # Multi-agent: extract agents= keyword
                if kw.arg == "agents" and isinstance(kw.value, ast.List):
                    self.multi_agent_type = "crew"
                    for elt in kw.value.elts:
                        name = self._extract_const(elt)
                        if name and name not in self.sub_agent_names:
                            self.sub_agent_names.append(name)
                    if not self.sub_agent_names:
                        # Could not extract names (variable refs), use count
                        self.sub_agent_names = [f"agent_{i}" for i in range(len(kw.value.elts))]

        # Azure AI Agent SDK: create_agent(tools=[...]) — each tool is a sub-capability
        if func_name == "create_agent" and isinstance(node.func, ast.Attribute):
            for kw in node.keywords:
                if kw.arg == "name":
                    name = self._extract_const(kw.value)
                    if name and name not in self.node_names:
                        self.node_names.append(name)

        # Databricks: ChatAgent / ResponsesAgent with sub-agents
        if func_name in ("ChatAgent", "ResponsesAgent"):
            for kw in node.keywords:
                if kw.arg in ("agents", "sub_agents") and isinstance(kw.value, ast.List):
                    for elt in kw.value.elts:
                        name = self._extract_const(elt)
                        if name and name not in self.node_names:
                            self.node_names.append(name)

        # OpenAI Agents SDK: Agent(handoffs=[agent1, agent2])
        if func_name == "Agent":
            for kw in node.keywords:
                if kw.arg == "handoffs" and isinstance(kw.value, ast.List):
                    self.multi_agent_type = self.multi_agent_type or "orchestrator"
                    agent_name = None
                    for kw2 in node.keywords:
                        if kw2.arg == "name":
                            agent_name = self._extract_const(kw2.value)
                    for elt in kw.value.elts:
                        target = self._extract_const(elt)
                        if target and target not in self.sub_agent_names:
                            self.sub_agent_names.append(target)
                        if agent_name and target:
                            self.edge_list.append({"source": agent_name, "target": target, "type": "handoff"})
                if kw.arg == "name":
                    name = self._extract_const(kw.value)
                    if name and name not in self.node_names:
                        self.node_names.append(name)

        # LangGraph Supervisor: create_supervisor(agents=[a1, a2, a3])
        if func_name == "create_supervisor":
            for kw in node.keywords:
                if kw.arg == "agents" and isinstance(kw.value, ast.List):
                    self.multi_agent_type = "supervisor"
                    for elt in kw.value.elts:
                        name = self._extract_const(elt)
                        if name and name not in self.sub_agent_names:
                            self.sub_agent_names.append(name)
                    if not self.sub_agent_names:
                        self.sub_agent_names = [f"agent_{i}" for i in range(len(kw.value.elts))]

        # Copilot Studio / Bot Framework: waterfall dialog steps
        if func_name == "WaterfallDialog" or func_name == "ComponentDialog":
            if node.args:
                name = self._extract_const(node.args[0])
                if name and name not in self.node_names:
                    self.node_names.append(name)
            # Steps define sequential edges
            for kw in node.keywords:
                if kw.arg == "steps" and isinstance(kw.value, ast.List):
                    step_names = []
                    for elt in kw.value.elts:
                        sn = self._extract_const(elt)
                        if sn:
                            step_names.append(sn)
                    for i in range(len(step_names) - 1):
                        self.edge_list.append({"source": step_names[i], "target": step_names[i+1], "type": "sequential"})

        # EvoAgentX: WorkFlowNode(name="X", ...) → extract node
        if func_name == "WorkFlowNode":
            for kw in node.keywords:
                if kw.arg == "name":
                    name = self._extract_const(kw.value)
                    if name and name not in self.node_names:
                        self.node_names.append(name)
            # Also check positional first arg
            if node.args:
                name = self._extract_const(node.args[0])
                if name and name not in self.node_names:
                    self.node_names.append(name)
            self.detected_frameworks.add("evoagentx")

        # EvoAgentX: WorkFlowEdge(source="X", target="Y") → extract edge
        if func_name == "WorkFlowEdge":
            src, tgt = None, None
            for kw in node.keywords:
                if kw.arg == "source":
                    src = self._extract_const(kw.value)
                elif kw.arg == "target":
                    tgt = self._extract_const(kw.value)
            if src and tgt:
                self.edge_list.append({"source": src, "target": tgt, "type": "edge"})

        # EvoAgentX: CustomizeAgent(name="X", ...) → extract agent node
        if func_name == "CustomizeAgent":
            for kw in node.keywords:
                if kw.arg == "name":
                    name = self._extract_const(kw.value)
                    if name and name not in self.node_names:
                        self.node_names.append(name)
            self.detected_frameworks.add("evoagentx")

        # EvoAgentX: WorkFlowGraph(nodes=[...], edges=[...]) → compilation point
        if func_name == "WorkFlowGraph":
            self.detected_frameworks.add("evoagentx")
            self.findings.append(Finding(
                self.rel_path, node.lineno, "WorkFlowGraph(...)",
                "compilation", "evoagentx", "Workflow graph — add govern() here", "integration_point",
            ))
            self.integration_points.append(IntegrationPoint(
                file=self.rel_path, line=node.lineno,
                current_code="", framework="evoagentx",
                method="WorkFlowGraph", code_to_add="",
            ))

        # Track tool definitions
        if func_name in ("ToolNode", "FunctionTool", "CodeInterpreterTool", "FileSearchTool"):
            self.tool_count += 1
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"{func_name}(...)",
                "tool", "detected", f"Tool: {func_name}", "info",
            ))

        # Track StateGraph definition
        if func_name == "StateGraph":
            self.detected_frameworks.add("langgraph")
            self.findings.append(Finding(
                self.rel_path, node.lineno, "StateGraph(...)",
                "definition", "langgraph", "Graph definition", "info",
            ))

        # Track Agent() — could be Strands, CrewAI, or OpenAI
        if func_name == "Agent" and isinstance(node.func, ast.Name):
            # Disambiguated by imports (detected_frameworks set)
            self.findings.append(Finding(
                self.rel_path, node.lineno, "Agent(...)",
                "definition", "detected", "Agent definition", "info",
            ))

        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        # Detect @tool decorator (Strands/CrewAI)
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name) and dec.id == "tool":
                self.tool_count += 1
                self.detected_frameworks.add("bedrock")
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"@tool def {node.name}()",
                    "tool", "bedrock", f"Strands tool: {node.name}", "info",
                ))
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.has_async = True
        # Check for @tool decorator
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name) and dec.id == "tool":
                self.tool_count += 1
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"@tool async def {node.name}()",
                    "tool", "bedrock", f"Async tool: {node.name}", "info",
                ))
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        # Detect Databricks agent classes. Track the subclass name so
        # visit_Call can flag `agent = MyAgent()` as the real integration
        # point (wrapping the class itself would create `MyAgent =
        # govern(MyAgent, …)` which breaks later instantiation).
        if not hasattr(self, "_databricks_agent_classes"):
            self._databricks_agent_classes: Set[str] = set()
        for base in node.bases:
            base_name = self._get_call_name(base)
            if base_name in ("ChatAgent", "ResponsesAgent"):
                self.detected_frameworks.add("databricks")
                self._databricks_agent_classes.add(node.name)
                self.agents.append(AgentInfo(
                    name=node.name, framework="databricks",
                    file=self.rel_path, line=node.lineno,
                    agent_type="endpoint", execution_mode="sync",
                ))
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"class {node.name}({base_name})",
                    "definition", "databricks", f"Databricks agent class", "info",
                ))

        # Detect Copilot Studio / Bot Framework bot classes.
        # These are typically subclasses of ActivityHandler from
        # botbuilder.core. We track the subclass name so that visit_Call
        # can flag the instantiation `bot = MyBot()` as the real
        # integration point (wrapping a class object doesn't help — the
        # bot INSTANCE is the stateful thing that govern() must wrap).
        if not hasattr(self, "_copilot_bot_classes"):
            self._copilot_bot_classes: Set[str] = set()
        for base in node.bases:
            base_name = self._get_call_name(base)
            if base_name in (
                "ActivityHandler",
                "TeamsActivityHandler",
                "DialogBot",
                "DialogAndWelcomeBot",
            ):
                self.detected_frameworks.add("copilot")
                self._copilot_bot_classes.add(node.name)
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"class {node.name}({base_name})",
                    "definition", "copilot", "Bot Framework bot subclass", "info",
                ))

        self.generic_visit(node)

    def _check_import(self, module: str, lineno: int) -> None:
        for fw, imports in FRAMEWORK_IMPORTS.items():
            if any(module.startswith(imp) for imp in imports):
                self.detected_frameworks.add(fw)
                self.findings.append(Finding(
                    self.rel_path, lineno, f"import {module}",
                    "import", fw, f"{fw} import", "info",
                ))

    def _get_call_name(self, node: Any) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ""

    @staticmethod
    def _extract_const(node: Any) -> Optional[str]:
        """Extract string constant from AST node (handles str, Attribute, Name, END)."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None


# ═══════════════════════════════════════════════════════════
# SCANNER
# ═══════════════════════════════════════════════════════════

class UniversalScanner:
    """Scans a project for AI agent patterns across all frameworks."""

    SKIP_DIRS = {
        "venv", ".venv", "node_modules", "__pycache__", ".git",
        "site-packages", ".tox", "dist", "build", ".eggs",
    }

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.integration_points: List[IntegrationPoint] = []
        self.detected_frameworks: Set[str] = set()
        self.py_files = 0
        self.json_files = 0
        self.all_nodes: List[str] = []
        self.all_edges: List[Dict[str, Any]] = []
        self.all_sub_agent_names: List[str] = []
        self.multi_agent_type: Optional[str] = None
        self.crew_process: str = ""
        self.total_tools = 0
        self.has_partial = False
        self.has_async = False
        self.has_sync = False

    def scan(self) -> ScanReport:
        # Scan Python files
        for py_file in sorted(self.root.rglob("*.py")):
            if self._should_skip(py_file):
                continue
            self._scan_python(py_file)
            self.py_files += 1

        # Scan JSON files (Copilot Studio topics)
        for json_file in sorted(self.root.rglob("*.json")):
            if self._should_skip(json_file):
                continue
            self._scan_json(json_file)
            self.json_files += 1

        return self._build_report()

    def _should_skip(self, path: Path) -> bool:
        return any(skip in path.parts for skip in self.SKIP_DIRS)

    def _scan_python(self, path: Path) -> None:
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=str(path))
        except (SyntaxError, UnicodeDecodeError):
            return

        rel_path = str(path.relative_to(self.root)).replace("\\", "/")
        visitor = UniversalVisitor(rel_path)
        visitor.visit(tree)

        self.findings.extend(visitor.findings)
        self.agents.extend(visitor.agents)
        self.detected_frameworks.update(visitor.detected_frameworks)
        self.all_nodes.extend(visitor.node_names)
        self.all_edges.extend(visitor.edge_list)
        self.all_sub_agent_names.extend(visitor.sub_agent_names)
        if visitor.multi_agent_type:
            self.multi_agent_type = visitor.multi_agent_type
        if visitor.crew_process:
            self.crew_process = visitor.crew_process
        self.total_tools += visitor.tool_count
        if visitor.has_partial:
            self.has_partial = True
        if visitor.has_async:
            self.has_async = True
        if visitor.has_sync:
            self.has_sync = True

        # Fill in integration point code lines
        lines = source.splitlines()
        for ip in visitor.integration_points:
            if 0 < ip.line <= len(lines):
                ip.current_code = lines[ip.line - 1].strip()
            ip.code_to_add = self._generate_govern_call(ip.framework, ip.method, ip.current_code)
            self.integration_points.append(ip)

        # ── Developer-provided sentinel comments ──
        # A repo whose framework doesn't match any of the built-in patterns
        # (LangGraph compile, CrewAI Crew(), FastMCP, OpenAI Agents, etc.)
        # can still opt in by marking the integration point explicitly with
        # a ``# acp:inject`` comment on the line immediately before the
        # assignment ACP should wrap. This was the "Option A" fix from the
        # framework-detection-gap discussion: without it, custom / exotic
        # agent frameworks either silently produce zero integration points
        # or get wrapped at the wrong spot.
        #
        # Example:
        #     # acp:inject
        #     compiled = my_custom_orchestrator.build(tools=[...])
        #
        # The sentinel is case-insensitive, ignores trailing text, and
        # scans the file AFTER the framework-specific AST visitor so its
        # results are additive — a LangGraph repo with a sentinel produces
        # both the auto-detected and the sentinel-declared integration
        # points (dedup happens at apply time by file+line).
        for sentinel_ip in self._scan_sentinels(path, source, tree, rel_path, lines):
            self.integration_points.append(sentinel_ip)

    def _scan_sentinels(
        self,
        path: Path,
        source: str,
        tree: ast.AST,
        rel_path: str,
        lines: List[str],
    ) -> List[IntegrationPoint]:
        """Find ``# acp:inject`` markers and turn each into an integration point.

        Algorithm: find the line number of every ``# acp:inject`` comment,
        then walk the AST for the nearest ``Assign`` node whose line is
        after the marker. Use the assignment's line as the integration
        point. This is resilient to indentation, blank lines, and
        docstrings between the marker and the target assignment.
        """
        import re as _re

        # Match `# acp:inject` (and common variants) at the start of the
        # comment, with arbitrary leading whitespace and optional trailing
        # commentary. Deliberately strict on the keyword so we never match
        # unrelated comments like "# not acp:inject-something-else".
        marker_re = _re.compile(r"^\s*#\s*acp:inject\b", _re.IGNORECASE)
        marker_lines: List[int] = []
        for idx, line_text in enumerate(lines, start=1):
            if marker_re.match(line_text):
                marker_lines.append(idx)

        if not marker_lines:
            return []

        # Collect every assignment's lineno for quick "next assignment
        # after marker" lookup. We use the top-level lineno of each
        # ``Assign`` / ``AnnAssign`` so indentation inside nested functions
        # works correctly.
        assign_lines: List[tuple[int, ast.AST]] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                assign_lines.append((node.lineno, node))
        assign_lines.sort(key=lambda pair: pair[0])

        sentinels: List[IntegrationPoint] = []
        for marker_line in marker_lines:
            target_node: ast.AST | None = None
            for a_line, a_node in assign_lines:
                if a_line > marker_line:
                    target_node = a_node
                    target_line = a_line
                    break
            if target_node is None:
                # Sentinel with no assignment after it — surface as an info
                # finding so the developer knows the marker was ignored.
                self.findings.append(Finding(
                    rel_path, marker_line, "# acp:inject",
                    "definition", "custom",
                    "sentinel found but no assignment follows it — remove or move",
                    "warning",
                ))
                continue

            current_code = lines[target_line - 1].strip() if 0 < target_line <= len(lines) else ""
            ip = IntegrationPoint(
                file=rel_path,
                line=target_line,
                current_code=current_code,
                framework="custom",
                method="sentinel",
                code_to_add=self._generate_govern_call("custom", "sentinel", current_code),
                insert_after=True,
            )
            sentinels.append(ip)
            self.findings.append(Finding(
                rel_path, target_line, current_code[:80],
                "compilation", "custom",
                "developer-declared integration point (# acp:inject)",
                "integration_point",
            ))

        return sentinels

    def _scan_json(self, path: Path) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return

        rel_path = str(path.relative_to(self.root)).replace("\\", "/")

        # Detect Copilot Studio topics
        if isinstance(data, dict):
            kind = data.get("kind", "") or data.get("type", "")
            if kind in ("Topic", "Flow") or "Microsoft.Bot" in str(kind):
                self.detected_frameworks.add("copilot")
                self.findings.append(Finding(
                    rel_path, 1, f'kind: "{kind}"',
                    "definition", "copilot", "Copilot Studio component", "info",
                ))

    def _generate_govern_call(self, framework: str, method: str = "", current_code: str = "") -> str:
        """Generate govern() call. Uses {{ACP_BU}}/{{ACP_BUDGET}} placeholders
        that acp_apply.py replaces with actual values at apply time."""
        name = self.root.name
        bu, budget = "{{ACP_BU}}", "{{ACP_BUDGET}}"

        # Helper: extract LHS variable from "VAR = something(...)"
        var = ""
        if current_code and "=" in current_code:
            var = current_code.split("=")[0].strip()

        if framework == "langgraph":
            if method == "create_react_agent":
                v = var or "agent"
                return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'
            elif method == "create_supervisor":
                v = var or "supervisor"
                return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'
            else:
                v = var or "compiled"
                return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "azure":
            if method == "create_agent":
                v = var or "agent"
                return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'
            elif method == "create_and_process_run":
                v = var or "run"
                return f'from acp import govern\n# ACP: Govern the agent run\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'
            return f'from acp import govern\nagent = govern(agent, "{name}", bu="{bu}", budget={budget})'

        elif framework == "bedrock":
            v = var or "agent"
            return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "databricks":
            v = var or "model"
            if method == "load_model":
                return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'
            elif method == "save_model":
                return f'from acp import govern\n# ACP: Wrap model with 36 active governance controls before saving\nmodel = govern(model, "{name}", bu="{bu}", budget={budget})'
            return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "crewai":
            # Session 10: extract LHS from `crew = Crew(...)` so the
            # wrap uses the client's actual variable name (was hardcoded
            # "crew" previously, which generated broken code for any
            # client whose Crew instance is named differently).
            v = var or "crew"
            return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "copilot":
            v = var or "bot"
            return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "mcp":
            # Session 10: extract LHS from `server = FastMCP(...)` /
            # `mcp = FastMCP(...)`. Was hardcoded "result" previously,
            # which was wrong: nothing in a real MCP client is named
            # `result`, and "result = govern(result, ...)" produced
            # NameError on import.
            v = var or "mcp"
            return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "openai_agents":
            # Session 10 new entry — OpenAI Agents SDK Agent class
            # instantiation uses whatever LHS the client chose.
            v = var or "agent"
            return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "a2a":
            v = var or "task"
            return f'from acp import govern\n# ACP: Govern A2A task dispatch\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        elif framework == "evoagentx":
            v = var or "workflow"
            return f'from acp import govern\n# ACP: Govern EvoAgentX workflow with 36 active controls\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

        # Generic fallback
        v = var or "agent"
        return f'from acp import govern\n{v} = govern({v}, "{name}", bu="{bu}", budget={budget})'

    def _build_report(self) -> ScanReport:
        frameworks = sorted(self.detected_frameworks)
        # Determine primary framework (most findings wins)
        fw_counts = {}
        for f in self.findings:
            if f.framework in FRAMEWORK_IMPORTS:
                fw_counts[f.framework] = fw_counts.get(f.framework, 0) + 1
        primary = max(fw_counts, key=fw_counts.get) if fw_counts else "unknown"

        # Execution mode
        if self.has_async and self.has_sync:
            exec_mode = "both"
        elif self.has_async:
            exec_mode = "async"
        elif self.has_sync:
            exec_mode = "sync"
        else:
            exec_mode = "unknown"

        # Wrapping strategy
        if primary == "langgraph":
            if self.total_tools > 0:
                strategy = "tool_node_func"
            elif self.has_async:
                strategy = "pregel_node_ainvoke"
            else:
                strategy = "pregel_node_invoke"
        elif primary in ("crewai", "bedrock"):
            strategy = "tool_func_wrapper"
        elif primary == "azure":
            strategy = "function_tool_wrapper"
        elif primary == "databricks":
            strategy = "mlflow_model_wrapper"
        elif primary == "openai_agents":
            strategy = "on_invoke_tool_async"
        else:
            strategy = "generic_tool_scan"

        node_count = len(self.all_nodes)

        # Deduplicate edges and build workflow topology
        seen_edges: set = set()
        unique_edges: List[Dict[str, Any]] = []
        for e in self.all_edges:
            key = (e["source"], e["target"], e["type"])
            if key not in seen_edges:
                seen_edges.add(key)
                unique_edges.append(e)

        # For CrewAI sequential: infer chain edges from node order
        if self.crew_process == "sequential" and self.all_nodes and not unique_edges:
            for i in range(len(self.all_nodes) - 1):
                unique_edges.append({
                    "source": self.all_nodes[i],
                    "target": self.all_nodes[i + 1],
                    "type": "sequential",
                })

        # Multi-agent detection: from visitor data + integration point count
        all_sub_agents = list(dict.fromkeys(self.all_sub_agent_names))
        multi_type = self.multi_agent_type
        # Heuristic: if multiple compilation-point integration points exist,
        # it's likely multi-agent even without explicit agents= keyword
        compilation_ips = [ip for ip in self.integration_points if ip.insert_after]
        if not multi_type and len(compilation_ips) > 2:
            multi_type = "orchestrator"
            if not all_sub_agents:
                all_sub_agents = [f"agent_{i}" for i in range(len(compilation_ips))]
        multi_agent = {
            "detected": multi_type is not None,
            "type": multi_type,
            "sub_agent_count": len(all_sub_agents),
            "sub_agent_names": all_sub_agents,
        }

        return ScanReport(
            scan_time=datetime.now(timezone.utc).isoformat(),
            project_root=str(self.root),
            python_files_scanned=self.py_files,
            json_files_scanned=self.json_files,
            frameworks_detected=frameworks,
            primary_framework=primary,
            agents=[asdict(a) for a in self.agents],
            integration_points=[asdict(ip) for ip in self.integration_points],
            findings=[asdict(f) for f in self.findings],
            sdk_requirements={
                "primary_framework": primary,
                "wrapping_strategy": strategy,
                "needs_async_wrapper": self.has_async,
                "needs_partial_support": self.has_partial,
                "node_count": node_count,
                "tool_count": self.total_tools,
                "execution_mode": exec_mode,
                "supported": primary in FRAMEWORK_IMPORTS,
                "unsupported_patterns": [] if primary in FRAMEWORK_IMPORTS else [
                    f"Unknown framework detected — send report to ACP team",
                ],
            },
            recommended_config={
                "agent_name": self.root.name,
                "budget": 3.0,
                "max_iterations": max(node_count + 6, 15),
                "tier": "TIER_2",
            },
            workflow_edges=unique_edges,
            workflow_nodes=list(dict.fromkeys(self.all_nodes)),
            multi_agent=multi_agent,
        )


# ═══════════════════════════════════════════════════════════
# OUTPUT
# ═══════════════════════════════════════════════════════════

FRAMEWORK_LABELS = {
    "langgraph": "LangGraph",
    "azure": "Azure AI Foundry",
    "bedrock": "AWS Bedrock / Strands",
    "databricks": "Databricks Mosaic AI",
    "copilot": "Microsoft Copilot Studio",
    "crewai": "CrewAI",
    "openai_agents": "OpenAI Agents SDK",
    "mcp": "MCP (Model Context Protocol)",
    "a2a": "A2A (Agent-to-Agent)",
    "evoagentx": "EvoAgentX",
    "microsoft_agent_framework": "Microsoft Agent Framework",
    "bedrock_agentcore": "AWS Bedrock AgentCore",
}


def print_report(report: ScanReport) -> None:
    """Print human-readable report."""
    fws = [FRAMEWORK_LABELS.get(f, f) for f in report.frameworks_detected]
    primary = FRAMEWORK_LABELS.get(report.primary_framework, report.primary_framework)
    reqs = report.sdk_requirements
    nodes = reqs.get("node_count", 0)
    tools = reqs.get("tool_count", 0)

    print()
    print("=" * 64)
    print("   ACP Universal Agent Scanner")
    print("   onecontrol.ai")
    print("=" * 64)
    print()
    print(f"   Project:     {report.project_root}")
    print(f"   Scanned:     {report.python_files_scanned} Python + {report.json_files_scanned} JSON files")
    print(f"   Frameworks:  {', '.join(fws) if fws else 'None detected'}")
    print(f"   Primary:     {primary}")
    print(f"   Execution:   {reqs.get('execution_mode', 'unknown')}")
    if nodes:
        print(f"   Nodes:       {nodes}")
    if tools:
        print(f"   Tools:       {tools}")
    multi = report.multi_agent
    if multi.get("detected"):
        print(f"   Multi-Agent: YES ({multi['type']}) — {multi['sub_agent_count']} sub-agents")
        if multi.get("sub_agent_names"):
            print(f"   Sub-Agents:  {', '.join(multi['sub_agent_names'][:10])}")
    print()

    # Integration points
    if report.integration_points:
        print("   INTEGRATION POINTS:")
        for i, ip in enumerate(report.integration_points, 1):
            fw_label = FRAMEWORK_LABELS.get(ip["framework"], ip["framework"])
            print(f"   [{i}] {fw_label}")
            print(f"   " + "-" * 52)
            print(f"   | File: {ip['file']}")
            print(f"   | Line: {ip['line']}")
            print(f"   | Code: {ip['current_code']}")
            print(f"   |")
            for code_line in ip["code_to_add"].splitlines():
                print(f"   |   {code_line}")
            print(f"   " + "-" * 52)
            print()
    else:
        print("   WARNING: No integration point found automatically.")
        print("   → Manual review needed — contact ACP team with this report.")
        print()

    # Findings summary
    print("   FINDINGS:")
    cats = {}
    for f in report.findings:
        cats.setdefault(f["category"], []).append(f)

    if "definition" in cats:
        print(f"   [OK] {len(cats['definition'])} definition(s) found")
    if "compilation" in cats:
        print(f"   [OK] {len(cats['compilation'])} compilation point(s)")
    if "invocation" in cats:
        inv_list = cats["invocation"]
        async_inv = [i for i in inv_list if "Async" in i["detail"]]
        sync_inv = [i for i in inv_list if "Sync" in i["detail"]]
        if async_inv:
            print(f"   [OK] {len(async_inv)} async invocation(s)")
        if sync_inv:
            print(f"   [OK] {len(sync_inv)} sync invocation(s)")
    if "tool" in cats:
        print(f"   [OK] {len(cats['tool'])} tool definition(s)")

    # Warnings
    if reqs.get("needs_partial_support"):
        print(f"   [!!] functools.partial used — ACP handles this")
    if not reqs.get("supported"):
        print(f"   [!!] Unknown framework — new adapter may be needed")

    # LangGraph-specific nodes
    nodes_list = [f for f in report.findings if f["pattern"] == "StateGraph(...)"]
    cond_edges = [f for f in report.findings if ".add_conditional_edges()" in f["pattern"]]
    if nodes and report.primary_framework == "langgraph":
        print(f"   [OK] {nodes} LangGraph nodes")
    if cond_edges:
        print(f"   [OK] {len(cond_edges)} conditional edge(s)")

    # Controls
    print()
    print("   CONTROLS THAT WILL ACTIVATE (36 active):")
    print(f"   Q1  Loop Guard ........... max_iterations={reqs.get('node_count', 15) + 6}")
    print(f"   Q8  Data Security ........ PII/credential scanning")
    print(f"   Q11 Cost ................. ${report.recommended_config.get('budget', 3.0):.2f} budget")
    print(f"   Q18 Multi-Tenancy ........ BU isolation")
    print(f"   ... +20 more controls")

    print()
    if report.integration_points:
        print(f"   ESTIMATED EFFORT: 1 line of code + 2 env vars per agent")
    else:
        print(f"   ESTIMATED EFFORT: Manual review needed")
    print(f"   WRAPPING STRATEGY: {reqs.get('wrapping_strategy', 'auto')}")
    print("=" * 64)
    print()


def diff_reports(current: ScanReport, prev_path: str) -> None:
    """Compare against previous scan."""
    with open(prev_path) as f:
        prev = json.load(f)

    prev_fws = set(prev.get("frameworks_detected", []))
    curr_fws = set(current.frameworks_detected)
    new_fws = curr_fws - prev_fws

    prev_agents = {a.get("name", "") for a in prev.get("agents", [])}
    curr_agents = {a["name"] for a in current.agents}

    prev_ips = len(prev.get("integration_points", []))
    curr_ips = len(current.integration_points)

    print("   DIFF vs previous scan:")
    print(f"   Frameworks: {sorted(prev_fws)} -> {sorted(curr_fws)}")
    if new_fws:
        print(f"   NEW frameworks: {', '.join(sorted(new_fws))}")
    print(f"   Integration points: {prev_ips} -> {curr_ips}")
    print(f"   Findings: {len(prev.get('findings', []))} -> {len(current.findings)}")
    print()


# ═══════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════

def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)

    project_path = sys.argv[1]
    output_file = None
    diff_file = None
    with_skills = False

    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "-o" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--diff" and i + 1 < len(sys.argv):
            diff_file = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--skills":
            with_skills = True
            i += 1
        else:
            i += 1

    if not os.path.isdir(project_path):
        print(f"Error: {project_path} is not a directory")
        sys.exit(1)

    scanner = UniversalScanner(project_path)
    report = scanner.scan()

    print_report(report)

    if with_skills:
        from scanners.scan_skills import report_dict, scan_skills
        scans = scan_skills(project_path, root_is_skill=False)
        report.skills = report_dict(project_path, scans)
        sm = report.skills["summary"]
        print(f"   Agent skills: {sm['skills']} found — {sm['safe']} safe, {sm['caution']} caution, "
              f"{sm['do_not_install']} do-not-install, {sm['unscanned']} not scanned")
        print()

    if diff_file and os.path.exists(diff_file):
        diff_reports(report, diff_file)

    if output_file:
        with open(output_file, "w") as f:
            json.dump(asdict(report), f, indent=2, default=str)
        print(f"   Report saved to: {output_file}")
        print()


if __name__ == "__main__":
    main()
