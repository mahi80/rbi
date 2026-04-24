#!/usr/bin/env python3
"""ACP Auto-Apply — Reads a scanner report and applies govern() integration to client code.

Takes the JSON output from acp_scanner.py and automatically:
  1. Inserts govern() calls at detected integration points
  2. Adds 'from acp import govern' imports
  3. Generates .env.acp with recommended configuration
  4. Adds acp-sdk dependency to requirements.txt / pyproject.toml

Usage:
    python acp_apply.py report.json --bu jindal --budget 3.0 --dashboard-url http://20.198.71.19
    python acp_apply.py report.json --dry-run                   # Preview changes only
    python acp_apply.py report.json --backup --bu acme          # Create .bak files

Requirements: Python 3.8+ (stdlib only — zero external dependencies)

Copyright (c) 2026 ACP Governance Platform — onecontrol.ai
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


# Force UTF-8 on stdout/stderr so box-drawing and arrow characters used in
# the CLI output do not crash on Windows cp1252 terminals. Runs at import
# time so every entry point is covered — CLI (main), programmatic
# (apply_report) from the dashboard onboarding flow, and tests. No-op when
# streams are already UTF-8 or do not support reconfigure (pipes, StringIO).
try:
    for _stream in (sys.stdout, sys.stderr):
        _enc = (getattr(_stream, "encoding", None) or "").lower()
        if _enc and _enc != "utf-8" and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ═══════════════════════════════════════════════════════════
# CORE APPLY LOGIC
# ═══════════════════════════════════════════════════════════

IMPORT_LINE = "from acp import govern"


def load_report(path: str) -> Dict[str, Any]:
    """Load scanner JSON report."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_report(report: Dict[str, Any]) -> List[str]:
    """Validate report has required fields. Returns list of errors."""
    errors = []
    if "integration_points" not in report:
        errors.append("Missing 'integration_points' in report")
    if "project_root" not in report:
        errors.append("Missing 'project_root' in report")
    if "recommended_config" not in report:
        errors.append("Missing 'recommended_config' in report")
    return errors


def file_already_governed(lines: List[str]) -> bool:
    """Return True if any line in the file contains a ``govern(`` call.

    Kept for backward compatibility. Prefer
    :func:`integration_point_already_wrapped` for per-point idempotency —
    the old file-level check over-skipped multi-agent files (LangGraph
    Supervisor, CrewAI multi-agent, etc.) where legitimate *additional*
    integration points in the same file got dropped after the first one
    landed.
    """
    for line in lines:
        stripped = line.strip()
        if "govern(" in stripped and not stripped.startswith("#"):
            return True
    return False


def _extract_assignment_lhs(code: str) -> Optional[str]:
    """Return the bare identifier on the LHS of an assignment, or None.

    Handles ``agent = build_agent()``, ``supervisor = create_supervisor(``
    (trailing open paren is fine), and ``finance_researcher = create_react_agent(``.
    Returns ``None`` for tuple-unpack, attribute assignment (``obj.x = ...``),
    type-annotated assignments (``x: T = ...``), or non-assignments.
    """
    stripped = code.strip()
    if "=" not in stripped:
        return None
    # Reject augmented assignments like ``x += ...``
    if any(op + "=" in stripped.split("=", 1)[0] for op in ("+", "-", "*", "/", "%", "&", "|", "^")):
        return None
    lhs = stripped.split("=", 1)[0].strip()
    # Reject tuple unpack, attribute assign, type annotation
    if "," in lhs or "." in lhs or ":" in lhs or "[" in lhs:
        return None
    # Must be a bare identifier
    if not lhs or not (lhs[0].isalpha() or lhs[0] == "_"):
        return None
    if not all(c.isalnum() or c == "_" for c in lhs):
        return None
    return lhs


def integration_point_already_wrapped(
    lines: List[str], target_line: int, current_code: str
) -> bool:
    """Check whether the specific integration point at ``target_line`` is
    already wrapped with ``govern()``.

    This is the per-point replacement for :func:`file_already_governed`.
    It looks at a small window of lines *after* ``target_line`` for a line
    of the form ``<lhs> = govern(<lhs>, …)`` where ``<lhs>`` is the bare
    identifier assigned on ``target_line``.

    - If ``current_code`` is not an assignment (bare call sites like
      ``app.invoke(...)``), there is no identifier to match on, so this
      returns ``False`` and the caller is free to insert govern; the
      code-to-add validation in ``apply_integration_point`` handles the
      broken-injection case separately.
    - The window is small (5 lines) so an unrelated later ``govern()``
      call in the same file does not cause a false-positive skip.
    """
    lhs = _extract_assignment_lhs(current_code)
    if not lhs:
        return False
    # Lines are 0-indexed here; target_line is 1-indexed from the scanner.
    start = target_line  # first line AFTER the integration point
    end = min(target_line + 5, len(lines))
    needle_spaced = f"{lhs} = govern({lhs}"
    needle_tight = f"{lhs}=govern({lhs}"
    for idx in range(start, end):
        line = lines[idx].strip()
        if line.startswith("#"):
            continue
        if needle_spaced in line or needle_tight in line:
            return True
    return False


def find_import_insert_position(lines: List[str]) -> int:
    """Find the best line to insert the ACP import (after last import block)."""
    last_import = -1
    in_docstring = False
    docstring_char = None

    for i, line in enumerate(lines):
        stripped = line.strip()

        # Track docstrings
        if not in_docstring:
            if stripped.startswith('"""') or stripped.startswith("'''"):
                docstring_char = stripped[:3]
                if stripped.count(docstring_char) >= 2:
                    continue  # Single-line docstring
                in_docstring = True
                continue
        else:
            if docstring_char and docstring_char in stripped:
                in_docstring = False
            continue

        # Track imports
        if stripped.startswith("import ") or stripped.startswith("from "):
            last_import = i
        elif stripped and not stripped.startswith("#") and last_import >= 0:
            # Hit non-import, non-comment, non-blank line after imports
            break

    return last_import + 1 if last_import >= 0 else 0


def has_acp_import(lines: List[str]) -> bool:
    """Check if file already has the ACP import."""
    for line in lines:
        if IMPORT_LINE in line:
            return True
    return False


def _format_python_literal(value: Any, base_indent: str = "", level: int = 0) -> str:
    """Format a nested Python value as valid, pretty-printed Python source.

    We can't just use ``json.dumps(..., indent=4)`` because JSON emits
    ``true``/``false``/``null`` which Python's parser doesn't accept. This
    recursive formatter handles bool/None/int/float/str/list/dict and
    produces output that's both human-readable (aligned indent) and
    round-trippable by ``ast.literal_eval`` for verification.

    Used to bake ``governance_config`` into the injected ``govern()`` call
    so customer apps can start up with the dashboard-approved policy
    already in place — no startup-window mismatch, no dashboard round trip.
    """
    ind = base_indent + "    " * level
    ind_next = base_indent + "    " * (level + 1)

    # Order matters: bool is a subclass of int in Python, so check bool first.
    if value is True:
        return "True"
    if value is False:
        return "False"
    if value is None:
        return "None"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, list):
        if not value:
            return "[]"
        items = [_format_python_literal(v, base_indent, level + 1) for v in value]
        one_line = "[" + ", ".join(items) + "]"
        # Keep lists inline if they fit on one line and don't contain newlines
        # (i.e. all items are scalars). Otherwise spread vertically.
        if len(one_line) < 80 and "\n" not in one_line:
            return one_line
        return "[\n" + ",\n".join(ind_next + it for it in items) + ",\n" + ind + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        parts = []
        for k in sorted(value.keys()):
            v_str = _format_python_literal(value[k], base_indent, level + 1)
            parts.append(f"{repr(str(k))}: {v_str}")
        return "{\n" + ",\n".join(ind_next + p for p in parts) + ",\n" + ind + "}"
    # Fallback — shouldn't happen for governance_config which is JSON-shaped.
    return repr(value)


def _format_govern_call(
    lhs: str,
    agent_name: str,
    bu: str,
    budget: float,
    governance_config: Optional[Dict[str, Any]],
    indent: str,
) -> str:
    """Render a ``govern(...)`` call, single-line by default, multi-line when
    a ``governance_config`` dict is passed.

    The multi-line form embeds the full dashboard-approved config so the
    SDK doesn't need to fetch it at startup (useful for air-gapped
    deployments). The single-line form is kept for CLI users / older
    dashboards that don't supply a config.
    """
    if not governance_config:
        return (
            f'{indent}{lhs} = govern({lhs}, "{agent_name}", '
            f'bu="{bu}", budget={budget})'
        )

    # Nested dict body renders with base_indent aligned to the `}` closing
    # brace position: one level deeper than the call site.
    body_indent = indent + "        "
    closing_indent = indent + "    "
    body_items = []
    for k in sorted(governance_config.keys()):
        v_str = _format_python_literal(governance_config[k], body_indent, 0)
        body_items.append(f"{body_indent}{repr(str(k))}: {v_str},")
    body = "\n".join(body_items)

    return (
        f"{indent}{lhs} = govern(\n"
        f"{indent}    {lhs},\n"
        f'{indent}    "{agent_name}",\n'
        f'{indent}    bu="{bu}",\n'
        f"{indent}    budget={budget},\n"
        f"{indent}    governance_config={{\n"
        f"{body}\n"
        f"{closing_indent}}},\n"
        f"{indent})"
    )


def build_govern_code(
    ip: Dict[str, Any],
    bu: str,
    budget: float,
    tier: str,
    governance_config: Optional[Dict[str, Any]] = None,
) -> str:
    """Build the govern() call with actual values (not placeholders).

    When ``governance_config`` is a non-empty dict, bake it into the call
    as a ``governance_config={...}`` kwarg so the customer's deployment
    starts with the exact policy the dashboard approved — bypassing the
    startup config-fetch round trip.
    """
    if governance_config:
        agent_name = ip.get("agent_name", "agent")
        # Default LHS is "compiled" — scanners consistently use this for
        # LangGraph (compiled = builder.compile()) and the split-return
        # path below. When ip.code_to_add declares a different LHS we'd
        # lose it here; in practice this function is only hit via the
        # dashboard apply flow which always targets compile points.
        return _format_govern_call("compiled", agent_name, bu, budget, governance_config, "")

    code = ip.get("code_to_add", "")
    # Strip the import line from code_to_add (we add it separately)
    lines = code.split("\n")
    govern_lines = [l for l in lines if not l.strip().startswith("from acp import")]

    # Replace placeholder values with actual CLI args
    result = "\n".join(govern_lines)
    result = result.replace('bu="your-bu"', f'bu="{bu}"')
    result = result.replace("bu=\"your-bu\"", f'bu="{bu}"')
    result = result.replace('bu="{{ACP_BU}}"', f'bu="{bu}"')
    result = result.replace("budget=3.0", f"budget={budget}")
    result = result.replace("budget={{ACP_BUDGET}}", f"budget={budget}")

    return result.strip()


def get_indentation(line: str) -> str:
    """Extract leading whitespace from a line."""
    return line[: len(line) - len(line.lstrip())]


def apply_integration_point(
    project_root: str,
    ip: Dict[str, Any],
    bu: str,
    budget: float,
    tier: str,
    dry_run: bool,
    backup: bool,
) -> Dict[str, Any]:
    """Apply a single integration point. Returns change record."""
    rel_file = ip.get("file", "")
    target_line = ip.get("line", 0)
    current_code = ip.get("current_code", "")
    insert_after = ip.get("insert_after", True)
    framework = ip.get("framework", "unknown")

    file_path = os.path.join(project_root, rel_file)
    change = {
        "file": rel_file,
        "line": target_line,
        "framework": framework,
        "status": "pending",
        "details": "",
    }

    # Validate file exists
    if not os.path.isfile(file_path):
        change["status"] = "skipped"
        change["details"] = f"File not found: {file_path}"
        return change

    with open(file_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    # Per-point idempotency check — only skip THIS integration point if a
    # `<lhs> = govern(<lhs>, …)` line is already present immediately after
    # its target line. Previous behaviour was a file-level check that
    # silently dropped all but the first integration point in multi-agent
    # files (LangGraph Supervisor, CrewAI multi-agent, etc.).
    if integration_point_already_wrapped(lines, target_line, current_code):
        change["status"] = "skipped"
        change["details"] = (
            f"Integration point at line {target_line} already wrapped — "
            f"skipping to avoid double-wrap"
        )
        return change

    # Validate the target line matches expected code
    if target_line > 0 and target_line <= len(lines):
        actual_line = lines[target_line - 1].strip()
        if current_code and current_code.strip() not in actual_line:
            change["status"] = "warning"
            change["details"] = (
                f"Code drift detected — expected '{current_code.strip()}' "
                f"at line {target_line}, found '{actual_line}'. "
                f"Re-run scanner to get updated line numbers."
            )
            return change

    # Build the govern() code with proper indentation
    indent = get_indentation(lines[target_line - 1]) if target_line <= len(lines) else ""
    govern_code = build_govern_code(ip, bu, budget, tier)
    # Apply indentation to each line of govern code
    indented_lines = []
    for gl in govern_code.split("\n"):
        if gl.strip():
            indented_lines.append(indent + gl.strip())
        else:
            indented_lines.append("")
    govern_block = "\n".join(indented_lines) + "\n"

    # Determine insert position
    if insert_after:
        insert_at = target_line  # After the current line (0-indexed: target_line)
        # Handle multi-line calls: if the target line has an unclosed paren,
        # scan forward to find the closing ")" before inserting govern()
        target_src = lines[target_line - 1]
        open_count = target_src.count("(") - target_src.count(")")
        if open_count > 0:
            scan_line = target_line  # 0-indexed: next line after target
            while scan_line < len(lines) and open_count > 0:
                open_count += lines[scan_line].count("(") - lines[scan_line].count(")")
                scan_line += 1
            insert_at = scan_line  # Insert after the closing paren line
            indent = get_indentation(lines[target_line - 1])  # Keep original indent
    else:
        insert_at = target_line - 1  # Before the current line

    if dry_run:
        change["status"] = "would_apply"
        change["details"] = (
            f"Would insert after line {target_line}:\n"
            f"  {govern_block.strip()}"
        )
        return change

    # Backup
    if backup:
        shutil.copy2(file_path, file_path + ".bak")

    # Insert govern() call
    lines.insert(insert_at, govern_block)

    # Add import if not present
    import_added = False
    if not has_acp_import(lines):
        import_pos = find_import_insert_position(lines)
        lines.insert(import_pos, IMPORT_LINE + "\n")
        import_added = True

    # Write back
    with open(file_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    change["status"] = "applied"
    change["details"] = f"govern() inserted at line {target_line + 1}"
    if import_added:
        change["details"] += f", import added"
    if backup:
        change["details"] += f", backup at {rel_file}.bak"

    return change


def apply_file_integration_points(
    project_root: str,
    rel_file: str,
    ips: List[Dict[str, Any]],
    bu: str,
    budget: float,
    tier: str,
    dry_run: bool,
    backup: bool,
    governance_config: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Apply all integration points in a single file atomically.

    Reads the file once, applies every ``govern()`` insertion bottom-up
    (so earlier-line insertions do not shift later-line targets), then
    adds the ``from acp import govern`` import at the top exactly once,
    then writes the file. Returns a change record per input IP, in the
    original order of ``ips``.

    This replaces the previous per-IP ``apply_integration_point`` loop
    for multi-agent files (LangGraph Supervisor, CrewAI, Autogen, etc.)
    where the old implementation would:
      1. apply IP #1, also inserting ``from acp import govern`` near
         the top of the file;
      2. re-read the file for IP #2 and hit code drift because every
         target_line in the report was now off by 1 due to the import
         line that got inserted above it.

    ``apply_integration_point`` is kept for single-IP callers (including
    the P4 test) but the main ``apply_report`` loop now goes through
    this batched function.
    """
    file_path = os.path.join(project_root, rel_file)

    changes: List[Dict[str, Any]] = [
        {
            "file": rel_file,
            "line": ip.get("line", 0),
            "framework": ip.get("framework", "unknown"),
            "status": "pending",
            "details": "",
        }
        for ip in ips
    ]

    if not os.path.isfile(file_path):
        for c in changes:
            c["status"] = "skipped"
            c["details"] = f"File not found: {file_path}"
        return changes

    with open(file_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    # Sort IPs by line DESC so we mutate the bottom of the file first.
    indexed_ips = list(enumerate(ips))
    indexed_ips.sort(key=lambda pair: pair[1].get("line", 0), reverse=True)

    any_applied = False
    backup_done = False
    first_applied_idx: Optional[int] = None

    for orig_idx, ip in indexed_ips:
        change = changes[orig_idx]
        target_line = ip.get("line", 0)
        current_code = ip.get("current_code", "")
        insert_after = ip.get("insert_after", True)

        # Per-point idempotency — skip only if THIS IP is already wrapped
        if integration_point_already_wrapped(lines, target_line, current_code):
            change["status"] = "skipped"
            change["details"] = (
                f"Integration point at line {target_line} already wrapped — "
                f"skipping to avoid double-wrap"
            )
            continue

        # Drift check against CURRENT in-memory state. Because we process
        # bottom-up and defer the import insertion until the end, earlier
        # govern insertions never shift these target lines.
        if target_line > 0 and target_line <= len(lines):
            actual_line = lines[target_line - 1].strip()
            if current_code and current_code.strip() not in actual_line:
                change["status"] = "warning"
                change["details"] = (
                    f"Code drift detected — expected '{current_code.strip()}' "
                    f"at line {target_line}, found '{actual_line}'. "
                    f"Re-run scanner to get updated line numbers."
                )
                continue

        # Dead-code guard (Session 9): refuse to insert a govern() call
        # immediately after a control-flow statement that terminates the
        # enclosing function body. Wrapping `return agent.run(query)` or
        # `return MyBot()` would leave the govern assignment unreachable
        # inside the function, and the outer (correct) assignment is
        # typically handled by a different integration point. Common
        # terminators: return, raise, yield, break, continue.
        #
        # EXCEPTION (Session 12): if the line is `return expr.compile(...)`
        # (a compilation point returned directly), split into:
        #   _compiled = expr.compile(...)
        #   _compiled = govern(_compiled, ...)
        #   return _compiled
        if target_line > 0 and target_line <= len(lines):
            actual_line = lines[target_line - 1].strip()
            _terminators = ("return", "return ", "raise", "raise ", "yield", "yield ", "break", "continue")
            if actual_line == "return" or actual_line.startswith(_terminators):
                # Check if this is a `return expr(...)` pattern at a compilation point we can split.
                # Covers: return builder.compile(...), return Crew(...), return Agent(...), return FastMCP(...)
                _is_compilation = (
                    ip.get("category") == "compilation"
                    or ip.get("insert_after", False)  # scanner marks compilation points with insert_after=True
                )
                if actual_line.startswith("return ") and _is_compilation:
                    # Split the return: extract the expression after 'return '
                    indent = get_indentation(lines[target_line - 1])
                    # Find the full multi-line return statement
                    return_start = target_line - 1
                    return_end = return_start
                    # Walk forward to find closing paren for multi-line returns
                    paren_depth = 0
                    for ri in range(return_start, len(lines)):
                        for ch in lines[ri]:
                            if ch == '(':
                                paren_depth += 1
                            elif ch == ')':
                                paren_depth -= 1
                        if paren_depth <= 0:
                            return_end = ri
                            break
                    # Reconstruct the full return expression
                    full_return = "\n".join(lines[return_start:return_end + 1])
                    return_expr = full_return.strip()
                    if return_expr.startswith("return "):
                        return_expr = return_expr[len("return "):].strip()
                    # Build replacement: assign + govern + return
                    govern_code = build_govern_code(ip, bu, budget, tier, governance_config)
                    # Extract the LHS from the govern template (e.g. "compiled")
                    lhs = _extract_assignment_lhs(govern_code)
                    if not lhs:
                        lhs = "_compiled"
                    # Format the govern() call — multi-line with embedded
                    # governance_config when the dashboard supplied one,
                    # otherwise the compact single-line 3-arg form.
                    govern_line = _format_govern_call(
                        lhs=lhs,
                        agent_name=ip.get("agent_name", "agent"),
                        bu=bu,
                        budget=budget,
                        governance_config=governance_config,
                        indent=indent,
                    )
                    replacement_lines = [
                        f"{indent}{lhs} = {return_expr}",
                        govern_line,
                        f"{indent}return {lhs}",
                    ]
                    replacement = "\n".join(replacement_lines) + "\n"
                    if not dry_run:
                        lines[return_start:return_end + 1] = [replacement]
                        any_applied = True
                        change["status"] = "applied"
                        change["details"] = f"Split return+compile into assign+govern+return at line {target_line}"
                        if first_applied_idx is None:
                            first_applied_idx = orig_idx
                    else:
                        change["status"] = "would_apply"
                        change["details"] = (
                            f"Would split return+compile at line {target_line} into:\n"
                            f"  {replacement.strip()}"
                        )
                    continue
                # Non-compilation return/raise/yield — skip as before
                change["status"] = "warning"
                change["details"] = (
                    f"Integration point at line {target_line} is inside a "
                    f"function body after a return/raise/yield — wrapping "
                    f"here would produce dead code. The same object is "
                    f"likely wrapped at its module-level assignment; if "
                    f"not, wrap manually at the module scope."
                )
                continue

        # Build the govern_block with proper indentation
        indent = get_indentation(lines[target_line - 1]) if target_line <= len(lines) else ""
        govern_code = build_govern_code(ip, bu, budget, tier, governance_config)
        indented_lines: List[str] = []
        for gl in govern_code.split("\n"):
            if gl.strip():
                indented_lines.append(indent + gl.strip())
            else:
                indented_lines.append("")
        govern_block = "\n".join(indented_lines) + "\n"

        # Determine insert position, accounting for multi-line calls
        if insert_after:
            insert_at = target_line
            target_src = lines[target_line - 1]
            open_count = target_src.count("(") - target_src.count(")")
            if open_count > 0:
                scan_line = target_line
                while scan_line < len(lines) and open_count > 0:
                    open_count += lines[scan_line].count("(") - lines[scan_line].count(")")
                    scan_line += 1
                insert_at = scan_line
                indent = get_indentation(lines[target_line - 1])
        else:
            insert_at = target_line - 1

        if dry_run:
            change["status"] = "would_apply"
            change["details"] = (
                f"Would insert after line {target_line}:\n"
                f"  {govern_block.strip()}"
            )
            continue

        # Backup once per file
        if backup and not backup_done:
            shutil.copy2(file_path, file_path + ".bak")
            backup_done = True

        lines.insert(insert_at, govern_block)
        any_applied = True
        if first_applied_idx is None:
            first_applied_idx = orig_idx

        change["status"] = "applied"
        change["details"] = f"govern() inserted at line {target_line + 1}"

    if dry_run:
        return changes

    # Insert the `from acp import govern` import exactly once per file,
    # AFTER all govern insertions are in place. Doing it last means the
    # govern insertions above never had to worry about import-induced
    # line shifts.
    import_added = False
    if any_applied and not has_acp_import(lines):
        import_pos = find_import_insert_position(lines)
        lines.insert(import_pos, IMPORT_LINE + "\n")
        import_added = True

    if any_applied:
        with open(file_path, "w", encoding="utf-8") as f:
            f.writelines(lines)

        if import_added and first_applied_idx is not None:
            changes[first_applied_idx]["details"] += ", import added"
        if backup and first_applied_idx is not None:
            changes[first_applied_idx]["details"] += f", backup at {rel_file}.bak"

    return changes


# ═══════════════════════════════════════════════════════════
# ENV & DEPENDENCY GENERATION
# ═══════════════════════════════════════════════════════════

def generate_env_file(
    project_root: str,
    report: Dict[str, Any],
    bu: str,
    budget: float,
    tier: str,
    dashboard_url: str,
    api_key: str,
    dry_run: bool,
) -> str:
    """Generate .env.acp in the project root."""
    config = report.get("recommended_config", {})
    agent_name = config.get("agent_name", "acp-agent")
    max_iterations = config.get("max_iterations", 15)

    content = (
        "# ACP Governance Configuration\n"
        f"# Generated by acp_apply for: {agent_name}\n"
        f"# Framework: {report.get('primary_framework', 'unknown')}\n"
        f"# Wrapping strategy: {report.get('sdk_requirements', {}).get('wrapping_strategy', 'auto')}\n"
        "\n"
        f"ACP_AGENT_NAME={agent_name}\n"
        f"ACP_BU={bu}\n"
        f"ACP_BUDGET={budget}\n"
        f"ACP_TIER={tier}\n"
        f"ACP_MAX_ITERATIONS={max_iterations}\n"
        f"ACP_HEARTBEAT_SEC=10\n"
    )

    if dashboard_url:
        content += f"ACP_DASHBOARD_URL={dashboard_url}\n"
    if api_key:
        content += f"ACP_API_KEY={api_key}\n"

    multi = report.get("multi_agent", {})
    if multi.get("detected"):
        content += f"\n# Multi-agent swarm governance\n"
        content += f"ACP_SWARM_MODE=true\n"
        content += f"ACP_SWARM_TYPE={multi.get('type', 'orchestrator')}\n"
        content += f"ACP_SWARM_BUDGET={budget}\n"
        content += f"ACP_SWARM_MAX_AGENTS={multi.get('sub_agent_count', 10)}\n"

    env_path = os.path.join(project_root, ".env.acp")

    if dry_run:
        return f"Would create {env_path}:\n{content}"

    with open(env_path, "w", encoding="utf-8") as f:
        f.write(content)

    return f"Created {env_path}"


def _get_sdk_install_spec() -> str:
    """Return the pip-installable spec for acp-sdk.

    Resolution order:
    1. ``ACP_SDK_INSTALL_SPEC`` env var — lets air-gapped customers point
       at their internal PyPI mirror (e.g. ``"acp-sdk==0.2.0"``).
    2. Git URL pointing at the canonical ACP monorepo — works today
       because ``acp-sdk`` isn't yet on public PyPI. Bare ``acp-sdk``
       would fail ``pip install`` for customers.
    """
    override = os.environ.get("ACP_SDK_INSTALL_SPEC", "").strip()
    if override:
        return override
    return "acp-sdk @ git+https://github.com/mahi80/rbi.git#subdirectory=acp-sdk"


def add_sdk_dependency(project_root: str, dry_run: bool) -> str:
    """Add acp-sdk to requirements.txt or pyproject.toml.

    Writes a pip-installable spec (git URL by default — ``acp-sdk`` isn't
    on public PyPI yet), so the customer's ``pip install -r requirements.txt``
    just works after pulling the govern branch. Override with
    ``ACP_SDK_INSTALL_SPEC`` env var for private mirrors.
    """
    dep = _get_sdk_install_spec()

    # Check requirements.txt
    req_path = os.path.join(project_root, "requirements.txt")
    if os.path.isfile(req_path):
        with open(req_path, "r", encoding="utf-8") as f:
            content = f.read()
        if "acp-sdk" in content or "acp_sdk" in content:
            return "acp-sdk already in requirements.txt"
        if dry_run:
            return f"Would add '{dep}' to requirements.txt"
        with open(req_path, "a", encoding="utf-8") as f:
            f.write(f"\n{dep}\n")
        return f"Added '{dep}' to requirements.txt"

    # Check pyproject.toml
    pyp_path = os.path.join(project_root, "pyproject.toml")
    if os.path.isfile(pyp_path):
        with open(pyp_path, "r", encoding="utf-8") as f:
            content = f.read()
        if "acp-sdk" in content or "acp_sdk" in content:
            return "acp-sdk already in pyproject.toml"
        if dry_run:
            return f"Would add '{dep}' to pyproject.toml dependencies"
        # Simple append to dependencies list
        if "[project]" in content and "dependencies" in content:
            content = content.replace(
                "dependencies = [",
                f'dependencies = [\n    "{dep}",',
            )
            with open(pyp_path, "w", encoding="utf-8") as f:
                f.write(content)
            return f"Added '{dep}' to pyproject.toml"

    return f"No requirements.txt or pyproject.toml found — install manually: pip install '{dep}'"


# ═══════════════════════════════════════════════════════════
# AGENT AUTO-REGISTRATION
# ═══════════════════════════════════════════════════════════

def register_discovered_agents(
    report: Dict[str, Any],
    bu: str,
    budget: float,
    tier: str,
    dashboard_url: str,
    api_key: str,
) -> str:
    """Register discovered agents with the ACP dashboard.

    Agents appear as 'discovered' status in the dashboard before the
    client app even starts — pre-populated from scanner results.
    """
    try:
        import httpx
    except ImportError:
        return "httpx not installed — skip agent registration (pip install httpx)"

    agents = report.get("agents", [])
    config = report.get("recommended_config", {})
    reqs = report.get("sdk_requirements", {})
    framework = report.get("primary_framework", "unknown")

    # If no agents detected, register one using recommended config
    if not agents:
        agents = [{
            "name": config.get("agent_name", "acp-agent"),
            "framework": framework,
            "agent_type": "agent",
            "node_count": reqs.get("node_count", 0),
            "tool_count": reqs.get("tool_count", 0),
        }]

    headers = {}
    if api_key:
        headers["X-API-Key"] = api_key

    registered = 0
    for agent in agents:
        try:
            payload = {
                "name": agent.get("name", config.get("agent_name", "acp-agent")),
                "bu": bu,
                "framework": agent.get("framework", framework),
                "status": "discovered",
                "max_iterations": config.get("max_iterations", 15),
                "cost_budget": budget,
                "autonomy_tier": tier,
            }
            resp = httpx.post(
                f"{dashboard_url.rstrip('/')}/api/agents/register",
                data=payload,
                headers=headers,
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                agent_id = data.get("agent_id", "?")
                print(f"   [+] {payload['name']} → {agent_id}")
                registered += 1
            else:
                print(f"   [!] {payload['name']} — {resp.status_code}: {resp.text[:80]}")
        except Exception as e:
            print(f"   [!] {agent.get('name', '?')} — {e}")

    return f"Registered {registered}/{len(agents)} agent(s)"


# ═══════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════

def _dockerfile_has_install_layer(content: str) -> bool:
    """Return True if the Dockerfile already has a layer that will pull
    acp-sdk into the image when requirements/pyproject are present.

    Matches the common install patterns:
      - ``RUN pip install -r requirements.txt``  (pip, classic)
      - ``RUN pip install .`` / ``RUN pip install /app``  (editable/source)
      - ``RUN poetry install``  (Poetry)
      - ``RUN uv pip install …`` / ``RUN uv sync``  (uv)
      - ``RUN pipenv install``  (Pipenv)
      - ``RUN conda install`` / ``RUN micromamba install``  (conda family)
    """
    patterns = (
        "pip install",
        "poetry install",
        "uv pip",
        "uv sync",
        "pipenv install",
        "conda install",
        "micromamba install",
    )
    return any(p in content for p in patterns)


def patch_terraform(
    project_root: str,
    bu: str,
    tier: str,
    dashboard_url: str = "",
    api_key: str = "",
    dry_run: bool = False,
) -> str:
    """Inject ACP environment variables into Terraform resources.

    Discovers ``.tf`` files via ``scan_terraform.scan_terraform_tree`` and,
    for every ``aws_lambda_function`` resource, adds ACP_* entries to
    the ``environment { variables = { … } }`` block (creating the block
    if absent). Other resource types (Cloud Run, Container Apps, ECS)
    are *detected* by the scanner and reported but not yet patched by
    this function — the variables in those services are typically
    managed via separate configmaps / secrets modules and inlining
    them here produces diffs that are hard to review. Those are marked
    as "manual review required" in the returned status string.

    Idempotent: if ``ACP_ENABLE_ALL_CONTROLS`` already appears in the
    file, the resource is skipped.
    """
    try:
        from .scan_terraform import scan_terraform_tree
    except Exception:
        try:
            from scan_terraform import scan_terraform_tree  # type: ignore
        except Exception:
            return "scan_terraform module unavailable — skipped"

    findings = scan_terraform_tree(project_root)
    if not findings:
        return "No Terraform resources found -- skipped"

    lambda_findings = [f for f in findings if f.resource_type == "aws_lambda_function"]
    other_findings = [f for f in findings if f.resource_type != "aws_lambda_function"]

    patched = 0
    already = 0
    skipped = 0

    # Group Lambda findings by file so we can read+write each file once.
    by_file: dict = {}
    for f in lambda_findings:
        by_file.setdefault(f.file, []).append(f)

    for rel_file, fs in by_file.items():
        tf_path = Path(project_root) / rel_file
        if not tf_path.is_file():
            continue
        content = tf_path.read_text(encoding="utf-8", errors="ignore")
        if "ACP_ENABLE_ALL_CONTROLS" in content:
            already += len(fs)
            continue

        new_content = _patch_aws_lambda_blocks(content, bu, tier, dashboard_url, api_key)
        if new_content == content:
            skipped += len(fs)
            continue

        if dry_run:
            patched += len(fs)
            continue

        tf_path.write_text(new_content, encoding="utf-8")
        patched += len(fs)

    parts = []
    if dry_run:
        parts.append(f"Would patch {patched} aws_lambda_function resource(s)")
    else:
        parts.append(f"Patched {patched} aws_lambda_function resource(s)")
    if already:
        parts.append(f"{already} already had ACP env vars")
    if skipped:
        parts.append(f"{skipped} skipped (regex could not locate environment block)")
    if other_findings:
        types = ", ".join(sorted({f.resource_type for f in other_findings}))
        parts.append(
            f"{len(other_findings)} non-Lambda resource(s) detected ({types}) "
            f"— add ACP env vars manually via ConfigMap/Secret"
        )
    return "; ".join(parts) if parts else "No Terraform changes"


def _patch_aws_lambda_blocks(
    content: str,
    bu: str,
    tier: str,
    dashboard_url: str,
    api_key: str,
) -> str:
    """Inject ACP env vars into every aws_lambda_function resource in
    ``content``. Handles two shapes:

      1. Existing ``environment { variables = { … } }`` — append ACP
         keys inside the existing ``variables`` map, preserving indent.
      2. No ``environment`` block — insert a full one just before the
         closing brace of the resource.

    Returns the new content. Idempotent per-block via an
    ``ACP_ENABLE_ALL_CONTROLS`` presence check inside each block.
    """
    # Pattern for a single resource block. (?s) = DOTALL so `.` matches newlines.
    resource_re = re.compile(
        r'(resource\s+"aws_lambda_function"\s+"[^"]+"\s*\{)'  # 1: header
        r'(.*?)'                                                # 2: body
        r'(\n\})',                                              # 3: closing brace on its own line
        re.DOTALL,
    )

    acp_vars = _format_lambda_acp_vars(bu, tier, dashboard_url, api_key)

    def _replace(match: re.Match) -> str:
        header, body, close = match.group(1), match.group(2), match.group(3)
        if "ACP_ENABLE_ALL_CONTROLS" in body:
            return match.group(0)

        # Case 1: an `environment { variables = { … } }` block exists.
        env_block_re = re.compile(
            r'(environment\s*\{\s*variables\s*=\s*\{)'   # 1: start of variables map
            r'([^}]*?)'                                  # 2: existing variables
            r'(\s*\})'                                   # 3: closing `}` of variables
            r'(\s*\})',                                  # 4: closing `}` of environment
            re.DOTALL,
        )
        m = env_block_re.search(body)
        if m:
            existing_vars = m.group(2)
            # Detect indent of the last non-empty line of existing variables.
            indent = _detect_last_var_indent(existing_vars) or "      "
            new_vars_lines = "\n".join(
                f'{indent}{k} = "{v}"' for k, v in acp_vars.items()
            )
            new_vars = existing_vars.rstrip() + "\n" + new_vars_lines + "\n" + indent.rstrip(" ") + "  "
            new_body = body[: m.start(2)] + new_vars + body[m.end(2) :]
            return f"{header}{new_body}{close}"

        # Case 2: no environment block at all. Inject a fresh one
        # before the closing brace.
        inject_indent = "  "
        var_indent = "      "
        env_lines = (
            f"\n{inject_indent}environment {{\n"
            f"{inject_indent}  variables = {{\n"
        )
        for k, v in acp_vars.items():
            env_lines += f'{var_indent}{k} = "{v}"\n'
        env_lines += f"{inject_indent}  }}\n{inject_indent}}}\n"
        return f"{header}{body}{env_lines}{close}"

    return resource_re.sub(_replace, content)


def _format_lambda_acp_vars(
    bu: str, tier: str, dashboard_url: str, api_key: str
) -> dict:
    vars_dict = {
        "ACP_ENABLE_ALL_CONTROLS": "true",
        "ACP_BU": bu,
        "ACP_TIER": tier,
    }
    if dashboard_url:
        vars_dict["ACP_DASHBOARD_URL"] = dashboard_url
    if api_key:
        vars_dict["ACP_API_KEY"] = api_key
    return vars_dict


def _detect_last_var_indent(existing_vars: str) -> Optional[str]:
    """Return the leading whitespace of the last non-empty line of
    ``existing_vars``, or None if it's empty."""
    for line in reversed(existing_vars.splitlines()):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return line[: len(line) - len(line.lstrip())]
    return None


def patch_dockerfile(project_root: str, bu: str, tier: str, dry_run: bool = False) -> str:
    """Add ACP env vars + an install layer for acp-sdk if needed.

    Three cases:
      1. Dockerfile has a pip/poetry/uv install layer AND a requirements
         or pyproject file — acp-sdk was already appended to the manifest
         by :func:`add_sdk_dependency`, so the existing install layer will
         pick it up on the next build. We only inject the ACP env vars.
      2. Dockerfile has NO install layer at all (e.g. distroless, pre-built
         venv copied in) — the acp-sdk entry in requirements.txt is dead
         weight. Inject an explicit ``RUN pip install acp-sdk`` step so the
         SDK actually lands in the image.
      3. Dockerfile is already ACP-patched (has ACP_ENABLE_ALL_CONTROLS) —
         skip, idempotent.
    """
    dockerfile = Path(project_root) / "Dockerfile"
    if not dockerfile.exists():
        return "No Dockerfile found -- skipped"

    content = dockerfile.read_text(encoding="utf-8", errors="ignore")

    # Case 3: already patched
    if "ACP_ENABLE_ALL_CONTROLS" in content:
        return "Dockerfile already has ACP env vars -- skipped"

    has_install_layer = _dockerfile_has_install_layer(content)

    env_block = (
        "\n# ACP Governance Controls\n"
        "ENV ACP_ENABLE_ALL_CONTROLS=true\n"
        f"ENV ACP_BU={bu}\n"
        f"ENV ACP_TIER={tier}\n"
    )

    # Case 2: no install layer — inject one so acp-sdk lands in the image.
    # Use the same pip spec as add_sdk_dependency (git URL today, env
    # override for private mirrors) so a Dockerfile-only deployment
    # still resolves a real, installable package.
    install_block = ""
    if not has_install_layer:
        _sdk_spec = _get_sdk_install_spec()
        install_block = (
            "\n# ACP SDK — injected because this Dockerfile has no existing "
            "pip/poetry/uv install layer\n"
            f"RUN pip install --no-cache-dir '{_sdk_spec}'\n"
        )

    acp_block = install_block + env_block

    # Insert before CMD/ENTRYPOINT
    inserted = False
    for marker in ("CMD ", "ENTRYPOINT "):
        if marker in content:
            content = content.replace(marker, acp_block + marker, 1)
            inserted = True
            break
    if not inserted:
        content += acp_block

    if dry_run:
        if install_block:
            return (
                "Would patch Dockerfile with ACP env vars AND inject "
                "`RUN pip install acp-sdk` (no install layer detected)"
            )
        return "Would patch Dockerfile with ACP env vars"

    dockerfile.write_text(content, encoding="utf-8")
    if install_block:
        return (
            f"Patched Dockerfile with ACP env vars (BU={bu}, TIER={tier}) "
            f"+ injected pip install acp-sdk (no existing install layer)"
        )
    return f"Patched Dockerfile with ACP env vars (BU={bu}, TIER={tier})"


def generate_k8s_manifests(
    project_root: str,
    report: Dict[str, Any],
    bu: str,
    budget: float,
    tier: str,
    dashboard_url: str,
    api_key: str,
    dry_run: bool = False,
) -> str:
    """Generate K8s deployment manifests in k8s/ directory."""
    k8s_dir = Path(project_root) / "k8s"
    if k8s_dir.exists() and any(k8s_dir.glob("*.yaml")):
        return "k8s/ directory already exists with manifests -- skipped"

    agent_name = report.get("recommended_config", {}).get("agent_name", "acp-agent")
    app_name = agent_name.replace("_", "-").lower()
    namespace = bu.lower().replace(" ", "-")

    namespace_yaml = f"""apiVersion: v1
kind: Namespace
metadata:
  name: {namespace}
  labels:
    app: {app_name}
    managed-by: acp
"""

    configmap_yaml = f"""apiVersion: v1
kind: ConfigMap
metadata:
  name: {app_name}-config
  namespace: {namespace}
data:
  ACP_DASHBOARD_URL: "{dashboard_url or 'https://your-dashboard.example.com'}"   # override per customer
  ACP_API_KEY: "{api_key}"
  ACP_BU: "{bu}"
  ACP_TIER: "{tier}"
  ACP_AGENT_NAME: "{agent_name}"
  ACP_ENABLE_ALL_CONTROLS: "true"
"""

    deployment_yaml = f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: {app_name}
  namespace: {namespace}
spec:
  replicas: 1
  selector:
    matchLabels:
      app: {app_name}
  template:
    metadata:
      labels:
        app: {app_name}
    spec:
      containers:
        - name: {app_name}
          image: REPLACE_WITH_YOUR_IMAGE
          ports:
            - containerPort: 8000
          envFrom:
            - configMapRef:
                name: {app_name}-config
          resources:
            requests:
              memory: "512Mi"
              cpu: "250m"
            limits:
              memory: "1Gi"
              cpu: "500m"
"""

    service_yaml = f"""apiVersion: v1
kind: Service
metadata:
  name: {app_name}-svc
  namespace: {namespace}
spec:
  selector:
    app: {app_name}
  ports:
    - port: 8000
      targetPort: 8000
  type: LoadBalancer
"""

    if dry_run:
        return f"Would generate k8s/ with namespace, configmap, deployment, service for {app_name}"

    k8s_dir.mkdir(parents=True, exist_ok=True)
    (k8s_dir / "namespace.yaml").write_text(namespace_yaml, encoding="utf-8")
    (k8s_dir / "configmap.yaml").write_text(configmap_yaml, encoding="utf-8")
    (k8s_dir / "deployment.yaml").write_text(deployment_yaml, encoding="utf-8")
    (k8s_dir / "service.yaml").write_text(service_yaml, encoding="utf-8")

    return f"Generated k8s/ with 4 manifests for {app_name} in namespace {namespace}"


def apply_report(
    report_path: str,
    bu: str = "default",
    budget: float = 3.0,
    tier: str = "TIER_2",
    dashboard_url: str = "",
    api_key: str = "",
    dry_run: bool = False,
    backup: bool = False,
    governance_config: Optional[Dict[str, Any]] = None,
) -> None:
    """Main entry point — load report and apply all changes.

    When ``governance_config`` is provided (e.g. from the dashboard's
    post-CIO-approval flow), the injected ``govern()`` calls include the
    full policy as a ``governance_config={...}`` kwarg. Customer apps
    then start with the exact approved policy without a dashboard
    round-trip — needed for air-gapped deployments and removing the
    startup-window policy mismatch.
    """
    report = load_report(report_path)

    errors = validate_report(report)
    if errors:
        print("Report validation failed:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)

    project_root = report["project_root"]
    integration_points = report.get("integration_points", [])
    config = report.get("recommended_config", {})
    reqs = report.get("sdk_requirements", {})

    mode = "DRY RUN" if dry_run else "APPLY"

    print()
    print("=" * 64)
    print(f"   ACP Auto-Apply ({mode})")
    print("   onecontrol.ai")
    print("=" * 64)
    print()
    print(f"   Project:    {project_root}")
    print(f"   Framework:  {report.get('primary_framework', 'unknown')}")
    print(f"   Strategy:   {reqs.get('wrapping_strategy', 'auto')}")
    print(f"   BU:         {bu}")
    print(f"   Budget:     ${budget}")
    print(f"   Tier:       {tier}")
    print(f"   Points:     {len(integration_points)} integration point(s)")
    multi = report.get("multi_agent", {})
    if multi.get("detected"):
        print(f"   Multi-Agent: {multi['type']} ({multi['sub_agent_count']} sub-agents)")
    print()

    if not integration_points:
        print("   No integration points found — nothing to apply.")
        print("   Re-run the scanner or check if govern() is already integrated.")
        return

    # Step 1: Apply integration points, one file at a time, atomically.
    # `apply_file_integration_points` reads each file once, applies all
    # govern() insertions bottom-up, adds the import once, and writes
    # once — avoiding the drift + double-import bugs of the old per-IP
    # implementation on multi-agent files.
    print("─" * 64)
    print("   Step 1: Insert govern() calls")
    print("─" * 64)
    from collections import defaultdict as _defaultdict
    file_groups: dict = _defaultdict(list)
    for orig_idx, ip in enumerate(integration_points):
        file_groups[ip.get("file", "")].append((orig_idx, ip))

    changes: List[Dict[str, Any]] = [None] * len(integration_points)  # type: ignore[list-item]
    for rel_file, group in file_groups.items():
        orig_indices = [pair[0] for pair in group]
        ips_for_file = [pair[1] for pair in group]
        file_changes = apply_file_integration_points(
            project_root, rel_file, ips_for_file, bu, budget, tier, dry_run, backup,
            governance_config=governance_config,
        )
        for orig_idx, change in zip(orig_indices, file_changes):
            changes[orig_idx] = change

    for change in changes:
        status_icon = {
            "applied": "+",
            "would_apply": "~",
            "skipped": "-",
            "warning": "!",
        }.get(change["status"], "?")
        print(f"   [{status_icon}] {change['file']}:{change['line']} — {change['details']}")

    # Step 2: Generate .env.acp
    print()
    print("─" * 64)
    print("   Step 2: Generate .env.acp")
    print("─" * 64)
    env_result = generate_env_file(
        project_root, report, bu, budget, tier, dashboard_url, api_key, dry_run
    )
    print(f"   {env_result}")

    # Step 3: Add SDK dependency
    print()
    print("─" * 64)
    print("   Step 3: Add SDK dependency")
    print("─" * 64)
    dep_result = add_sdk_dependency(project_root, dry_run)
    print(f"   {dep_result}")

    # Step 4: Auto-register discovered agents with dashboard
    if dashboard_url and not dry_run:
        print()
        print("─" * 64)
        print("   Step 4: Register agents with dashboard")
        print("─" * 64)
        reg_result = register_discovered_agents(
            report, bu, budget, tier, dashboard_url, api_key
        )
        print(f"   {reg_result}")
    elif dashboard_url and dry_run:
        agents = report.get("agents", [])
        agent_name = config.get("agent_name", "acp-agent")
        count = len(agents) if agents else 1
        print()
        print("─" * 64)
        print("   Step 4: Register agents with dashboard")
        print("─" * 64)
        print(f"   Would register {count} agent(s) with {dashboard_url}")

    # Step 5: Patch Dockerfile
    print()
    print("-" * 64)
    print("   Step 5: Patch Dockerfile with ACP env vars")
    print("-" * 64)
    docker_result = patch_dockerfile(project_root, bu, tier, dry_run)
    print(f"   {docker_result}")

    # Step 6: Generate K8s manifests
    print()
    print("-" * 64)
    print("   Step 6: Generate K8s deployment manifests")
    print("-" * 64)
    k8s_result = generate_k8s_manifests(
        project_root, report, bu, budget, tier, dashboard_url, api_key, dry_run
    )
    print(f"   {k8s_result}")

    # Step 7: Patch Terraform (.tf) resources with ACP env vars
    print()
    print("-" * 64)
    print("   Step 7: Patch Terraform resources (.tf)")
    print("-" * 64)
    try:
        tf_result = patch_terraform(project_root, bu, tier, dashboard_url, api_key, dry_run)
    except Exception as e:
        tf_result = f"Terraform patch skipped: {e}"
    print(f"   {tf_result}")

    # Summary
    applied = sum(1 for c in changes if c["status"] == "applied")
    would = sum(1 for c in changes if c["status"] == "would_apply")
    skipped = sum(1 for c in changes if c["status"] == "skipped")
    warnings = sum(1 for c in changes if c["status"] == "warning")

    print()
    print("=" * 64)
    print("   Summary")
    print("=" * 64)
    if dry_run:
        print(f"   Would apply:  {would} file(s)")
        print(f"   Skipped:      {skipped} file(s)")
        if warnings:
            print(f"   Warnings:     {warnings} file(s) — re-run scanner")
    else:
        print(f"   Applied:      {applied} file(s)")
        print(f"   Skipped:      {skipped} file(s)")
        if warnings:
            print(f"   Warnings:     {warnings} file(s) — re-run scanner")

    # Next steps
    print()
    print("─" * 64)
    print("   Next Steps")
    print("─" * 64)
    if dry_run:
        print("   1. Review the changes above")
        print("   2. Re-run without --dry-run to apply")
    else:
        print(f"   1. Install SDK:  pip install '{_get_sdk_install_spec()}'")
        print("   2. Load env:     source .env.acp  (or add to docker-compose)")
        print("   3. Build image:  docker build -t your-app:latest .")
        print("   4. Deploy K8s:   kubectl apply -f k8s/")
        if dashboard_url:
            print(f"   5. Verify agent at {dashboard_url}/governance-map")
        else:
            print("   5. Set ACP_DASHBOARD_URL and start your app")
        print("   6. Check dashboard for heartbeats and audit events")
    print()


def main():
    """CLI entry point."""
    args = sys.argv[1:]

    if not args or "-h" in args or "--help" in args:
        print(__doc__)
        sys.exit(0)

    report_path = args[0]
    if not os.path.isfile(report_path):
        print(f"Error: Report file not found: {report_path}")
        sys.exit(1)

    # Parse CLI flags
    bu = "default"
    budget = 3.0
    tier = "TIER_2"
    dashboard_url = ""
    api_key = ""
    dry_run = False
    backup = False
    governance_config: Optional[Dict[str, Any]] = None

    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--bu" and i + 1 < len(args):
            bu = args[i + 1]
            i += 2
        elif arg == "--budget" and i + 1 < len(args):
            budget = float(args[i + 1])
            i += 2
        elif arg == "--tier" and i + 1 < len(args):
            tier = args[i + 1]
            i += 2
        elif arg == "--config" and i + 1 < len(args):
            # Path to a JSON file with the governance_config dict (the
            # same shape the dashboard stores per-agent). When provided,
            # the scanner bakes it into the injected govern() call.
            config_path = args[i + 1]
            if not os.path.isfile(config_path):
                print(f"Error: --config file not found: {config_path}")
                sys.exit(1)
            with open(config_path, "r", encoding="utf-8") as _f:
                try:
                    governance_config = json.load(_f)
                except json.JSONDecodeError as _e:
                    print(f"Error: --config JSON parse failed: {_e}")
                    sys.exit(1)
            if not isinstance(governance_config, dict):
                print("Error: --config must contain a JSON object (dict).")
                sys.exit(1)
            i += 2
        elif arg == "--dashboard-url" and i + 1 < len(args):
            dashboard_url = args[i + 1]
            i += 2
        elif arg == "--api-key" and i + 1 < len(args):
            api_key = args[i + 1]
            i += 2
        elif arg == "--dry-run":
            dry_run = True
            i += 1
        elif arg == "--backup":
            backup = True
            i += 1
        else:
            print(f"Unknown argument: {arg}")
            sys.exit(1)

    apply_report(
        report_path, bu, budget, tier, dashboard_url, api_key, dry_run, backup,
        governance_config=governance_config,
    )


if __name__ == "__main__":
    main()
