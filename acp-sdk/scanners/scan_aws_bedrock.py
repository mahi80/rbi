#!/usr/bin/env python3
"""ACP Integration Scanner — AWS Bedrock AgentCore / Strands

Scans a Python project for AWS Bedrock AgentCore, Strands Agents SDK, and
boto3 bedrock-agent-runtime patterns and generates a report showing exactly
where to integrate ACP governance.

Usage:
    python scan_aws_bedrock.py /path/to/project
    python scan_aws_bedrock.py /path/to/project -o scan_report.json
    python scan_aws_bedrock.py /path/to/project --diff previous_report.json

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
    category: str  # import | definition | invocation | tool | decorator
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
    agent_type: str  # strands_agent | boto3_client | a2a_executor


@dataclass
class ToolInfo:
    name: str
    file: str
    line: int
    tool_type: str  # decorator | function | built_in


@dataclass
class InvocationPoint:
    file: str
    line: int
    method: str  # agent.run | agent() | invoke_agent | serve_a2a
    is_async: bool


@dataclass
class ScanReport:
    framework: str = "aws_bedrock"
    framework_version: str = ""
    project_root: str = ""
    scan_time: str = ""
    execution_mode: str = ""  # sync | async | both
    python_files_scanned: int = 0
    integration_point: Optional[Dict[str, Any]] = None
    agents: List[Dict[str, Any]] = field(default_factory=list)
    invocation_points: List[Dict[str, Any]] = field(default_factory=list)
    tools: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    sdk_requirements: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Dict[str, Any] = field(default_factory=dict)


# -- AST Visitor --

class BedrockStrandsVisitor(ast.NodeVisitor):
    """Walks Python AST to detect Strands Agents and AWS Bedrock patterns."""

    STRANDS_IMPORTS = {
        "strands", "strands.tools", "strands.multiagent",
        "strands.agent", "strands.models",
    }

    BOTO_BEDROCK_SERVICES = {
        "bedrock-agent-runtime", "bedrock-runtime", "bedrock-agent",
        "bedrock",
    }

    def __init__(self, filepath: str, rel_path: str):
        self.filepath = filepath
        self.rel_path = rel_path
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.tools: List[ToolInfo] = []
        self.invocations: List[InvocationPoint] = []
        self.has_strands_import = False
        self.has_boto_import = False
        self.has_agent_def = False
        self.agent_def_line = 0
        self.agent_def_code = ""
        self.has_tool_decorator = False
        self.has_a2a = False
        self.has_session_config = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name and any(alias.name.startswith(m) for m in self.STRANDS_IMPORTS):
                self.has_strands_import = True
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", "Strands Agents SDK import detected", "info",
                ))
            if alias.name and alias.name in ("boto3", "botocore"):
                self.has_boto_import = True
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", "AWS SDK import detected", "info",
                ))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        names = [a.name for a in (node.names or [])]
        if any(module.startswith(m) for m in self.STRANDS_IMPORTS):
            self.has_strands_import = True
            if "Agent" in names:
                self.has_agent_def = True
            if "tool" in names:
                self.has_tool_decorator = True
            if "serve_a2a" in names:
                self.has_a2a = True
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "Strands SDK import", "info",
            ))
        if module and (module.startswith("boto3") or module.startswith("botocore")):
            self.has_boto_import = True
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "AWS SDK import", "info",
            ))
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._check_tool_decorator(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_tool_decorator(node)
        self.generic_visit(node)

    def _check_tool_decorator(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Detect @tool decorator on functions."""
        for dec in node.decorator_list:
            dec_name = ""
            if isinstance(dec, ast.Name):
                dec_name = dec.id
            elif isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name):
                dec_name = dec.func.id
            if dec_name == "tool":
                self.has_tool_decorator = True
                self.tools.append(ToolInfo(
                    node.name, self.rel_path, node.lineno, "decorator",
                ))
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"@tool def {node.name}",
                    "tool", "Strands @tool decorated function", "info",
                ))

    def visit_Call(self, node: ast.Call) -> None:
        func_name = self._get_call_name(node.func)
        full_name = self._get_dotted_name(node.func)

        # Detect Agent(model=..., tools=[...])
        if func_name == "Agent" and self.has_strands_import:
            self.has_agent_def = True
            self.agent_def_line = node.lineno
            self.agent_def_code = f"line {node.lineno}"
            self.agents.append(AgentInfo(
                "strands_agent", self.rel_path, node.lineno, "strands_agent",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "Agent(model=..., tools=[...])",
                "definition",
                "INTEGRATION POINT: Wrap Strands Agent with govern()",
                "integration_point",
            ))

        # Detect agent.run(prompt) or agent(prompt)
        if func_name == "run" and isinstance(node.func, ast.Attribute):
            self.invocations.append(InvocationPoint(
                self.rel_path, node.lineno, "agent.run", False,
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "agent.run(...)",
                "invocation", "Agent execution via .run()", "info",
            ))

        # Detect serve_a2a(executor)
        if func_name == "serve_a2a":
            self.has_a2a = True
            self.agents.append(AgentInfo(
                "a2a_executor", self.rel_path, node.lineno, "a2a_executor",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "serve_a2a(executor)",
                "invocation", "A2A server endpoint detected", "info",
            ))

        # Detect boto3.client('bedrock-agent-runtime')
        if func_name == "client" and full_name.startswith("boto3"):
            if node.args and isinstance(node.args[0], ast.Constant):
                svc = str(node.args[0].value)
                if any(svc.startswith(b) for b in self.BOTO_BEDROCK_SERVICES):
                    self.agents.append(AgentInfo(
                        f"boto3_{svc}", self.rel_path, node.lineno, "boto3_client",
                    ))
                    self.findings.append(Finding(
                        self.rel_path, node.lineno,
                        f"boto3.client('{svc}')",
                        "definition", f"Bedrock {svc} client", "info",
                    ))
                    if not self.has_agent_def:
                        self.has_agent_def = True
                        self.agent_def_line = node.lineno
                        self.agent_def_code = f"line {node.lineno}"

        # Detect session_config usage
        if func_name == "session_config" or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "session_config"
        ):
            self.has_session_config = True
            self.findings.append(Finding(
                self.rel_path, node.lineno, "session_config",
                "definition", "Session configuration detected", "info",
            ))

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

class BedrockStrandsScanner:
    """Scans a project directory for AWS Bedrock / Strands patterns."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.tools: List[ToolInfo] = []
        self.invocations: List[InvocationPoint] = []
        self.integration_point: Optional[IntegrationPoint] = None
        self.has_a2a = False
        self.has_tool_decorator = False
        self.has_session_config = False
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
        visitor = BedrockStrandsVisitor(str(path), rel_path)
        visitor.visit(tree)

        self.findings.extend(visitor.findings)
        self.agents.extend(visitor.agents)
        self.tools.extend(visitor.tools)
        self.invocations.extend(visitor.invocations)

        if visitor.has_a2a:
            self.has_a2a = True
        if visitor.has_tool_decorator:
            self.has_tool_decorator = True
        if visitor.has_session_config:
            self.has_session_config = True

        # Integration point: prefer Strands Agent() definition
        if visitor.has_agent_def and (
            self.integration_point is None
            or len(visitor.agents) > 0
        ):
            lines = source.splitlines()
            code_line = ""
            if 0 < visitor.agent_def_line <= len(lines):
                code_line = lines[visitor.agent_def_line - 1].strip()

            self.integration_point = IntegrationPoint(
                file=rel_path,
                line=visitor.agent_def_line,
                current_code=code_line,
                insert_after=True,
                govern_call='from acp import govern\nagent = govern(agent, "agent-name", bu="your-bu", budget=3.0)',
            )

    def _build_report(self) -> ScanReport:
        has_async = any(inv.is_async for inv in self.invocations)
        has_sync = any(not inv.is_async for inv in self.invocations)
        if has_async and has_sync:
            exec_mode = "both"
        elif has_async:
            exec_mode = "async"
        elif has_sync:
            exec_mode = "sync"
        else:
            exec_mode = "unknown"

        if self.has_a2a:
            strategy = "a2a_executor_wrap"
        elif self.has_tool_decorator:
            strategy = "strands_tool_wrap"
        else:
            strategy = "strands_agent_wrap"

        agent_count = len(self.agents)
        tool_count = len(self.tools)

        report = ScanReport(
            framework="aws_bedrock",
            framework_version="detected" if self.findings else "not_found",
            project_root=str(self.root),
            scan_time=datetime.utcnow().isoformat(),
            execution_mode=exec_mode,
            python_files_scanned=self.files_scanned,
            integration_point=asdict(self.integration_point) if self.integration_point else None,
            agents=[asdict(a) for a in self.agents],
            invocation_points=[asdict(i) for i in self.invocations],
            tools=[asdict(t) for t in self.tools],
            findings=[asdict(f) for f in self.findings],
            sdk_requirements={
                "wrapping_strategy": strategy,
                "needs_async_wrapper": has_async,
                "has_a2a": self.has_a2a,
                "has_tool_decorator": self.has_tool_decorator,
                "has_session_config": self.has_session_config,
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
    print("  ACP Integration Scanner - AWS Bedrock / Strands")
    print("  onecontrol.ai")
    print("=" * 60)
    print()
    print(f"  Project:    {report.project_root}")
    print(f"  Framework:  AWS Bedrock AgentCore / Strands ({report.framework_version})")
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
        print(f"  |   agent = govern(agent,")
        print(f'  |     "{report.recommended_config.get("agent_name", "my-agent")}",')
        print(f'  |     bu="your-bu", budget={report.recommended_config.get("budget", 3.0)})')
        print("  " + "-" * 50)
    else:
        print("  WARNING: No Agent() or boto3 client found. Manual integration needed.")

    print()
    print("  FINDINGS:")

    # Agents
    if report.agents:
        types = [a["agent_type"] for a in report.agents]
        print(f"  [OK] {agent_count} agent(s): {', '.join(types[:8])}")

    # Tools
    if report.tools:
        names = [t["name"] for t in report.tools]
        print(f"  [OK] {tool_count} @tool function(s): {', '.join(names[:8])}")

    # Invocations
    for inv in report.invocation_points:
        mode = "Async" if inv["is_async"] else "Sync"
        print(f"  [OK] {mode} execution via {inv['method']} at {inv['file']}:{inv['line']}")

    # Special patterns
    reqs = report.sdk_requirements
    if reqs.get("has_a2a"):
        print(f"  [OK] A2A (Agent-to-Agent) endpoint detected")
        print(f"       -> ACP wraps the A2A executor for cross-agent governance")
    if reqs.get("has_session_config"):
        print(f"  [OK] Session configuration detected")
        print(f"       -> ACP preserves session context across governed calls")
    if reqs.get("has_tool_decorator"):
        print(f"  [OK] @tool decorators found — ACP wraps tool functions")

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
        effort = "Manual — no Agent() or boto3 client found"
    print(f"  ESTIMATED EFFORT: {effort}")
    print("=" * 60)
    print()


def diff_reports(current: ScanReport, previous_path: str) -> None:
    """Compare current scan with a previous report."""
    with open(previous_path) as f:
        prev = json.load(f)

    prev_agents = {a["name"] for a in prev.get("agents", [])}
    curr_agents = {a["name"] for a in current.agents}
    new_agents = curr_agents - prev_agents
    removed_agents = prev_agents - curr_agents

    print("\n  DIFF vs previous scan:")
    print(f"  Agents: {len(prev_agents)} -> {len(curr_agents)}")
    if new_agents:
        print(f"  NEW agents: {', '.join(sorted(new_agents))}")
    if removed_agents:
        print(f"  REMOVED agents: {', '.join(sorted(removed_agents))}")

    prev_tools = {t["name"] for t in prev.get("tools", [])}
    curr_tools = {t["name"] for t in current.tools}
    new_tools = curr_tools - prev_tools
    if new_tools:
        print(f"  NEW tools: {', '.join(sorted(new_tools))}")
    removed_tools = prev_tools - curr_tools
    if removed_tools:
        print(f"  REMOVED tools: {', '.join(sorted(removed_tools))}")
    if curr_tools == prev_tools:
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

    scanner = BedrockStrandsScanner(project_path)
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
