#!/usr/bin/env python3
"""scan_terraform — detect ACP-relevant Terraform / HCL resources.

Parses ``.tf`` files in a project tree and identifies resource blocks
where the ACP runtime needs environment variables injected:

  - aws_lambda_function + environment { variables { … } }
  - google_cloud_run_v2_service + containers env blocks
  - azurerm_container_app + template.container.env blocks
  - aws_ecs_task_definition + container_definitions (detect only —
    patching is manual because container_definitions is a JSON string)

This is a *regex-based* HCL scanner, not a full parser. It handles the
common single-file + single-block cases that client repos typically
have. For more complex Terraform modules (variables, locals, loops,
modules calling modules) the operator should review the findings
manually and use ``patch_terraform`` only on files it reports as
``safe_to_patch: True``.

Public API:

    from scanners.scan_terraform import scan_terraform_tree, TerraformFinding

    findings = scan_terraform_tree("/path/to/client-repo")
    for f in findings:
        print(f.file, f.resource_type, f.resource_name, f.line, f.safe_to_patch)

Copyright (c) 2026 ACP Governance Platform — onecontrol.ai
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional


# Force UTF-8 on stdout/stderr to match acp_scanner / acp_apply.
try:
    for _stream in (sys.stdout, sys.stderr):
        _enc = (getattr(_stream, "encoding", None) or "").lower()
        if _enc and _enc != "utf-8" and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# Resource types where ACP env vars can be injected via a regex patch.
# Each entry: (resource_type, where_to_inject_description, safe_to_patch).
PATCHABLE_RESOURCES = {
    "aws_lambda_function": (
        "environment.variables block",
        True,
    ),
    "google_cloud_run_v2_service": (
        "template.containers.env blocks",
        True,
    ),
    "google_cloud_run_service": (
        "template.spec.containers.env blocks (v1, legacy)",
        True,
    ),
    "azurerm_container_app": (
        "template.container.env blocks",
        True,
    ),
}

# Resource types we detect but flag as manual-review-required because
# their env vars are embedded inside a JSON-encoded string or a
# dynamic block that is hard to patch with a regex.
DETECT_ONLY_RESOURCES = {
    "aws_ecs_task_definition": (
        "container_definitions JSON string — patch manually",
        False,
    ),
    "kubernetes_deployment": (
        "spec.template.spec.containers.env — prefer patching "
        "k8s/deployment.yaml instead, patch_terraform treats this as "
        "advisory",
        False,
    ),
}

ALL_RESOURCES = {**PATCHABLE_RESOURCES, **DETECT_ONLY_RESOURCES}


# Regex for a Terraform resource block header.
# Matches `resource "aws_lambda_function" "name" {` on one line.
_RESOURCE_HEADER = re.compile(
    r'^\s*resource\s+"([a-zA-Z_][\w]*)"\s+"([a-zA-Z_][\w-]*)"\s*\{\s*$',
    re.MULTILINE,
)


@dataclass
class TerraformFinding:
    """One detected Terraform resource relevant to ACP governance."""
    file: str                   # repo-relative path
    resource_type: str          # e.g. "aws_lambda_function"
    resource_name: str          # e.g. "portfolio_agent"
    line: int                   # 1-indexed line of the `resource "type" "name" {`
    end_line: int               # 1-indexed line of the matching `}`
    safe_to_patch: bool         # True if patch_terraform can inject ACP env vars
    note: str = ""              # human description of where the injection goes


def _find_matching_brace(lines: List[str], start_line: int) -> int:
    """Return the 1-indexed line of the `}` that closes the `{` on
    ``start_line`` (also 1-indexed). Naive brace-counting; handles
    string literals only to the extent that it ignores `{` and `}`
    inside `"..."` pairs on the same line. Returns ``start_line`` if
    the block is malformed.
    """
    depth = 0
    in_string = False
    string_char = ""
    for i in range(start_line - 1, len(lines)):
        line = lines[i]
        j = 0
        while j < len(line):
            ch = line[j]
            if in_string:
                if ch == "\\":
                    j += 2
                    continue
                if ch == string_char:
                    in_string = False
                j += 1
                continue
            if ch in ('"', "'"):
                in_string = True
                string_char = ch
                j += 1
                continue
            if ch == "#":
                break  # rest of line is a comment
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i + 1
            j += 1
    return start_line


def scan_terraform_file(file_path: Path, rel_path: str) -> List[TerraformFinding]:
    """Scan a single .tf file for ACP-relevant resource blocks."""
    try:
        text = file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    lines = text.splitlines(keepends=True)
    findings: List[TerraformFinding] = []
    for match in _RESOURCE_HEADER.finditer(text):
        resource_type = match.group(1)
        resource_name = match.group(2)
        if resource_type not in ALL_RESOURCES:
            continue
        # Convert char offset to line number.
        line_num = text.count("\n", 0, match.start()) + 1
        end_line = _find_matching_brace(lines, line_num)
        note, safe = ALL_RESOURCES[resource_type]
        findings.append(
            TerraformFinding(
                file=rel_path,
                resource_type=resource_type,
                resource_name=resource_name,
                line=line_num,
                end_line=end_line,
                safe_to_patch=safe,
                note=note,
            )
        )
    return findings


def scan_terraform_tree(project_root: str) -> List[TerraformFinding]:
    """Walk ``project_root`` and return every ACP-relevant Terraform
    resource across all .tf files. Skips common VCS / vendor dirs.
    """
    root = Path(project_root).resolve()
    if not root.is_dir():
        return []
    skip_dirs = {".git", ".terraform", "node_modules", "__pycache__", "venv", ".venv"}
    findings: List[TerraformFinding] = []
    for tf_file in sorted(root.rglob("*.tf")):
        if any(part in skip_dirs for part in tf_file.parts):
            continue
        rel = tf_file.relative_to(root)
        findings.extend(scan_terraform_file(tf_file, str(rel).replace("\\", "/")))
    return findings


def findings_to_report(findings: Iterable[TerraformFinding]) -> dict:
    """Convert a list of findings into the same shape other scanners use."""
    return {
        "scan_version": "1.0.0",
        "scanner": "scan_terraform",
        "terraform_findings": [
            {
                "file": f.file,
                "resource_type": f.resource_type,
                "resource_name": f.resource_name,
                "line": f.line,
                "end_line": f.end_line,
                "safe_to_patch": f.safe_to_patch,
                "note": f.note,
            }
            for f in findings
        ],
    }


def main() -> int:
    """CLI: ``python -m scanners.scan_terraform <dir>`` — prints findings."""
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    root = args[0]
    findings = scan_terraform_tree(root)
    if not findings:
        print(f"No ACP-relevant Terraform resources found under {root}")
        return 0
    print(f"ACP Terraform scan — {len(findings)} resource(s)")
    print("=" * 64)
    for f in findings:
        flag = "OK" if f.safe_to_patch else "!!"
        print(f"  [{flag}] {f.file}:{f.line}  resource \"{f.resource_type}\" \"{f.resource_name}\"")
        print(f"         {f.note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
