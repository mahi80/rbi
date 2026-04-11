#!/usr/bin/env python3
"""ACP Integration Scanner — LangGraph / LangGraph Supervisor

Scans a Python project for LangGraph agent patterns and generates a report
showing exactly where to integrate ACP governance.

Usage:
    python scan_langgraph.py /path/to/project
    python scan_langgraph.py /path/to/project -o scan_report.json
    python scan_langgraph.py /path/to/project --diff previous_report.json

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
    category: str  # definition | compilation | invocation | tool | import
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
class NodeInfo:
    name: str
    file: str
    line: int
    node_type: str  # function | partial | tool_node | class


@dataclass
class InvocationPoint:
    file: str
    line: int
    method: str  # invoke | ainvoke | stream | astream | astream_events
    is_async: bool


@dataclass
class ScanReport:
    framework: str = "langgraph"
    framework_version: str = ""
    project_root: str = ""
    scan_time: str = ""
    execution_mode: str = ""  # sync | async | both
    python_files_scanned: int = 0
    integration_point: Optional[Dict[str, Any]] = None
    nodes: List[Dict[str, Any]] = field(default_factory=list)
    invocation_points: List[Dict[str, Any]] = field(default_factory=list)
    tools: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    sdk_requirements: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Dict[str, Any] = field(default_factory=dict)


# ── AST Visitor ──

class LangGraphVisitor(ast.NodeVisitor):
    """Walks Python AST to detect LangGraph patterns."""

    LANGGRAPH_IMPORTS = {
        "langgraph", "langgraph.graph", "langgraph.prebuilt",
        "langgraph.graph.state", "langgraph.checkpoint",
    }

    INVOKE_METHODS = {
        "invoke", "ainvoke", "stream", "astream",
        "astream_events", "astream_log",
    }

    def __init__(self, filepath: str, rel_path: str):
        self.filepath = filepath
        self.rel_path = rel_path
        self.findings: List[Finding] = []
        self.nodes: List[NodeInfo] = []
        self.invocations: List[InvocationPoint] = []
        self.has_langgraph_import = False
        self.has_stategraph = False
        self.has_compile = False
        self.compile_line = 0
        self.compile_code = ""
        self.has_tool_node = False
        self.has_partial = False
        self.has_supervisor = False
        self.has_react_agent = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name and any(alias.name.startswith(m) for m in self.LANGGRAPH_IMPORTS):
                self.has_langgraph_import = True
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", f"LangGraph import detected", "info",
                ))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        if any(module.startswith(m) for m in self.LANGGRAPH_IMPORTS):
            self.has_langgraph_import = True
            names = [a.name for a in (node.names or [])]
            if "StateGraph" in names:
                self.has_stategraph = True
            if "ToolNode" in names:
                self.has_tool_node = True
            if "create_react_agent" in names:
                self.has_react_agent = True
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "LangGraph import", "info",
            ))
        # Check for functools.partial
        if module == "functools" and any(a.name == "partial" for a in (node.names or [])):
            self.has_partial = True
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        func_name = self._get_call_name(func)

        # Detect StateGraph(...)
        if func_name == "StateGraph":
            self.has_stategraph = True
            self.findings.append(Finding(
                self.rel_path, node.lineno, "StateGraph(...)",
                "definition", "Graph definition found", "info",
            ))

        # Detect .compile()
        if func_name == "compile" and isinstance(func, ast.Attribute):
            self.has_compile = True
            self.compile_line = node.lineno
            self.compile_code = f"line {node.lineno}"
            self.findings.append(Finding(
                self.rel_path, node.lineno, ".compile()",
                "compilation",
                "INTEGRATION POINT: Add govern() after this line",
                "integration_point",
            ))

        # Detect .add_node(name, func)
        if func_name == "add_node" and isinstance(func, ast.Attribute):
            node_name = ""
            node_type = "function"
            if node.args and isinstance(node.args[0], ast.Constant):
                node_name = str(node.args[0].value)
            if len(node.args) > 1:
                arg = node.args[1]
                if isinstance(arg, ast.Call) and self._get_call_name(arg.func) == "partial":
                    node_type = "partial"
                    self.has_partial = True
            if node_name:
                self.nodes.append(NodeInfo(
                    node_name, self.rel_path, node.lineno, node_type,
                ))

        # Detect .add_edge / .add_conditional_edges
        if func_name == "add_edge" and isinstance(func, ast.Attribute):
            self.findings.append(Finding(
                self.rel_path, node.lineno, ".add_edge()",
                "definition", "Edge definition", "info",
            ))
        if func_name == "add_conditional_edges" and isinstance(func, ast.Attribute):
            self.findings.append(Finding(
                self.rel_path, node.lineno, ".add_conditional_edges()",
                "definition", "Conditional routing detected", "info",
            ))

        # Detect invocation: .invoke(), .ainvoke(), .stream(), etc.
        if func_name in self.INVOKE_METHODS and isinstance(func, ast.Attribute):
            is_async = func_name.startswith("a")
            self.invocations.append(InvocationPoint(
                self.rel_path, node.lineno, func_name, is_async,
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, f".{func_name}()",
                "invocation",
                f"{'Async' if is_async else 'Sync'} execution via {func_name}",
                "info",
            ))

        # Detect create_react_agent / create_supervisor
        if func_name == "create_react_agent":
            self.has_react_agent = True
            self.findings.append(Finding(
                self.rel_path, node.lineno, "create_react_agent()",
                "definition", "Prebuilt ReAct agent", "info",
            ))
        if func_name in ("create_supervisor", "create_team_supervisor"):
            self.has_supervisor = True
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"{func_name}()",
                "definition", "LangGraph Supervisor pattern", "info",
            ))

        # Detect ToolNode(tools=[...])
        if func_name == "ToolNode":
            self.has_tool_node = True
            self.findings.append(Finding(
                self.rel_path, node.lineno, "ToolNode(...)",
                "tool", "LangChain ToolNode detected", "info",
            ))

        self.generic_visit(node)

    def _get_call_name(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ""


# ── Scanner ──

class LangGraphScanner:
    """Scans a project directory for LangGraph patterns."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.findings: List[Finding] = []
        self.nodes: List[NodeInfo] = []
        self.invocations: List[InvocationPoint] = []
        self.integration_point: Optional[IntegrationPoint] = None
        self.has_tool_node = False
        self.has_partial = False
        self.has_supervisor = False
        self.has_react_agent = False
        self.files_scanned = 0

    def scan(self) -> ScanReport:
        for py_file in sorted(self.root.rglob("*.py")):
            # Skip venv, node_modules, __pycache__, .git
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
        visitor = LangGraphVisitor(str(path), rel_path)
        visitor.visit(tree)

        # Collect results
        self.findings.extend(visitor.findings)
        self.nodes.extend(visitor.nodes)
        self.invocations.extend(visitor.invocations)

        if visitor.has_tool_node:
            self.has_tool_node = True
        if visitor.has_partial:
            self.has_partial = True
        if visitor.has_supervisor:
            self.has_supervisor = True
        if visitor.has_react_agent:
            self.has_react_agent = True

        # Track compilation point (prefer the one with most nodes nearby)
        if visitor.has_compile and (
            self.integration_point is None
            or len(visitor.nodes) > 0
        ):
            # Read the actual line of code (safe — no full source in report)
            lines = source.splitlines()
            code_line = ""
            if 0 < visitor.compile_line <= len(lines):
                code_line = lines[visitor.compile_line - 1].strip()

            self.integration_point = IntegrationPoint(
                file=rel_path,
                line=visitor.compile_line,
                current_code=code_line,
                insert_after=True,
                govern_call='from acp import govern\ncompiled = govern(compiled, "agent-name", bu="your-bu", budget=3.0)',
            )

    def _build_report(self) -> ScanReport:
        # Determine execution mode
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

        # Determine wrapping strategy
        if self.has_tool_node:
            strategy = "tool_node_func"
        elif has_async:
            strategy = "pregel_node_ainvoke"
        else:
            strategy = "pregel_node_invoke"

        node_count = len(self.nodes)

        report = ScanReport(
            framework="langgraph",
            framework_version="detected" if self.findings else "not_found",
            project_root=str(self.root),
            scan_time=datetime.utcnow().isoformat(),
            execution_mode=exec_mode,
            python_files_scanned=self.files_scanned,
            integration_point=asdict(self.integration_point) if self.integration_point else None,
            nodes=[asdict(n) for n in self.nodes],
            invocation_points=[asdict(i) for i in self.invocations],
            findings=[asdict(f) for f in self.findings],
            sdk_requirements={
                "wrapping_strategy": strategy,
                "needs_async_wrapper": has_async,
                "needs_partial_support": self.has_partial,
                "has_tool_node": self.has_tool_node,
                "has_supervisor": self.has_supervisor,
                "has_react_agent": self.has_react_agent,
                "node_count": node_count,
            },
            recommended_config={
                "agent_name": self.root.name,
                "budget": 3.0,
                "max_iterations": max(node_count + 6, 15),
                "tier": "TIER_2",
            },
        )
        return report


# ── Output ──

def print_report(report: ScanReport) -> None:
    """Print a human-readable report to stdout."""
    node_count = len(report.nodes)
    ip = report.integration_point

    print()
    print("=" * 60)
    print("  ACP Integration Scanner - LangGraph")
    print("  onecontrol.ai")
    print("=" * 60)
    print()
    print(f"  Project:    {report.project_root}")
    print(f"  Framework:  LangGraph ({report.framework_version})")
    print(f"  Files:      {report.python_files_scanned} Python files scanned")
    print(f"  Nodes:      {node_count}")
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
        print(f"  |   compiled = govern(compiled,")
        print(f'  |     "{report.recommended_config.get("agent_name", "my-agent")}",')
        print(f'  |     bu="your-bu", budget={report.recommended_config.get("budget", 3.0)})')
        print("  " + "-" * 50)
    else:
        print("  WARNING: No .compile() found. Manual integration needed.")

    print()
    print("  FINDINGS:")

    # Nodes
    if report.nodes:
        names = [n["name"] for n in report.nodes]
        print(f"  [OK] {node_count} nodes: {', '.join(names[:8])}{'...' if len(names) > 8 else ''}")

    # Conditional edges
    cond_edges = [f for f in report.findings if f["pattern"] == ".add_conditional_edges()"]
    if cond_edges:
        print(f"  [OK] {len(cond_edges)} conditional edge(s)")

    # Invocations
    for inv in report.invocation_points:
        mode = "Async" if inv["is_async"] else "Sync"
        print(f"  [OK] {mode} execution via .{inv['method']}() at {inv['file']}:{inv['line']}")

    # Warnings
    reqs = report.sdk_requirements
    if not reqs.get("has_tool_node"):
        print(f"  [!!] No ToolNode found - uses custom function nodes")
        print(f"       -> ACP wraps via PregelNode.bound.ainvoke (Strategy 4)")
    if reqs.get("needs_partial_support"):
        print(f"  [!!] functools.partial used for nodes - ACP handles this")
    if reqs.get("has_supervisor"):
        print(f"  [OK] LangGraph Supervisor pattern detected")
    if reqs.get("has_react_agent"):
        print(f"  [OK] Prebuilt ReAct agent detected")

    # Controls
    print()
    print("  CONTROLS THAT WILL ACTIVATE (24 total):")
    print(f"  Q1  Loop Guard .......... max_iterations={reqs.get('node_count', 15) + 6}")
    print(f"  Q8  Data Security ....... PII/credential scanning")
    print(f"  Q11 Cost ................ ${report.recommended_config.get('budget', 3.0):.2f} budget")
    print(f"  Q18 Multi-Tenancy ....... BU isolation")
    print(f"  ... +20 more controls")

    print()
    effort = "1 line of code + 2 env vars"
    if not ip:
        effort = "Manual — no compile() found"
    print(f"  ESTIMATED EFFORT: {effort}")
    print("=" * 60)
    print()


def diff_reports(current: ScanReport, previous_path: str) -> None:
    """Compare current scan with a previous report."""
    with open(previous_path) as f:
        prev = json.load(f)

    prev_nodes = {n["name"] for n in prev.get("nodes", [])}
    curr_nodes = {n["name"] for n in current.nodes}
    new_nodes = curr_nodes - prev_nodes
    removed_nodes = prev_nodes - curr_nodes

    print("\n  DIFF vs previous scan:")
    print(f"  Nodes: {len(prev_nodes)} -> {len(curr_nodes)}")
    if new_nodes:
        print(f"  NEW nodes: {', '.join(sorted(new_nodes))}")
    if removed_nodes:
        print(f"  REMOVED nodes: {', '.join(sorted(removed_nodes))}")

    prev_inv = {f"{i['method']}@{i['file']}" for i in prev.get("invocation_points", [])}
    curr_inv = {f"{i['method']}@{i['file']}" for i in [asdict(x) for x in current.invocation_points]}
    if curr_inv != prev_inv:
        print(f"  Invocation changes detected")
    else:
        print(f"  No invocation changes")
    print()


# ── Main ──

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

    scanner = LangGraphScanner(project_path)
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
