#!/usr/bin/env python3
"""ACP Integration Scanner — Azure AI Foundry / Azure AI Agent

Scans a Python project for Azure AI Agent, Azure AI Foundry, and Azure OpenAI
patterns and generates a report showing exactly where to integrate ACP governance.

Usage:
    python scan_azure_agent.py /path/to/project
    python scan_azure_agent.py /path/to/project -o scan_report.json
    python scan_azure_agent.py /path/to/project --diff previous_report.json

Requirements: Python 3.8+ (stdlib only — zero external dependencies)
Output: JSON report with no source code (only metadata: file paths, line numbers, patterns)

Copyright (c) 2026 ACP Governance Platform — onecontrol.ai
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class Finding:
    file: str
    line: int
    pattern: str
    category: str  # import | definition | invocation | tool | polling
    detail: str
    severity: str  # integration_point | info | warning


@dataclass
class IntegrationPoint:
    file: str
    line: int
    current_code: str
    insert_after: bool = True
    govern_call: str = ""


@dataclass
class AgentInfo:
    name: str
    file: str
    line: int
    agent_type: str  # ai_agent | azure_openai | project_client


@dataclass
class ToolInfo:
    name: str
    file: str
    line: int
    tool_type: str  # function_tool | code_interpreter | file_search


@dataclass
class PollingLoop:
    file: str
    line: int
    status_field: str
    is_async: bool


@dataclass
class ScanReport:
    framework: str = "azure_ai_agent"
    framework_version: str = ""
    project_root: str = ""
    scan_time: str = ""
    execution_mode: str = ""  # sync | async | both
    python_files_scanned: int = 0
    integration_point: Optional[Dict[str, Any]] = None
    agents: List[Dict[str, Any]] = field(default_factory=list)
    tools: List[Dict[str, Any]] = field(default_factory=list)
    polling_loops: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    sdk_requirements: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Dict[str, Any] = field(default_factory=dict)


# -- AST Visitor --

class AzureAgentVisitor(ast.NodeVisitor):
    """Walks Python AST to detect Azure AI Agent and Azure OpenAI patterns."""

    AZURE_IMPORTS = {
        "azure.ai.projects", "azure.ai.agents", "azure.identity",
        "azure.ai.inference", "openai",
    }

    TOOL_CLASSES = {
        "FunctionTool": "function_tool",
        "CodeInterpreterTool": "code_interpreter",
        "FileSearchTool": "file_search",
    }

    def __init__(self, filepath: str, rel_path: str):
        self.filepath = filepath
        self.rel_path = rel_path
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.tools: List[ToolInfo] = []
        self.polling_loops: List[PollingLoop] = []
        self.has_azure_import = False
        self.has_project_client = False
        self.has_create_agent = False
        self.create_agent_line = 0
        self.create_agent_code = ""
        self.has_azure_openai = False
        self.has_run_polling = False
        self.has_async = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name and any(alias.name.startswith(m) for m in self.AZURE_IMPORTS):
                self.has_azure_import = True
                if alias.name == "openai":
                    pass  # handled in visit_Call for AzureOpenAI
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", "Azure AI import detected", "info",
                ))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        if any(module.startswith(m) for m in self.AZURE_IMPORTS):
            self.has_azure_import = True
            names = [a.name for a in (node.names or [])]
            if "AIProjectClient" in names:
                self.has_project_client = True
            if "AzureOpenAI" in names:
                self.has_azure_openai = True
            for name in names:
                if name in self.TOOL_CLASSES:
                    self.tools.append(ToolInfo(
                        name, self.rel_path, node.lineno, self.TOOL_CLASSES[name],
                    ))
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "Azure AI import", "info",
            ))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func_name = self._get_call_name(node.func)
        full_name = self._get_dotted_name(node.func)

        # Detect AIProjectClient(...)
        if func_name == "AIProjectClient":
            self.has_project_client = True
            self.agents.append(AgentInfo(
                "project_client", self.rel_path, node.lineno, "project_client",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "AIProjectClient(...)",
                "definition", "Azure AI Project client instantiation", "info",
            ))

        # Detect AzureOpenAI(...)
        if func_name == "AzureOpenAI" or full_name == "openai.AzureOpenAI":
            self.has_azure_openai = True
            self.agents.append(AgentInfo(
                "azure_openai", self.rel_path, node.lineno, "azure_openai",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "AzureOpenAI(...)",
                "definition", "Azure OpenAI client instantiation", "info",
            ))

        # Detect client.agents.create_agent(...)
        if func_name == "create_agent":
            self.has_create_agent = True
            self.create_agent_line = node.lineno
            self.create_agent_code = f"line {node.lineno}"
            self.agents.append(AgentInfo(
                "ai_agent", self.rel_path, node.lineno, "ai_agent",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "create_agent(...)",
                "definition",
                "INTEGRATION POINT: Wrap agent client with govern()",
                "integration_point",
            ))

        # Detect client.agents.create_thread(...)
        if func_name == "create_thread":
            self.findings.append(Finding(
                self.rel_path, node.lineno, "create_thread(...)",
                "invocation", "Thread creation for agent conversation", "info",
            ))

        # Detect client.agents.create_run(...)
        if func_name == "create_run":
            self.findings.append(Finding(
                self.rel_path, node.lineno, "create_run(...)",
                "invocation", "Agent run creation", "info",
            ))

        # Detect tool instantiations: FunctionTool, CodeInterpreterTool, FileSearchTool
        if func_name in self.TOOL_CLASSES:
            tool_type = self.TOOL_CLASSES[func_name]
            self.tools.append(ToolInfo(
                func_name, self.rel_path, node.lineno, tool_type,
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"{func_name}(...)",
                "tool", f"Azure AI {tool_type} tool detected", "info",
            ))

        # Detect async patterns
        if func_name in ("create_agent_async", "create_run_async", "arun"):
            self.has_async = True

        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        """Detect run.status polling loops."""
        source_fragment = ast.dump(node.test)
        if "status" in source_fragment.lower():
            self.has_run_polling = True
            self.polling_loops.append(PollingLoop(
                self.rel_path, node.lineno, "run.status", False,
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "while run.status ...",
                "polling", "Run status polling loop detected", "warning",
            ))
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.has_async = True
        self.generic_visit(node)

    def _get_call_name(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ""

    def _get_dotted_name(self, node: ast.expr) -> str:
        parts: List[str] = []
        current = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if isinstance(current, ast.Name):
            parts.append(current.id)
        return ".".join(reversed(parts))


# -- Scanner --

class AzureAgentScanner:
    """Scans a project directory for Azure AI Agent patterns."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.tools: List[ToolInfo] = []
        self.polling_loops: List[PollingLoop] = []
        self.integration_point: Optional[IntegrationPoint] = None
        self.has_azure_openai = False
        self.has_run_polling = False
        self.files_scanned = 0

    def scan(self) -> ScanReport:
        for py_file in sorted(self.root.rglob("*.py")):
            parts = py_file.parts
            if any(skip in parts for skip in (
                "venv", ".venv", "node_modules", "__pycache__",
                ".git", "site-packages", ".tox", "dist", "build",
            )):
                continue
            self._scan_file(py_file)
            self.files_scanned += 1

        return self._build_report()

    def _scan_file(self, path: Path) -> None:
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=str(path))
        except (SyntaxError, UnicodeDecodeError):
            return

        rel_path = str(path.relative_to(self.root)).replace("\\", "/")
        visitor = AzureAgentVisitor(str(path), rel_path)
        visitor.visit(tree)

        self.findings.extend(visitor.findings)
        self.agents.extend(visitor.agents)
        self.tools.extend(visitor.tools)
        self.polling_loops.extend(visitor.polling_loops)

        if visitor.has_azure_openai:
            self.has_azure_openai = True
        if visitor.has_run_polling:
            self.has_run_polling = True

        # Integration point: prefer create_agent call
        if visitor.has_create_agent and (
            self.integration_point is None
            or len(visitor.agents) > 0
        ):
            lines = source.splitlines()
            code_line = ""
            if 0 < visitor.create_agent_line <= len(lines):
                code_line = lines[visitor.create_agent_line - 1].strip()

            self.integration_point = IntegrationPoint(
                file=rel_path,
                line=visitor.create_agent_line,
                current_code=code_line,
                insert_after=True,
                govern_call='from acp import govern\nclient = govern(client, "agent-name", bu="your-bu", budget=3.0)',
            )

    def _build_report(self) -> ScanReport:
        has_async = any(p.is_async for p in self.polling_loops) or \
                    any(f.detail and "async" in f.detail.lower() for f in self.findings)
        has_sync = not has_async or len(self.polling_loops) > 0
        if has_async and has_sync:
            exec_mode = "both"
        elif has_async:
            exec_mode = "async"
        elif has_sync:
            exec_mode = "sync"
        else:
            exec_mode = "unknown"

        if self.has_azure_openai and not self.agents:
            strategy = "azure_openai_client_wrap"
        elif self.tools:
            strategy = "agent_tool_wrap"
        else:
            strategy = "agent_client_wrap"

        agent_count = len(self.agents)
        tool_count = len(self.tools)

        report = ScanReport(
            framework="azure_ai_agent",
            framework_version="detected" if self.findings else "not_found",
            project_root=str(self.root),
            scan_time=datetime.utcnow().isoformat(),
            execution_mode=exec_mode,
            python_files_scanned=self.files_scanned,
            integration_point=asdict(self.integration_point) if self.integration_point else None,
            agents=[asdict(a) for a in self.agents],
            tools=[asdict(t) for t in self.tools],
            polling_loops=[asdict(p) for p in self.polling_loops],
            findings=[asdict(f) for f in self.findings],
            sdk_requirements={
                "wrapping_strategy": strategy,
                "needs_async_wrapper": has_async,
                "has_azure_openai": self.has_azure_openai,
                "has_run_polling": self.has_run_polling,
                "agent_count": agent_count,
                "tool_count": tool_count,
            },
            recommended_config={
                "agent_name": self.root.name,
                "budget": 3.0,
                "max_iterations": max(agent_count + tool_count + 6, 15),
                "tier": "TIER_2",
            },
        )
        return report


# -- Output --

def print_report(report: ScanReport) -> None:
    """Print a human-readable report to stdout."""
    agent_count = len(report.agents)
    tool_count = len(report.tools)
    ip = report.integration_point

    print()
    print("=" * 60)
    print("  ACP Integration Scanner - Azure AI Agent")
    print("  onecontrol.ai")
    print("=" * 60)
    print()
    print(f"  Project:    {report.project_root}")
    print(f"  Framework:  Azure AI Foundry / Agent ({report.framework_version})")
    print(f"  Files:      {report.python_files_scanned} Python files scanned")
    print(f"  Agents:     {agent_count}")
    print(f"  Tools:      {tool_count}")
    print(f"  Execution:  {report.execution_mode}")
    print()

    if ip:
        print("  INTEGRATION POINT:")
        print("  " + "-" * 50)
        print(f"  | File: {ip['file']}")
        print(f"  | Line: {ip['line']}")
        print(f"  | Code: {ip['current_code']}")
        print(f"  |")
        print(f"  | Add AFTER line {ip['line']}:")
        print(f"  |   from acp import govern")
        print(f"  |   client = govern(client,")
        print(f'  |     "{report.recommended_config.get("agent_name", "my-agent")}",')
        print(f'  |     bu="your-bu", budget={report.recommended_config.get("budget", 3.0)})')
        print("  " + "-" * 50)
    else:
        print("  WARNING: No create_agent() found. Manual integration needed.")

    print()
    print("  FINDINGS:")

    # Agents
    if report.agents:
        types = [a["agent_type"] for a in report.agents]
        print(f"  [OK] {agent_count} agent(s): {', '.join(types[:8])}")

    # Tools
    if report.tools:
        names = [t["name"] for t in report.tools]
        print(f"  [OK] {tool_count} tool(s): {', '.join(names[:8])}")

    # Polling loops
    if report.polling_loops:
        print(f"  [!!] {len(report.polling_loops)} run-status polling loop(s) detected")
        print(f"       -> ACP monitors loop iterations for cost control")

    # Azure OpenAI
    reqs = report.sdk_requirements
    if reqs.get("has_azure_openai"):
        print(f"  [OK] Azure OpenAI client detected")
        print(f"       -> govern() wraps the client for token tracking")

    # Controls
    print()
    print("  CONTROLS THAT WILL ACTIVATE (24 total):")
    max_iter = reqs.get("agent_count", 0) + reqs.get("tool_count", 0) + 6
    print(f"  Q1  Loop Guard .......... max_iterations={max(max_iter, 15)}")
    print(f"  Q8  Data Security ....... PII/credential scanning")
    print(f"  Q11 Cost ................ ${report.recommended_config.get('budget', 3.0):.2f} budget")
    print(f"  Q18 Multi-Tenancy ....... BU isolation")
    print(f"  ... +20 more controls")

    print()
    effort = "1 line of code + 2 env vars"
    if not ip:
        effort = "Manual — no create_agent() found"
    print(f"  ESTIMATED EFFORT: {effort}")
    print("=" * 60)
    print()


def diff_reports(current: ScanReport, previous_path: str) -> None:
    """Compare current scan with a previous report."""
    with open(previous_path) as f:
        prev = json.load(f)

    prev_agents = {a["agent_type"] for a in prev.get("agents", [])}
    curr_agents = {a["agent_type"] for a in current.agents}
    new_agents = curr_agents - prev_agents
    removed_agents = prev_agents - curr_agents

    print("\n  DIFF vs previous scan:")
    print(f"  Agents: {len(prev_agents)} -> {len(curr_agents)}")
    if new_agents:
        print(f"  NEW agent types: {', '.join(sorted(new_agents))}")
    if removed_agents:
        print(f"  REMOVED agent types: {', '.join(sorted(removed_agents))}")

    prev_tools = {t["name"] for t in prev.get("tools", [])}
    curr_tools = {t["name"] for t in current.tools}
    if curr_tools != prev_tools:
        print(f"  Tool changes detected")
    else:
        print(f"  No tool changes")
    print()


# -- Main --

def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)

    project_path = sys.argv[1]
    output_file = None
    diff_file = None

    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "-o" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--diff" and i + 1 < len(sys.argv):
            diff_file = sys.argv[i + 1]
            i += 2
        else:
            i += 1

    if not os.path.isdir(project_path):
        print(f"Error: {project_path} is not a directory")
        sys.exit(1)

    scanner = AzureAgentScanner(project_path)
    report = scanner.scan()

    # Print human-readable report
    print_report(report)

    # Show diff if requested
    if diff_file and os.path.exists(diff_file):
        diff_reports(report, diff_file)

    # Save JSON report
    if output_file:
        report_dict = asdict(report)
        with open(output_file, "w") as f:
            json.dump(report_dict, f, indent=2)
        print(f"  Report saved to: {output_file}")
        print()


if __name__ == "__main__":
    main()
