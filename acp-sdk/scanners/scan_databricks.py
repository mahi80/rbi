#!/usr/bin/env python3
"""ACP Integration Scanner — Databricks Mosaic AI / MLflow

Scans a Python project for Databricks Mosaic AI, MLflow agent, and Unity Catalog
patterns and generates a report showing exactly where to integrate ACP governance.

Usage:
    python scan_databricks.py /path/to/project
    python scan_databricks.py /path/to/project -o scan_report.json
    python scan_databricks.py /path/to/project --diff previous_report.json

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
    category: str  # import | definition | invocation | tool | deploy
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
    agent_type: str  # chat_agent | responses_agent | pyfunc | langchain_model


@dataclass
class ToolInfo:
    name: str
    file: str
    line: int
    tool_type: str  # unity_catalog | python_function | retriever


@dataclass
class DeployInfo:
    file: str
    line: int
    deploy_method: str  # log_model | deploy | register_model
    model_name: str


@dataclass
class ScanReport:
    framework: str = "databricks_mosaic"
    framework_version: str = ""
    project_root: str = ""
    scan_time: str = ""
    execution_mode: str = ""  # sync | async | both
    python_files_scanned: int = 0
    integration_point: Optional[Dict[str, Any]] = None
    agents: List[Dict[str, Any]] = field(default_factory=list)
    tools: List[Dict[str, Any]] = field(default_factory=list)
    deployments: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    sdk_requirements: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Dict[str, Any] = field(default_factory=dict)


# -- AST Visitor --

class DatabricksVisitor(ast.NodeVisitor):
    """Walks Python AST to detect Databricks Mosaic AI and MLflow patterns."""

    DATABRICKS_IMPORTS = {
        "mlflow", "mlflow.pyfunc", "mlflow.langchain", "mlflow.models",
        "databricks.sdk", "databricks.agents", "databricks.connect",
        "pyspark",
    }

    AGENT_BASE_CLASSES = {"ChatAgent", "ResponsesAgent"}

    def __init__(self, filepath: str, rel_path: str):
        self.filepath = filepath
        self.rel_path = rel_path
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.tools: List[ToolInfo] = []
        self.deployments: List[DeployInfo] = []
        self.has_databricks_import = False
        self.has_mlflow_import = False
        self.has_agent_class = False
        self.agent_class_line = 0
        self.agent_class_code = ""
        self.has_predict = False
        self.has_log_model = False
        self.has_deploy = False
        self.has_unity_catalog = False
        self.has_async = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name and any(alias.name.startswith(m) for m in self.DATABRICKS_IMPORTS):
                self.has_databricks_import = True
                if alias.name.startswith("mlflow"):
                    self.has_mlflow_import = True
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", "Databricks/MLflow import detected", "info",
                ))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        names = [a.name for a in (node.names or [])]
        if any(module.startswith(m) for m in self.DATABRICKS_IMPORTS):
            self.has_databricks_import = True
            if module.startswith("mlflow"):
                self.has_mlflow_import = True
            # Check for agent base classes
            for name in names:
                if name in self.AGENT_BASE_CLASSES:
                    self.has_agent_class = True
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "Databricks/MLflow import", "info",
            ))
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Detect class MyAgent(ChatAgent) or class MyAgent(ResponsesAgent)."""
        for base in node.bases:
            base_name = ""
            if isinstance(base, ast.Name):
                base_name = base.id
            elif isinstance(base, ast.Attribute):
                base_name = base.attr
            if base_name in self.AGENT_BASE_CLASSES:
                self.has_agent_class = True
                self.agent_class_line = node.lineno
                self.agent_class_code = f"class {node.name}({base_name})"
                self.agents.append(AgentInfo(
                    node.name, self.rel_path, node.lineno,
                    "chat_agent" if base_name == "ChatAgent" else "responses_agent",
                ))
                self.findings.append(Finding(
                    self.rel_path, node.lineno,
                    f"class {node.name}({base_name})",
                    "definition",
                    "INTEGRATION POINT: Wrap agent predict method with govern()",
                    "integration_point",
                ))

        # Check for predict method inside agent classes
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if item.name == "predict":
                    self.has_predict = True
                    self.findings.append(Finding(
                        self.rel_path, item.lineno, f"def predict(...)",
                        "invocation", "Agent predict method", "info",
                    ))
                    if isinstance(item, ast.AsyncFunctionDef):
                        self.has_async = True

        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func_name = self._get_call_name(node.func)
        full_name = self._get_dotted_name(node.func)

        # Detect mlflow.pyfunc.log_model(...)
        if func_name == "log_model" and "pyfunc" in full_name:
            self.has_log_model = True
            model_name = self._extract_keyword(node, "artifact_path") or "model"
            self.deployments.append(DeployInfo(
                self.rel_path, node.lineno, "log_model", model_name,
            ))
            self.agents.append(AgentInfo(
                model_name, self.rel_path, node.lineno, "pyfunc",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "mlflow.pyfunc.log_model(...)",
                "deploy", "PyFunc model logged to MLflow", "info",
            ))
            if not self.has_agent_class:
                self.agent_class_line = node.lineno
                self.agent_class_code = f"line {node.lineno}"

        # Detect mlflow.langchain.log_model(...)
        if func_name == "log_model" and "langchain" in full_name:
            self.has_log_model = True
            model_name = self._extract_keyword(node, "artifact_path") or "langchain_model"
            self.deployments.append(DeployInfo(
                self.rel_path, node.lineno, "log_model", model_name,
            ))
            self.agents.append(AgentInfo(
                model_name, self.rel_path, node.lineno, "langchain_model",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, "mlflow.langchain.log_model(...)",
                "deploy", "LangChain model logged to MLflow", "info",
            ))

        # Detect deploy(model_name, ...)
        if func_name == "deploy":
            self.has_deploy = True
            model_name = ""
            if node.args and isinstance(node.args[0], ast.Constant):
                model_name = str(node.args[0].value)
            self.deployments.append(DeployInfo(
                self.rel_path, node.lineno, "deploy", model_name,
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"deploy({model_name or '...'})",
                "deploy", "Model deployment to serving endpoint", "info",
            ))

        # Detect Unity Catalog function definitions
        if func_name in ("create_function", "register_function"):
            self.has_unity_catalog = True
            uc_name = ""
            if node.args and isinstance(node.args[0], ast.Constant):
                uc_name = str(node.args[0].value)
            self.tools.append(ToolInfo(
                uc_name or func_name, self.rel_path, node.lineno, "unity_catalog",
            ))
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"{func_name}(...)",
                "tool", "Unity Catalog function registration", "info",
            ))

        # Detect mlflow.models.set_model(...)
        if func_name == "set_model":
            self.findings.append(Finding(
                self.rel_path, node.lineno, "set_model(...)",
                "definition", "MLflow model entry point set", "info",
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

    def _extract_keyword(self, node: ast.Call, kwarg_name: str) -> str:
        for kw in node.keywords:
            if kw.arg == kwarg_name and isinstance(kw.value, ast.Constant):
                return str(kw.value.value)
        return ""


# -- Scanner --

class DatabricksScanner:
    """Scans a project directory for Databricks Mosaic AI / MLflow patterns."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.findings: List[Finding] = []
        self.agents: List[AgentInfo] = []
        self.tools: List[ToolInfo] = []
        self.deployments: List[DeployInfo] = []
        self.integration_point: Optional[IntegrationPoint] = None
        self.has_unity_catalog = False
        self.has_deploy = False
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
        visitor = DatabricksVisitor(str(path), rel_path)
        visitor.visit(tree)

        self.findings.extend(visitor.findings)
        self.agents.extend(visitor.agents)
        self.tools.extend(visitor.tools)
        self.deployments.extend(visitor.deployments)

        if visitor.has_unity_catalog:
            self.has_unity_catalog = True
        if visitor.has_deploy:
            self.has_deploy = True

        # Integration point: prefer agent class definition, then log_model
        if (visitor.has_agent_class or visitor.has_log_model) and (
            self.integration_point is None
            or visitor.has_agent_class
        ):
            lines = source.splitlines()
            code_line = ""
            if 0 < visitor.agent_class_line <= len(lines):
                code_line = lines[visitor.agent_class_line - 1].strip()

            self.integration_point = IntegrationPoint(
                file=rel_path,
                line=visitor.agent_class_line,
                current_code=code_line,
                insert_after=True,
                govern_call='from acp import govern\nagent = govern(agent, "agent-name", bu="your-bu", budget=3.0)',
            )

    def _build_report(self) -> ScanReport:
        has_async = any(f.detail and "async" in f.detail.lower() for f in self.findings)
        has_sync = True  # Databricks agents are typically sync predict()
        if has_async and has_sync:
            exec_mode = "both"
        elif has_async:
            exec_mode = "async"
        else:
            exec_mode = "sync"

        if self.has_unity_catalog:
            strategy = "unity_catalog_tool_wrap"
        elif any(a.agent_type in ("chat_agent", "responses_agent") for a in self.agents):
            strategy = "agent_predict_wrap"
        else:
            strategy = "pyfunc_model_wrap"

        agent_count = len(self.agents)
        tool_count = len(self.tools)
        deploy_count = len(self.deployments)

        report = ScanReport(
            framework="databricks_mosaic",
            framework_version="detected" if self.findings else "not_found",
            project_root=str(self.root),
            scan_time=datetime.utcnow().isoformat(),
            execution_mode=exec_mode,
            python_files_scanned=self.files_scanned,
            integration_point=asdict(self.integration_point) if self.integration_point else None,
            agents=[asdict(a) for a in self.agents],
            tools=[asdict(t) for t in self.tools],
            deployments=[asdict(d) for d in self.deployments],
            findings=[asdict(f) for f in self.findings],
            sdk_requirements={
                "wrapping_strategy": strategy,
                "needs_async_wrapper": has_async,
                "has_unity_catalog": self.has_unity_catalog,
                "has_deploy": self.has_deploy,
                "agent_count": agent_count,
                "tool_count": tool_count,
                "deploy_count": deploy_count,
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
    deploy_count = len(report.deployments)
    ip = report.integration_point

    print()
    print("=" * 60)
    print("  ACP Integration Scanner - Databricks Mosaic AI")
    print("  onecontrol.ai")
    print("=" * 60)
    print()
    print(f"  Project:    {report.project_root}")
    print(f"  Framework:  Databricks Mosaic AI / MLflow ({report.framework_version})")
    print(f"  Files:      {report.python_files_scanned} Python files scanned")
    print(f"  Agents:     {agent_count}")
    print(f"  Tools:      {tool_count}")
    print(f"  Deploys:    {deploy_count}")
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
        print("  WARNING: No agent class or log_model() found. Manual integration needed.")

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

    # Deployments
    if report.deployments:
        methods = [d["deploy_method"] for d in report.deployments]
        print(f"  [OK] {deploy_count} deployment(s): {', '.join(methods[:8])}")

    # Special patterns
    reqs = report.sdk_requirements
    if reqs.get("has_unity_catalog"):
        print(f"  [OK] Unity Catalog functions detected")
        print(f"       -> ACP wraps UC function calls for governance")
    if reqs.get("has_deploy"):
        print(f"  [!!] Model deployment detected")
        print(f"       -> Ensure ACP govern() is added before deploy()")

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
        effort = "Manual — no agent class or log_model() found"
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

    prev_deploys = {d["model_name"] for d in prev.get("deployments", [])}
    curr_deploys = {d["model_name"] for d in current.deployments}
    if curr_deploys != prev_deploys:
        print(f"  Deployment changes detected")
    else:
        print(f"  No deployment changes")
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

    scanner = DatabricksScanner(project_path)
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
