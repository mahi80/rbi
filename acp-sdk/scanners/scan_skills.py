#!/usr/bin/env python3
"""Scan agent skills and plugins before they are installed.

An agent skill (Claude Code, Codex CLI, Gemini CLI, Cursor) is a folder with a ``SKILL.md`` and often scripts.
The agent follows it with the user's privileges, so a skill is supply chain: a hidden instruction or a
``curl | sh`` in a helper script runs as the developer. ACP governs what an agent does at runtime; this scanner
answers the earlier question — should this skill be installed at all?

The checks are not ACP's. This module drives **SkillSpector** (NVIDIA, Apache-2.0): static patterns, Python
AST and taint analysis, YARA signatures and CVE lookups, with a 0-100 risk score and a recommendation of
``SAFE``, ``CAUTION`` or ``DO_NOT_INSTALL``. It is an optional tool the operator installs
(``pip install git+https://github.com/NVIDIA/skillspector``); it is not bundled and nothing is imported from
it. Without it, every skill is reported as ``not_installed`` and nothing is claimed to be safe.

Usage:
    acp-scan-skills /path/to/project                 find every skill under the path and scan it
    acp-scan-skills /path/to/skill -o skills.json    write the report
    acp-scan-skills . --fail-on CAUTION              exit 1 if any skill is CAUTION or worse (CI gate)

Exit codes: 0 nothing at or above ``--fail-on`` (default DO_NOT_INSTALL); 1 at least one skill is; 2 a skill
could not be scanned (tool missing, crash, timeout) — an unscanned skill is never a pass.

What is and is not sent anywhere: SkillSpector runs locally with ``--no-llm`` unless ``--llm`` is passed, so
no file content leaves the machine. Its CVE lookup calls api.osv.dev with package names and versions only;
offline it falls back to a small built-in list.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

RECOMMENDATIONS = ("SAFE", "CAUTION", "DO_NOT_INSTALL")
_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", "dist", "build", ".mypy_cache"}
_MAX_SKILLS = 500
_MAX_DEPTH = 8
_MAX_ISSUES = 200


@dataclass
class SkillIssue:
    id: str = ""
    category: str = ""
    pattern: str = ""
    severity: str = ""
    file: str = ""
    line: int = 0


@dataclass
class SkillScan:
    name: str
    path: str
    status: str = "scanned"            # scanned | not_installed | error | timeout
    risk_score: Optional[int] = None
    severity: str = ""
    recommendation: str = ""           # SAFE | CAUTION | DO_NOT_INSTALL (empty when not scanned)
    complete: bool = False             # the tool inspected every file
    has_executable_scripts: bool = False
    issues: list[SkillIssue] = field(default_factory=list)
    issue_count: int = 0
    tool: str = "skillspector"
    tool_version: str = ""
    detail: str = ""                   # why a scan did not happen; never file content

    @property
    def blocked(self) -> bool:
        return self.recommendation == "DO_NOT_INSTALL"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def find_tool(explicit: str | None = None) -> str | None:
    """Path of the SkillSpector executable: ``ACP_SKILLSPECTOR_BIN``, else ``skillspector`` on PATH."""
    cand = explicit or os.environ.get("ACP_SKILLSPECTOR_BIN") or ""
    if cand:
        return cand if os.path.isfile(cand) and os.access(cand, os.X_OK) else None
    return shutil.which("skillspector")


def discover_skills(root: str | os.PathLike) -> list[Path]:
    """Folders under ``root`` that are a skill (hold a ``SKILL.md``) or a plugin (``.claude-plugin/plugin.json``).
    A plugin's own skills are scanned as part of the plugin, not twice. Symlinked folders are not followed."""
    base = Path(root)
    if not base.is_dir():
        return []
    found: list[Path] = []

    def walk(d: Path, depth: int) -> None:
        if len(found) >= _MAX_SKILLS or depth > _MAX_DEPTH:
            return
        try:
            entries = sorted(d.iterdir())
        except OSError:
            return
        names = {e.name for e in entries}
        is_plugin = (d / ".claude-plugin" / "plugin.json").is_file()
        if is_plugin or "SKILL.md" in names:
            found.append(d)
            return                                   # everything below belongs to this skill / plugin
        for e in entries:
            if e.name in _SKIP_DIRS or e.is_symlink() or not e.is_dir():
                continue
            walk(e, depth + 1)

    walk(base, 0)
    return found


def _minimal_env() -> dict[str, str]:
    """The scanner runs on files nobody has vetted yet: it gets a path and a locale, not this process's
    credentials (cloud keys, ACP_API_KEY, tokens)."""
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
            "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy")
    return {k: os.environ[k] for k in keep if k in os.environ}


def parse_report(data: Any, name: str, path: str) -> SkillScan:
    """Turn one SkillSpector JSON report into a SkillScan. The matched text in each issue is dropped: it can
    be a secret, and the file and line are enough to find it."""
    scan = SkillScan(name=name, path=path)
    if not isinstance(data, dict):
        scan.status, scan.detail = "error", "the report is not a JSON object"
        return scan
    risk = data.get("risk_assessment") if isinstance(data.get("risk_assessment"), dict) else {}
    rec = str(risk.get("recommendation") or "").upper()
    if rec not in RECOMMENDATIONS or data.get("execution_successful") is False:
        scan.status, scan.detail = "error", "the report carries no recommendation"
        return scan
    scan.recommendation = rec
    scan.severity = str(risk.get("severity") or "")[:32]
    try:
        scan.risk_score = max(0, min(100, int(risk.get("score"))))
    except (TypeError, ValueError):
        scan.risk_score = None
    skill = data.get("skill") if isinstance(data.get("skill"), dict) else {}
    scan.name = str(skill.get("name") or name)[:200]
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    scan.tool_version = str(meta.get("skillspector_version") or "")[:40]
    scan.has_executable_scripts = bool(meta.get("has_executable_scripts"))
    comp = data.get("analysis_completeness") if isinstance(data.get("analysis_completeness"), dict) else {}
    scan.complete = bool(comp.get("is_complete"))
    issues = data.get("issues") if isinstance(data.get("issues"), list) else []
    scan.issue_count = len(issues)
    for it in issues[:_MAX_ISSUES]:
        if not isinstance(it, dict):
            continue
        loc = it.get("location") if isinstance(it.get("location"), dict) else {}
        try:
            line = int(loc.get("start_line") or 0)
        except (TypeError, ValueError):
            line = 0
        scan.issues.append(SkillIssue(id=str(it.get("id") or "")[:32], category=str(it.get("category") or "")[:80],
                                      pattern=str(it.get("pattern") or "")[:120],
                                      severity=str(it.get("severity") or "")[:16],
                                      file=str(loc.get("file") or "")[:300], line=line))
    if not scan.complete and scan.recommendation == "SAFE":
        # the tool could not read everything: "safe" would be a claim about files nobody looked at
        scan.recommendation = "CAUTION"
        scan.detail = "the scan was incomplete, so SAFE was lowered to CAUTION"
    return scan


def scan_skill(path: str | os.PathLike, *, tool: str | None = None, timeout_s: float = 180.0,
               use_llm: bool = False) -> SkillScan:
    p = Path(path)
    name = p.name or str(p)
    exe = find_tool(tool)
    if exe is None:
        return SkillScan(name=name, path=str(p), status="not_installed",
                         detail="SkillSpector is not installed (pip install git+https://github.com/NVIDIA/skillspector)")
    if not p.exists():
        return SkillScan(name=name, path=str(p), status="error", detail="the path does not exist")
    with tempfile.TemporaryDirectory(prefix="acp-skillscan-") as tmp:
        out = os.path.join(tmp, "report.json")
        cmd = [exe, "scan", str(p), "--format", "json", "--output", out]
        if not use_llm:
            cmd.append("--no-llm")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, env=_minimal_env(),
                                  stdin=subprocess.DEVNULL, check=False)
        except subprocess.TimeoutExpired:
            return SkillScan(name=name, path=str(p), status="timeout", detail=f"no result after {int(timeout_s)} s")
        except OSError as e:
            return SkillScan(name=name, path=str(p), status="error", detail=f"could not run the tool: {e.strerror}")
        # 0 = SAFE or CAUTION, 1 = DO_NOT_INSTALL, anything else = the tool failed
        if proc.returncode not in (0, 1):
            return SkillScan(name=name, path=str(p), status="error", detail=f"the tool exited with {proc.returncode}")
        try:
            with open(out, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return SkillScan(name=name, path=str(p), status="error", detail="the tool wrote no readable report")
    scan = parse_report(data, name, str(p))
    if scan.status == "scanned" and proc.returncode == 1 and scan.recommendation != "DO_NOT_INSTALL":
        scan.recommendation = "DO_NOT_INSTALL"       # the exit code and the report disagree: take the stricter
        scan.detail = "the tool's exit code said DO_NOT_INSTALL"
    return scan


def scan_skills(root: str | os.PathLike, *, tool: str | None = None, timeout_s: float = 180.0,
                use_llm: bool = False, root_is_skill: bool = True) -> list[SkillScan]:
    """Scan every skill under ``root``. When none is found, ``root`` itself is scanned as one skill (a single
    file, or a folder someone points at on purpose); pass ``root_is_skill=False`` to get an empty list instead,
    which is what a whole-project scan wants."""
    base = Path(root)
    targets = discover_skills(base) if base.is_dir() else []
    if not targets:
        if not root_is_skill:
            return []
        targets = [base]
    return [scan_skill(t, tool=tool, timeout_s=timeout_s, use_llm=use_llm) for t in targets]


def summarise(scans: list[SkillScan]) -> dict[str, Any]:
    order = {r: i for i, r in enumerate(RECOMMENDATIONS)}
    scanned = [s for s in scans if s.status == "scanned"]
    worst = max((s.recommendation for s in scanned), key=lambda r: order.get(r, -1), default="")
    return {"skills": len(scans), "scanned": len(scanned), "unscanned": len(scans) - len(scanned),
            "safe": sum(s.recommendation == "SAFE" for s in scanned),
            "caution": sum(s.recommendation == "CAUTION" for s in scanned),
            "do_not_install": sum(s.recommendation == "DO_NOT_INSTALL" for s in scanned),
            "worst": worst}


def report_dict(root: str, scans: list[SkillScan]) -> dict[str, Any]:
    return {"scan_version": "1.0.0", "root": str(root), "tool": "skillspector", "summary": summarise(scans),
            "skills": [s.to_dict() for s in scans]}


def exit_code(scans: list[SkillScan], fail_on: str = "DO_NOT_INSTALL") -> int:
    if any(s.status != "scanned" for s in scans):
        return 2
    limit = RECOMMENDATIONS.index(fail_on)
    return 1 if any(RECOMMENDATIONS.index(s.recommendation) >= limit for s in scans) else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    root, out, fail_on, use_llm = argv[0], None, "DO_NOT_INSTALL", False
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "-o" and i + 1 < len(argv):
            out, i = argv[i + 1], i + 2
        elif a == "--fail-on" and i + 1 < len(argv):
            fail_on, i = argv[i + 1].upper(), i + 2
        elif a == "--llm":
            use_llm, i = True, i + 1
        else:
            print(f"unknown argument: {a}", file=sys.stderr)
            return 2
    if fail_on not in RECOMMENDATIONS:
        print(f"--fail-on must be one of {', '.join(RECOMMENDATIONS)}", file=sys.stderr)
        return 2
    if not os.path.exists(root):
        print(f"Error: {root} does not exist", file=sys.stderr)
        return 2
    scans = scan_skills(root, use_llm=use_llm)
    for s in scans:
        if s.status == "scanned":
            print(f"  {s.recommendation:15s} score={s.risk_score!s:>3}  issues={s.issue_count:<3} {s.name}  ({s.path})")
        else:
            print(f"  {'NOT SCANNED':15s} {s.status}: {s.detail}  {s.name}  ({s.path})")
    sm = summarise(scans)
    print(f"\n  {sm['skills']} skill(s): {sm['safe']} safe, {sm['caution']} caution, "
          f"{sm['do_not_install']} do-not-install, {sm['unscanned']} not scanned")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(report_dict(root, scans), f, indent=2)
        print(f"  Report saved to: {out}")
    return exit_code(scans, fail_on)


if __name__ == "__main__":
    raise SystemExit(main())
