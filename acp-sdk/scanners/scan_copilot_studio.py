#!/usr/bin/env python3
"""ACP Integration Scanner — Microsoft Copilot Studio / Power Platform

Scans a project for Microsoft Copilot Studio topics, Power Automate flows,
Bot Framework patterns, and Microsoft Agents SDK usage.  Inspects Python, JSON,
and YAML files.

Usage:
    python scan_copilot_studio.py /path/to/project
    python scan_copilot_studio.py /path/to/project -o scan_report.json
    python scan_copilot_studio.py /path/to/project --diff previous_report.json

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
    category: str  # import | topic | flow | bot | connector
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
class TopicInfo:
    name: str
    file: str
    line: int
    topic_kind: str  # topic | flow | dialog | trigger


@dataclass
class ConnectorInfo:
    name: str
    file: str
    line: int
    connector_type: str  # action | trigger | connection


@dataclass
class BotInfo:
    name: str
    file: str
    line: int
    bot_type: str  # bot_framework | ms_agents | copilot_studio


@dataclass
class ScanReport:
    framework: str = "copilot_studio"
    framework_version: str = ""
    project_root: str = ""
    scan_time: str = ""
    execution_mode: str = ""  # sync | async | both
    python_files_scanned: int = 0
    json_files_scanned: int = 0
    yaml_files_scanned: int = 0
    integration_point: Optional[Dict[str, Any]] = None
    topics: List[Dict[str, Any]] = field(default_factory=list)
    connectors: List[Dict[str, Any]] = field(default_factory=list)
    bots: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    sdk_requirements: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Dict[str, Any] = field(default_factory=dict)


# -- Python AST Visitor --

class CopilotStudioVisitor(ast.NodeVisitor):
    """Walks Python AST to detect Bot Framework and Microsoft Agents SDK patterns."""

    BOTBUILDER_IMPORTS = {
        "botbuilder", "botbuilder.core", "botbuilder.dialogs",
        "botbuilder.ai", "botbuilder.schema",
    }

    MS_AGENTS_IMPORTS = {
        "microsoft.agents", "microsoft.agents.builder",
        "microsoft.agents.core",
    }

    def __init__(self, filepath: str, rel_path: str):
        self.filepath = filepath
        self.rel_path = rel_path
        self.findings: List[Finding] = []
        self.bots: List[BotInfo] = []
        self.has_botbuilder_import = False
        self.has_ms_agents_import = False
        self.has_bot_class = False
        self.bot_class_line = 0
        self.bot_class_code = ""
        self.has_async = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name and any(alias.name.startswith(m) for m in self.BOTBUILDER_IMPORTS):
                self.has_botbuilder_import = True
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", "Bot Framework import detected", "info",
                ))
            if alias.name and any(alias.name.startswith(m) for m in self.MS_AGENTS_IMPORTS):
                self.has_ms_agents_import = True
                self.findings.append(Finding(
                    self.rel_path, node.lineno, f"import {alias.name}",
                    "import", "Microsoft Agents SDK import detected", "info",
                ))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        names = [a.name for a in (node.names or [])]
        if any(module.startswith(m) for m in self.BOTBUILDER_IMPORTS):
            self.has_botbuilder_import = True
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "Bot Framework import", "info",
            ))
        if any(module.startswith(m) for m in self.MS_AGENTS_IMPORTS):
            self.has_ms_agents_import = True
            self.findings.append(Finding(
                self.rel_path, node.lineno,
                f"from {module} import {', '.join(names)}",
                "import", "Microsoft Agents SDK import", "info",
            ))
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Detect Bot Framework activity handler classes."""
        bot_bases = {
            "ActivityHandler", "TeamsActivityHandler",
            "DialogBot", "DialogAndWelcomeBot",
        }
        for base in node.bases:
            base_name = ""
            if isinstance(base, ast.Name):
                base_name = base.id
            elif isinstance(base, ast.Attribute):
                base_name = base.attr
            if base_name in bot_bases:
                self.has_bot_class = True
                self.bot_class_line = node.lineno
                self.bot_class_code = f"class {node.name}({base_name})"
                self.bots.append(BotInfo(
                    node.name, self.rel_path, node.lineno, "bot_framework",
                ))
                self.findings.append(Finding(
                    self.rel_path, node.lineno,
                    f"class {node.name}({base_name})",
                    "bot",
                    "INTEGRATION POINT: Wrap bot handler with govern()",
                    "integration_point",
                ))
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.has_async = True
        # Detect on_message_activity, on_turn, etc.
        handler_methods = {
            "on_message_activity", "on_turn", "on_members_added_activity",
            "on_event_activity",
        }
        if node.name in handler_methods:
            self.findings.append(Finding(
                self.rel_path, node.lineno, f"async def {node.name}(...)",
                "bot", f"Bot handler method: {node.name}", "info",
            ))
        self.generic_visit(node)

    def _get_call_name(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ""


# -- JSON/YAML Scanner --

class ConfigFileScanner:
    """Scans JSON and YAML files for Copilot Studio / Power Platform patterns."""

    # JSON key patterns that indicate Copilot Studio topics
    TOPIC_PATTERNS = [
        (r'"kind"\s*:\s*"Topic"', "topic"),
        (r'"kind"\s*:\s*"Flow"', "flow"),
        (r'"kind"\s*:\s*"Trigger"', "trigger"),
        (r'"kind"\s*:\s*"Dialog"', "dialog"),
    ]

    # Bot type patterns
    BOT_TYPE_PATTERNS = [
        (r'"type"\s*:\s*"Microsoft\.Bot\.\w+"', "bot"),
        (r'"type"\s*:\s*"Microsoft\.PowerVirtualAgents\.\w+"', "copilot_studio"),
    ]

    # Power Automate flow patterns
    FLOW_PATTERNS = [
        (r'"type"\s*:\s*"Microsoft\.Flow\.\w+"', "flow"),
        (r'"definition"\s*:\s*\{', "flow"),
        (r'"triggers"\s*:\s*\{', "trigger"),
        (r'"actions"\s*:\s*\{', "action"),
    ]

    # YAML-specific patterns (Copilot Studio export format)
    YAML_PATTERNS = [
        (r'kind:\s*Topic', "topic"),
        (r'kind:\s*Flow', "flow"),
        (r'kind:\s*Trigger', "trigger"),
        (r'type:\s*Microsoft\.Bot\.\w+', "bot"),
        (r'type:\s*Microsoft\.PowerVirtualAgents\.\w+', "copilot_studio"),
    ]

    def __init__(self):
        self.findings: List[Finding] = []
        self.topics: List[TopicInfo] = []
        self.connectors: List[ConnectorInfo] = []
        self.bots: List[BotInfo] = []
        self.integration_line = 0
        self.integration_file = ""
        self.integration_code = ""

    def scan_json(self, path: Path, rel_path: str) -> None:
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeDecodeError):
            return

        lines = content.splitlines()
        for line_num, line in enumerate(lines, 1):
            # Topic patterns
            for pattern, kind in self.TOPIC_PATTERNS:
                if re.search(pattern, line):
                    self.topics.append(TopicInfo(
                        f"{kind}_{line_num}", rel_path, line_num, kind,
                    ))
                    severity = "integration_point" if kind == "topic" else "info"
                    self.findings.append(Finding(
                        rel_path, line_num, pattern.replace("\\", ""),
                        "topic",
                        f"Copilot Studio {kind} definition" if severity == "info"
                        else "INTEGRATION POINT: Import governance topic JSON",
                        severity,
                    ))
                    if severity == "integration_point" and not self.integration_file:
                        self.integration_file = rel_path
                        self.integration_line = line_num
                        self.integration_code = line.strip()[:80]

            # Bot type patterns
            for pattern, kind in self.BOT_TYPE_PATTERNS:
                if re.search(pattern, line):
                    self.bots.append(BotInfo(
                        f"bot_{line_num}", rel_path, line_num, kind,
                    ))
                    self.findings.append(Finding(
                        rel_path, line_num, pattern.replace("\\", ""),
                        "bot", f"Microsoft Bot type: {kind}", "info",
                    ))

            # Flow patterns
            for pattern, kind in self.FLOW_PATTERNS:
                if re.search(pattern, line):
                    self.connectors.append(ConnectorInfo(
                        f"{kind}_{line_num}", rel_path, line_num, kind,
                    ))
                    self.findings.append(Finding(
                        rel_path, line_num, pattern.replace("\\", ""),
                        "flow", f"Power Automate {kind} definition", "info",
                    ))

    def scan_yaml(self, path: Path, rel_path: str) -> None:
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeDecodeError):
            return

        lines = content.splitlines()
        for line_num, line in enumerate(lines, 1):
            for pattern, kind in self.YAML_PATTERNS:
                if re.search(pattern, line):
                    if kind in ("topic", "flow", "trigger", "dialog"):
                        self.topics.append(TopicInfo(
                            f"{kind}_{line_num}", rel_path, line_num, kind,
                        ))
                        severity = "integration_point" if kind == "topic" else "info"
                        self.findings.append(Finding(
                            rel_path, line_num, pattern.replace("\\", ""),
                            "topic",
                            f"Copilot Studio {kind} (YAML)" if severity == "info"
                            else "INTEGRATION POINT: Import governance topic YAML",
                            severity,
                        ))
                        if severity == "integration_point" and not self.integration_file:
                            self.integration_file = rel_path
                            self.integration_line = line_num
                            self.integration_code = line.strip()[:80]
                    else:
                        self.bots.append(BotInfo(
                            f"bot_{line_num}", rel_path, line_num, kind,
                        ))
                        self.findings.append(Finding(
                            rel_path, line_num, pattern.replace("\\", ""),
                            "bot", f"Microsoft Bot type (YAML): {kind}", "info",
                        ))


# -- Scanner --

class CopilotStudioScanner:
    """Scans a project directory for Copilot Studio / Power Platform patterns."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.findings: List[Finding] = []
        self.topics: List[TopicInfo] = []
        self.connectors: List[ConnectorInfo] = []
        self.bots: List[BotInfo] = []
        self.integration_point: Optional[IntegrationPoint] = None
        self.py_files_scanned = 0
        self.json_files_scanned = 0
        self.yaml_files_scanned = 0

    SKIP_DIRS = {
        "venv", ".venv", "node_modules", "__pycache__",
        ".git", "site-packages", ".tox", "dist", "build",
    }

    def scan(self) -> ScanReport:
        config_scanner = ConfigFileScanner()

        for file_path in sorted(self.root.rglob("*")):
            if any(skip in file_path.parts for skip in self.SKIP_DIRS):
                continue

            suffix = file_path.suffix.lower()
            rel_path = str(file_path.relative_to(self.root)).replace("\\", "/")

            if suffix == ".py":
                self._scan_python(file_path)
                self.py_files_scanned += 1
            elif suffix == ".json":
                config_scanner.scan_json(file_path, rel_path)
                self.json_files_scanned += 1
            elif suffix in (".yaml", ".yml"):
                config_scanner.scan_yaml(file_path, rel_path)
                self.yaml_files_scanned += 1

        # Merge config scanner results
        self.findings.extend(config_scanner.findings)
        self.topics.extend(config_scanner.topics)
        self.connectors.extend(config_scanner.connectors)
        self.bots.extend(config_scanner.bots)

        # Set integration point from config scanner if none from Python
        if not self.integration_point and config_scanner.integration_file:
            self.integration_point = IntegrationPoint(
                file=config_scanner.integration_file,
                line=config_scanner.integration_line,
                current_code=config_scanner.integration_code,
                insert_after=True,
                govern_call="Import ACP governance topic JSON into your Copilot Studio bot",
            )

        return self._build_report()

    def _scan_python(self, path: Path) -> None:
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=str(path))
        except (SyntaxError, UnicodeDecodeError):
            return

        rel_path = str(path.relative_to(self.root)).replace("\\", "/")
        visitor = CopilotStudioVisitor(str(path), rel_path)
        visitor.visit(tree)

        self.findings.extend(visitor.findings)
        self.bots.extend(visitor.bots)

        # Integration point from Python bot class
        if visitor.has_bot_class and (
            self.integration_point is None
            or visitor.has_bot_class
        ):
            lines = source.splitlines()
            code_line = ""
            if 0 < visitor.bot_class_line <= len(lines):
                code_line = lines[visitor.bot_class_line - 1].strip()

            self.integration_point = IntegrationPoint(
                file=rel_path,
                line=visitor.bot_class_line,
                current_code=code_line,
                insert_after=True,
                govern_call='from acp import govern\nbot = govern(bot, "agent-name", bu="your-bu", budget=3.0)',
            )

    def _build_report(self) -> ScanReport:
        has_async = any("async" in f.pattern.lower() for f in self.findings)
        exec_mode = "async" if has_async else "sync"

        if self.topics:
            strategy = "copilot_topic_import"
        elif self.bots:
            strategy = "bot_handler_wrap"
        elif self.connectors:
            strategy = "flow_connector_wrap"
        else:
            strategy = "manual"

        topic_count = len(self.topics)
        bot_count = len(self.bots)
        connector_count = len(self.connectors)

        report = ScanReport(
            framework="copilot_studio",
            framework_version="detected" if self.findings else "not_found",
            project_root=str(self.root),
            scan_time=datetime.utcnow().isoformat(),
            execution_mode=exec_mode,
            python_files_scanned=self.py_files_scanned,
            json_files_scanned=self.json_files_scanned,
            yaml_files_scanned=self.yaml_files_scanned,
            integration_point=asdict(self.integration_point) if self.integration_point else None,
            topics=[asdict(t) for t in self.topics],
            connectors=[asdict(c) for c in self.connectors],
            bots=[asdict(b) for b in self.bots],
            findings=[asdict(f) for f in self.findings],
            sdk_requirements={
                "wrapping_strategy": strategy,
                "needs_async_wrapper": has_async,
                "has_topics": len(self.topics) > 0,
                "has_flows": len(self.connectors) > 0,
                "has_bot_framework": any(b.bot_type == "bot_framework" for b in self.bots),
                "has_ms_agents_sdk": any(b.bot_type == "ms_agents" for b in self.bots),
                "topic_count": topic_count,
                "bot_count": bot_count,
                "connector_count": connector_count,
            },
            recommended_config={
                "agent_name": self.root.name,
                "budget": 3.0,
                "max_iterations": max(topic_count + bot_count + 6, 15),
                "tier": "TIER_2",
            },
        )
        return report


# -- Output --

def print_report(report: ScanReport) -> None:
    """Print a human-readable report to stdout."""
    topic_count = len(report.topics)
    bot_count = len(report.bots)
    connector_count = len(report.connectors)
    ip = report.integration_point

    total_files = (report.python_files_scanned
                   + report.json_files_scanned
                   + report.yaml_files_scanned)

    print()
    print("=" * 60)
    print("  ACP Integration Scanner - Copilot Studio")
    print("  onecontrol.ai")
    print("=" * 60)
    print()
    print(f"  Project:    {report.project_root}")
    print(f"  Framework:  Microsoft Copilot Studio / Power Platform ({report.framework_version})")
    print(f"  Files:      {total_files} files scanned")
    print(f"              ({report.python_files_scanned} .py, "
          f"{report.json_files_scanned} .json, "
          f"{report.yaml_files_scanned} .yaml/.yml)")
    print(f"  Topics:     {topic_count}")
    print(f"  Bots:       {bot_count}")
    print(f"  Connectors: {connector_count}")
    print(f"  Execution:  {report.execution_mode}")
    print()

    if ip:
        print("  INTEGRATION POINT:")
        print("  " + "-" * 50)
        print(f"  | File: {ip['file']}")
        print(f"  | Line: {ip['line']}")
        print(f"  | Code: {ip['current_code']}")
        print(f"  |")
        if report.sdk_requirements.get("wrapping_strategy") == "copilot_topic_import":
            print(f"  | Import ACP governance topic into your")
            print(f"  | Copilot Studio bot as a new Topic JSON.")
            print(f"  | This enables ACP controls without code changes.")
        else:
            print(f"  | Add AFTER line {ip['line']}:")
            print(f"  |   from acp import govern")
            print(f"  |   bot = govern(bot,")
            print(f'  |     "{report.recommended_config.get("agent_name", "my-agent")}",')
            print(f'  |     bu="your-bu", budget={report.recommended_config.get("budget", 3.0)})')
        print("  " + "-" * 50)
    else:
        print("  WARNING: No topics or bot classes found. Manual integration needed.")

    print()
    print("  FINDINGS:")

    # Topics
    if report.topics:
        kinds = [t["topic_kind"] for t in report.topics]
        kind_counts = {}
        for k in kinds:
            kind_counts[k] = kind_counts.get(k, 0) + 1
        summary = ", ".join(f"{v} {k}(s)" for k, v in kind_counts.items())
        print(f"  [OK] {topic_count} topic(s): {summary}")

    # Bots
    if report.bots:
        types = [b["bot_type"] for b in report.bots]
        print(f"  [OK] {bot_count} bot(s): {', '.join(types[:8])}")

    # Connectors
    if report.connectors:
        types = [c["connector_type"] for c in report.connectors]
        type_counts = {}
        for t in types:
            type_counts[t] = type_counts.get(t, 0) + 1
        summary = ", ".join(f"{v} {k}(s)" for k, v in type_counts.items())
        print(f"  [OK] {connector_count} connector(s): {summary}")

    # Special patterns
    reqs = report.sdk_requirements
    if reqs.get("has_bot_framework"):
        print(f"  [OK] Bot Framework (botbuilder) detected")
        print(f"       -> govern() wraps the activity handler")
    if reqs.get("has_ms_agents_sdk"):
        print(f"  [OK] Microsoft Agents SDK detected")
    if reqs.get("has_topics") and reqs.get("wrapping_strategy") == "copilot_topic_import":
        print(f"  [!!] Copilot Studio topics found — use topic import for governance")
        print(f"       -> No Python govern() call needed; import governance topic JSON")

    # Controls
    print()
    print("  CONTROLS THAT WILL ACTIVATE (24 total):")
    max_iter = reqs.get("topic_count", 0) + reqs.get("bot_count", 0) + 6
    print(f"  Q1  Loop Guard .......... max_iterations={max(max_iter, 15)}")
    print(f"  Q8  Data Security ....... PII/credential scanning")
    print(f"  Q11 Cost ................ ${report.recommended_config.get('budget', 3.0):.2f} budget")
    print(f"  Q18 Multi-Tenancy ....... BU isolation")
    print(f"  ... +20 more controls")

    print()
    if reqs.get("wrapping_strategy") == "copilot_topic_import":
        effort = "Import 1 governance topic JSON"
    elif ip:
        effort = "1 line of code + 2 env vars"
    else:
        effort = "Manual — no topics or bot classes found"
    print(f"  ESTIMATED EFFORT: {effort}")
    print("=" * 60)
    print()


def diff_reports(current: ScanReport, previous_path: str) -> None:
    """Compare current scan with a previous report."""
    with open(previous_path) as f:
        prev = json.load(f)

    prev_topics = {t["name"] for t in prev.get("topics", [])}
    curr_topics = {t["name"] for t in current.topics}
    new_topics = curr_topics - prev_topics
    removed_topics = prev_topics - curr_topics

    print("\n  DIFF vs previous scan:")
    print(f"  Topics: {len(prev_topics)} -> {len(curr_topics)}")
    if new_topics:
        print(f"  NEW topics: {', '.join(sorted(new_topics))}")
    if removed_topics:
        print(f"  REMOVED topics: {', '.join(sorted(removed_topics))}")

    prev_bots = {b["name"] for b in prev.get("bots", [])}
    curr_bots = {b["name"] for b in current.bots}
    if curr_bots != prev_bots:
        print(f"  Bot changes detected")
    else:
        print(f"  No bot changes")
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

    scanner = CopilotStudioScanner(project_path)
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
