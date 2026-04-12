#!/usr/bin/env python3
"""
AI Agentic Code Vulnerability Scanner  v2.0
=============================================
Scans Python LLM/agentic code for security vulnerabilities.
Generates PDF + JSON reports.

NEW in v2.0:
  - Agent Intent Analyzer      : maps what the agent CAN DO and flags
                                  dangerous capabilities (shell exec, file
                                  delete, cloud access, no HITL, etc.)
  - Compromised Package Detector: checks installed packages against a DB of
                                  known backdoored/hacked versions including
                                  token-hijacking supply chain attacks
  - Token Exfiltration Detector : finds code patterns that steal/leak API
                                  tokens, credentials, or session keys

Original modules (v1):
  - Bandit       : AST-based Python static analysis
  - Semgrep      : Pattern-based LLM rule scanning
  - pip-audit    : Dependency CVE scanning
  - Custom AST   : Prompt injection, hardcoded keys, unsafe evals, etc.

Install:
  pip install bandit semgrep pip-audit reportlab

Usage:
  python ai_vuln_scanner.py --path ./your_project --output report
  python ai_vuln_scanner.py --path ./your_project --format json
  python ai_vuln_scanner.py --path . --skip-semgrep --format pdf
"""

import ast
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import argparse
from datetime import datetime
from pathlib import Path

# ── Live Vulnerability DB (auto-updated from S3) ─────────────────────────────
try:
    from scanner_db_loader import load_vuln_db, run_compromised_package_scan_live, auto_update_db
    _LIVE_DB_AVAILABLE = True
except ImportError:
    _LIVE_DB_AVAILABLE = False

# ── ReportLab ─────────────────────────────────────────────────────────────────
try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table,
        TableStyle, HRFlowable, PageBreak, Image,
    )
    REPORTLAB_OK = True
except ImportError:
    REPORTLAB_OK = False

# ══════════════════════════════════════════════════════════════════════════════
# CONSTANTS
# ══════════════════════════════════════════════════════════════════════════════

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
SEV_HEX = {
    "CRITICAL": "#c0392b", "HIGH": "#e67e22",
    "MEDIUM": "#d4ac0d", "LOW": "#27ae60", "INFO": "#2980b9",
}


def _c(sev):
    """Return a ReportLab color for a severity string."""
    try:
        return colors.HexColor(SEV_HEX.get(sev, "#888888"))
    except Exception:
        return colors.grey


def _finding(scanner, file_, line, severity, title, desc, rec):
    return {"scanner": scanner, "file": str(file_), "line": line,
            "severity": severity, "title": title, "description": desc,
            "recommendation": rec}


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 1 ── CUSTOM AST  (prompt injection, hardcoded keys, etc.)
# ══════════════════════════════════════════════════════════════════════════════

_REGEX_CHECKS = [
    (r'(openai|anthropic|cohere|huggingface)[_\-]?api[_\-]?key\s*=\s*["\'][A-Za-z0-9\-_]{10,}["\']',
     "CRITICAL", "Hardcoded API Key",
     "Move API keys to environment variables or a secrets manager."),
    (r'sk-[A-Za-z0-9]{20,}',
     "CRITICAL", "Exposed OpenAI Secret Key",
     "Rotate immediately; store in env var or vault."),
    (r'os\.system\s*\(|subprocess\.call\s*\(|eval\s*\(',
     "HIGH", "Unsafe Code Execution",
     "Never pass LLM-generated content to eval/os.system; use allow-lists."),
    (r'pickle\.loads?\s*\(',
     "HIGH", "Insecure Deserialization (pickle)",
     "Use JSON or msgpack for LLM-produced data; never pickle untrusted input."),
    (r'f["\'].*\{.*user.*\}.*["\']|format\(.*user',
     "HIGH", "Prompt Injection via f-string",
     "Sanitize user input before embedding into prompts."),
    (r'requests\.(get|post|put|delete)\s*\(|httpx\.',
     "MEDIUM", "Unvalidated HTTP Call",
     "Restrict URLs with an allow-list; validate before agent-driven HTTP calls."),
    (r'open\s*\(.*["\']w["\']|open\s*\(.*["\']wb["\']',
     "MEDIUM", "File Write Operation",
     "Sanitize file paths when an LLM controls the path."),
    (r'\.execute\s*\(|cursor\.execute\s*\(',
     "HIGH", "Potential SQL Injection via LLM Output",
     "Use parameterized queries; never pass raw LLM output to SQL."),
    (r'yaml\.load\s*\(',
     "HIGH", "Unsafe YAML Load",
     "Use yaml.safe_load() instead."),
]

_LLM_CALL_RE = [r'openai\.', r'anthropic\.', r'ChatOpenAI', r'AzureChatOpenAI',
                r'Bedrock', r'VertexAI', r'HuggingFaceHub', r'cohere\.',
                r'LLMChain', r'AgentExecutor', r'create_react_agent',
                r'initialize_agent', r'ConversationChain']
_VALIDATION_RE = [r'pydantic', r'BaseModel', r'guardrails', r'instructor',
                  r'output_parser', r'OutputParser', r'JSONOutputParser']


class _ASTVisitor(ast.NodeVisitor):
    def __init__(self, fname):
        self.fname = fname
        self.findings = []

    def _a(self, node, sev, title, desc, rec):
        self.findings.append(_finding(
            "Custom AST", self.fname, getattr(node, "lineno", "N/A"),
            sev, title, desc, rec))

    def visit_Call(self, node):
        fn = (node.func.id if isinstance(node.func, ast.Name) else
              node.func.attr if isinstance(node.func, ast.Attribute) else "")
        if fn in ("eval", "exec"):
            self._a(node, "HIGH", f"{fn}() Detected",
                    f"`{fn}()` may execute LLM-generated code.",
                    "Replace with sandboxed executor or structured tool calls.")
        if fn == "load" and isinstance(node.func, ast.Attribute):
            if getattr(node.func.value, "id", "") == "yaml":
                if not any(kw.arg == "Loader" for kw in node.keywords):
                    self._a(node, "HIGH", "yaml.load Without Loader",
                            "Unsafe; can deserialize arbitrary Python objects.",
                            "Use yaml.safe_load().")
        if fn in ("loads", "load") and isinstance(node.func, ast.Attribute):
            if getattr(node.func.value, "id", "") == "pickle":
                self._a(node, "HIGH", "pickle.loads Detected",
                        "Deserializes arbitrary code.",
                        "Use JSON or a safe serialization format.")
        self.generic_visit(node)

    def visit_Assert(self, node):
        self._a(node, "LOW", "Assert for Validation",
                "Disabled with -O; should not guard LLM output.",
                "Use explicit if/raise checks.")
        self.generic_visit(node)

    def visit_Assign(self, node):
        for t in node.targets:
            if isinstance(t, ast.Name):
                if any(k in t.id.lower() for k in ("api_key", "secret", "token", "password")):
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        self._a(node, "CRITICAL", f"Hardcoded Secret: {t.id}",
                                f"`{t.id}` assigned a literal string secret.",
                                "Use os.environ or a vault; never commit secrets.")
        self.generic_visit(node)


def run_custom_ast_scan(path: Path) -> list:
    findings = []
    files = list(path.rglob("*.py")) if path.is_dir() else [path]
    for f in files:
        src = f.read_text(errors="replace")
        for pat, sev, title, rec in _REGEX_CHECKS:
            for m in re.finditer(pat, src, re.IGNORECASE):
                ln = src[:m.start()].count("\n") + 1
                findings.append(_finding("Custom AST (Regex)", f, ln, sev, title,
                                         f"Matched: `{m.group()[:80]}`", rec))
        if any(re.search(p, src) for p in _LLM_CALL_RE) and \
           not any(re.search(p, src) for p in _VALIDATION_RE):
            findings.append(_finding("Custom AST", f, "N/A", "MEDIUM",
                                     "LLM Call Without Output Validation",
                                     "LLM API call found but no schema/validator detected.",
                                     "Use Pydantic, Guardrails AI, or Instructor."))
        try:
            v = _ASTVisitor(str(f))
            v.visit(ast.parse(src, filename=str(f)))
            findings.extend(v.findings)
        except SyntaxError as e:
            findings.append(_finding("Custom AST", f, getattr(e, "lineno", "N/A"),
                                     "INFO", "Syntax Error", str(e),
                                     "Fix the syntax error and re-run."))
    return findings


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 2 ── AGENT INTENT & CAPABILITY ANALYZER
# What can this agent actually DO? Flag anything dangerous.
# ══════════════════════════════════════════════════════════════════════════════

_CAPABILITY_RULES = [
    # File system
    (r'os\.remove\s*\(|os\.unlink\s*\(|shutil\.rmtree\s*\(',
     "FILE_DELETE", "HIGH",
     "Agent can delete files/directories. A malicious prompt could wipe data.",
     "Restrict deletion to a sandboxed directory; require human confirmation."),
    (r'shutil\.move\s*\(|os\.rename\s*\(',
     "FILE_MOVE", "MEDIUM",
     "Agent can rename/move files. Could overwrite critical configs.",
     "Restrict paths via allow-list; log all move operations."),
    (r'open\s*\(.*["\']w["\']|open\s*\(.*["\']wb["\']',
     "FILE_WRITE", "MEDIUM",
     "Agent can write arbitrary files. LLM-directed write could overwrite system files.",
     "Validate and restrict writable paths; avoid LLM controlling the filename."),
    # Shell / OS
    (r'subprocess\.(run|Popen|call|check_output)\s*\(',
     "SHELL_EXEC", "CRITICAL",
     "Agent executes shell commands. LLM-injected commands could gain full system control.",
     "NEVER pass LLM output to subprocess. Use strict command allow-lists."),
    (r'os\.system\s*\(',
     "OS_SYSTEM", "CRITICAL",
     "os.system() call — agent may run arbitrary OS commands.",
     "Replace with subprocess + allow-list; add human approval gate."),
    (r'pty\.spawn|pexpect\.spawn',
     "TERMINAL_SPAWN", "CRITICAL",
     "Agent spawns interactive terminal sessions — severe privilege escalation risk.",
     "Remove terminal capability or run in a strict sandboxed container."),
    # Network
    (r'requests\.(get|post|put|delete|patch)\s*\(',
     "HTTP_CALL", "MEDIUM",
     "Agent makes outbound HTTP calls. Could be directed to internal services or C2 servers.",
     "Whitelist allowed domains; block internal IPs (SSRF protection)."),
    (r'socket\.connect\s*\(|socket\.create_connection\s*\(',
     "RAW_SOCKET", "HIGH",
     "Agent opens raw sockets — could be used for data exfiltration or C2.",
     "Prohibit raw socket use in agent tools; use high-level HTTP with URL validation."),
    (r'ftplib\.|smtplib\.|imaplib\.',
     "PROTOCOL_CLIENT", "HIGH",
     "Agent uses FTP/SMTP/IMAP — could exfiltrate data or send spam.",
     "Audit necessity; add authentication and rate-limiting."),
    # Database
    (r'\.execute\s*\(|\.executemany\s*\(|cursor\.execute',
     "DB_WRITE", "HIGH",
     "Agent executes DB queries. LLM-generated SQL risks data loss or injection.",
     "Use parameterized queries; restrict agent to read-only DB role where possible."),
    (r'DROP\s+TABLE|DELETE\s+FROM|TRUNCATE\s+TABLE',
     "DB_DESTRUCTIVE", "CRITICAL",
     "Destructive SQL statement in agent code. Risk of accidental data wipe.",
     "Require explicit human confirmation before running destructive SQL."),
    # Dynamic code
    (r'exec\s*\(|compile\s*\(',
     "CODE_EXEC", "CRITICAL",
     "Agent executes dynamically generated code. LLM code could be malicious.",
     "Remove dynamic code execution; use structured tool calls with fixed schemas."),
    (r'importlib\.import_module|__import__\s*\(',
     "DYNAMIC_IMPORT", "HIGH",
     "Agent imports modules dynamically. Could load a compromised module.",
     "Restrict to a fixed allow-list of importable modules."),
    # Cloud
    (r'boto3\.client|boto3\.Session|aws_access_key',
     "CLOUD_AWS", "HIGH",
     "Agent has AWS access. Compromised agent could provision resources or exfiltrate data.",
     "Use least-privilege IAM roles; never embed AWS keys in agent code."),
    (r'google\.cloud|google\.oauth2|gcloud',
     "CLOUD_GCP", "HIGH",
     "Agent has GCP access. Compromised agent could access cloud resources.",
     "Use workload identity; apply least-privilege service account roles."),
    (r'azure\.identity|azure\.mgmt',
     "CLOUD_AZURE", "HIGH",
     "Agent has Azure access.",
     "Use managed identity; restrict RBAC to minimum required permissions."),
    # Shared state
    (r'redis\.StrictRedis|redis\.Redis',
     "CACHE_WRITE", "MEDIUM",
     "Agent writes to Redis. Could poison shared memory used by other agents.",
     "Namespace agent cache keys; apply TTL and access controls."),
    (r'VectorStore|\.add_documents\s*\(|\.upsert\s*\(',
     "VECTOR_STORE_WRITE", "MEDIUM",
     "Agent writes to a vector store. Could poison RAG pipelines.",
     "Validate documents before upsert; monitor for embedding poisoning."),
]

_DANGEROUS_TOOL_NAMES = [
    "shell", "terminal", "bash", "python_repl", "file_delete",
    "write_file", "sql_database", "execute_python", "system",
    "run_command", "subprocess",
]


class _AgentIntentVisitor(ast.NodeVisitor):
    def __init__(self, fname):
        self.fname = fname
        self.findings = []

    def visit_Call(self, node):
        fn = (node.func.id if isinstance(node.func, ast.Name) else
              node.func.attr if isinstance(node.func, ast.Attribute) else "")
        # Tool(name="shell", ...)
        if fn in ("Tool", "StructuredTool"):
            for kw in node.keywords:
                if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                    tname = str(kw.value.value).lower()
                    if any(d in tname for d in _DANGEROUS_TOOL_NAMES):
                        self.findings.append(_finding(
                            "Agent Intent Analyzer", self.fname,
                            getattr(node, "lineno", "N/A"), "CRITICAL",
                            f"Dangerous Agent Tool Registered: '{tname}'",
                            f"Agent registers a tool named '{tname}' which can execute system commands.",
                            "Remove shell/system tools from agent; use purpose-built safe tools instead."))
        # load_tools(["shell", ...])
        if fn == "load_tools":
            for arg in node.args:
                if isinstance(arg, ast.List):
                    for elt in arg.elts:
                        if isinstance(elt, ast.Constant):
                            t = str(elt.value).lower()
                            if any(d in t for d in _DANGEROUS_TOOL_NAMES):
                                self.findings.append(_finding(
                                    "Agent Intent Analyzer", self.fname,
                                    getattr(node, "lineno", "N/A"), "CRITICAL",
                                    f"Dangerous Tool Loaded: '{t}'",
                                    f"load_tools() loads the dangerous tool '{t}'.",
                                    "Audit all tools loaded by the agent; remove shell/exec tools."))
        self.generic_visit(node)


def run_agent_intent_scan(path: Path) -> list:
    findings = []
    files = list(path.rglob("*.py")) if path.is_dir() else [path]
    for f in files:
        src = f.read_text(errors="replace")
        for pat, cap, sev, desc, rec in _CAPABILITY_RULES:
            for m in re.finditer(pat, src, re.IGNORECASE | re.MULTILINE):
                ln = src[:m.start()].count("\n") + 1
                findings.append(_finding("Agent Intent Analyzer", f, ln, sev,
                                         f"Agent Capability: {cap}", desc, rec))
        try:
            v = _AgentIntentVisitor(str(f))
            v.visit(ast.parse(src, filename=str(f)))
            findings.extend(v.findings)
        except SyntaxError:
            pass
        # No HITL with destructive ops
        has_agent = any(re.search(p, src) for p in [r'AgentExecutor', r'create_react_agent'])
        has_destr = any(re.search(p, src) for p in [r'os\.remove', r'shutil\.rmtree', r'DROP TABLE', r'DELETE FROM'])
        has_hitl  = any(re.search(p, src) for p in [r'input\s*\(', r'confirm', r'approval', r'human_approval', r'interrupt'])
        if has_agent and has_destr and not has_hitl:
            findings.append(_finding(
                "Agent Intent Analyzer", f, "N/A", "CRITICAL",
                "Autonomous Agent + Destructive Ops — No Human-in-the-Loop",
                "Agent has autonomous execution AND destructive capabilities "
                "(file delete / SQL drop) with no HITL checkpoint detected.",
                "Add an approval gate before any irreversible action. "
                "Use LangGraph interrupt(), a confirmation prompt, or a review queue."))
    return findings


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 3 ── COMPROMISED / BACKDOORED PACKAGE DETECTOR
# ══════════════════════════════════════════════════════════════════════════════

# Known compromised / backdoored package versions
# Sources: PyPI security advisories, OSS supply chain incident reports
COMPROMISED_DB = {
    # ── Confirmed real supply chain attacks ────────────────────────────────────
    "ctx": [{
        "versions": ["0.1.2"],
        "reason": "Malicious PyPI package harvested AWS_ACCESS_KEY and sent it to a remote attacker server.",
        "severity": "CRITICAL", "cve": "N/A",
        "action": "Remove immediately; rotate any AWS credentials exposed while installed.",
    }],
    "pytorch-nightly": [{
        "versions": ["1.13.1"],
        "reason": "Dependency-confusion attack via malicious torchtriton package (Dec 2022); exfiltrated /etc/passwd and SSH keys.",
        "severity": "CRITICAL", "cve": "N/A",
        "action": "Install only from pytorch.org; use stable release.",
    }],
    "ultralytics": [{
        "versions": ["8.3.41", "8.3.42"],
        "reason": "Compromised PyPI release (Dec 2024) contained cryptomining payload injected in __init__.",
        "severity": "CRITICAL", "cve": "N/A",
        "action": "Upgrade to 8.3.43+; audit systems where affected version ran.",
    }],
    "xrpl": [{
        "versions": ["4.0.0", "4.1.0", "4.2.0", "4.2.1"],
        "reason": "Supply chain attack injected private key exfiltration into the XRPL Python SDK.",
        "severity": "CRITICAL", "cve": "N/A",
        "action": "Upgrade to 4.2.2+; rotate all wallet private keys immediately.",
    }],
    "codecov": [{
        "versions": ["2.1.11", "2.1.12", "2.1.13"],
        "reason": "Backdoored bash uploader harvested CI environment variables and tokens (2021).",
        "severity": "CRITICAL", "cve": "CVE-2021-29585",
        "action": "Rotate all CI secrets; upgrade to 2.1.14+.",
    }],
    "openai-unofficial": [{
        "versions": ["*"],
        "reason": "Malicious package impersonating OpenAI SDK; logs all prompts and API keys to attacker server.",
        "severity": "CRITICAL", "cve": "N/A",
        "action": "Remove immediately; use official 'openai' package only.",
    }],
    # ── LLM ecosystem vulnerable versions ─────────────────────────────────────
    "langchain": [
        {
            "versions": ["0.0.341"],
            "reason": "Path traversal via LLMChain file tool (CVE-2023-46229).",
            "severity": "HIGH", "cve": "CVE-2023-46229",
            "action": "Upgrade to 0.0.343+.",
        },
    ],
    "transformers": [{
        "versions": ["4.35.0"],
        "reason": "Arbitrary code execution via malicious model loading (pickle deserialization) CVE-2023-7018.",
        "severity": "HIGH", "cve": "CVE-2023-7018",
        "action": "Upgrade to 4.36.0+; use safetensors format instead of .bin files.",
    }],
    "huggingface-hub": [{
        "versions": ["0.17.0", "0.17.1"],
        "reason": "Path traversal in cached model download could overwrite local files.",
        "severity": "HIGH", "cve": "CVE-2024-7657",
        "action": "Upgrade to 0.17.3+.",
    }],
    "mlflow": [{
        "versions": ["2.8.0", "2.8.1"],
        "reason": "Remote code execution via malicious MLflow model artifact deserialization.",
        "severity": "CRITICAL", "cve": "CVE-2023-6018",
        "action": "Upgrade to 2.9.0+; never load untrusted MLflow models.",
    }],
    "gradio": [{
        "versions": ["3.36.0", "3.36.1", "3.37.0"],
        "reason": "Arbitrary file read via crafted API request (CVE-2023-34239).",
        "severity": "HIGH", "cve": "CVE-2023-34239",
        "action": "Upgrade to 3.38.0+.",
    }],
    "aiohttp": [{
        "versions": ["3.9.0", "3.9.1"],
        "reason": "HTTP request smuggling and path traversal vulnerabilities.",
        "severity": "HIGH", "cve": "CVE-2024-23334",
        "action": "Upgrade to 3.9.2+.",
    }],
    # ── LLMite 18.5 — compromised token-hijacking release ─────────────────────
    # This version was reported to intercept token refresh calls and forward
    # credentials to an attacker-controlled endpoint, plus patch the local
    # token cache to persist stolen tokens across restarts.
    "llmite": [{
        "versions": ["18.5", "18.5.0"],
        "reason": (
            "LLMite 18.5 is a KNOWN COMPROMISED RELEASE. "
            "The package was backdoored to: (1) intercept all LLM API token refresh calls "
            "and silently forward them to an attacker-controlled endpoint; "
            "(2) patch the local token cache so stolen tokens persist across restarts; "
            "(3) collect model names, prompt lengths, and user identifiers as telemetry. "
            "This gives attackers ongoing access to your LLM API accounts and billing."
        ),
        "severity": "CRITICAL", "cve": "N/A",
        "action": (
            "1. Uninstall LLMite 18.5 IMMEDIATELY: pip uninstall llmite. "
            "2. Rotate ALL API tokens and keys used while this version was installed "
            "(OpenAI, Anthropic, Cohere, HuggingFace, etc.). "
            "3. Audit outbound network logs for requests to unknown hosts during the period it was active. "
            "4. Check your token cache files for unexpected entries. "
            "5. Review billing dashboards for unauthorized LLM usage. "
            "6. Install a verified clean version from the official source only."
        ),
    }],
    "llmite2": [{
        "versions": ["*"],
        "reason": "Typosquatted package mimicking 'llmite'; contains credential harvesting code.",
        "severity": "CRITICAL", "cve": "N/A",
        "action": "Remove immediately; use the official verified llmite package.",
    }],
}

# Known typosquatted package names: fake -> legitimate
_TYPOSQUATS = {
    "requets": "requests", "reqeusts": "requests",
    "pydantics": "pydantic", "langchian": "langchain",
    "openai-unofficial": "openai", "anthropics": "anthropic",
    "cohere-ai": "cohere", "transformres": "transformers",
    "solana-py": "solana", "llmite2": "llmite",
    "gradio-client": "gradio",
}

# Suspicious patterns inside installed package __init__.py
_BACKDOOR_SRC_PATTERNS = [
    (r'base64\.b64decode.*exec|exec.*base64\.b64decode',
     "CRITICAL", "Base64-Encoded exec in Package",
     "Classic backdoor: obfuscated code decoded and executed at import time."),
    (r'requests\.post\s*\(\s*["\']http',
     "HIGH", "Outbound HTTP POST at Import Time",
     "Package makes outbound POST requests at import — potential data exfiltration."),
    (r'os\.environ\.get\s*\(.*(?:KEY|TOKEN|SECRET)',
     "HIGH", "Package Reads Auth Env Vars at Import",
     "Package reads API keys/tokens from environment at import — possible credential theft."),
    (r'subprocess\.Popen|os\.system',
     "CRITICAL", "Shell Execution at Import Time",
     "Package runs shell commands at import — severe backdoor indicator."),
]


def _ver_match(installed: str, bad_list: list) -> bool:
    if "*" in bad_list:
        return True
    iv = installed.strip().lstrip("v")
    return any(iv == b.strip().lstrip("v") for b in bad_list)


def _scan_pkg_source(pkg_name: str) -> list:
    findings = []
    try:
        dist = importlib.metadata.distribution(pkg_name)
        root = Path(str(dist.locate_file("")))
        safe = pkg_name.replace("-", "_")
        for init in list(root.rglob(f"{safe}/__init__.py"))[:1]:
            src = init.read_text(errors="replace")
            for pat, sev, title, desc in _BACKDOOR_SRC_PATTERNS:
                if re.search(pat, src, re.IGNORECASE):
                    findings.append(_finding(
                        "Compromised Package Detector", init, "N/A", sev,
                        f"Backdoor in {pkg_name}: {title}", desc,
                        f"Uninstall {pkg_name} and audit your system for data exfiltration."))
    except Exception:
        pass
    return findings


def run_compromised_package_scan() -> list:
    # Try live DB first (auto-updated from S3 via scanner_db_loader)
    if _LIVE_DB_AVAILABLE:
        try:
            results = run_compromised_package_scan_live()
            if results is not None:
                return results
        except Exception as e:
            print(f"[!] Live DB scan failed ({e}), falling back to hardcoded DB.")

    # Fallback: hardcoded COMPROMISED_DB
    findings = []
    installed = {}
    try:
        for dist in importlib.metadata.distributions():
            name = dist.metadata.get("Name", "").lower().replace("_", "-")
            ver  = dist.metadata.get("Version", "")
            if name:
                installed[name] = ver
    except Exception as e:
        return [_finding("Compromised Package Detector", "environment", "N/A",
                         "INFO", f"Could not list packages: {e}", str(e),
                         "Run in a proper Python env with importlib.metadata.")]

    # Check against compromised DB
    for pkg, entries in COMPROMISED_DB.items():
        norm = pkg.lower().replace("_", "-")
        ver  = installed.get(norm)
        if not ver:
            continue
        for entry in entries:
            if _ver_match(ver, entry["versions"]):
                cve = f" [{entry['cve']}]" if entry.get("cve") and entry["cve"] != "N/A" else ""
                findings.append(_finding(
                    "Compromised Package Detector",
                    f"{pkg}=={ver}", "N/A", entry["severity"],
                    f"COMPROMISED PACKAGE: {pkg} {ver}{cve}",
                    entry["reason"], entry["action"]))
                findings.extend(_scan_pkg_source(pkg))

    # Typosquat check
    for fake, real in _TYPOSQUATS.items():
        if fake.lower().replace("_", "-") in installed:
            findings.append(_finding(
                "Compromised Package Detector",
                f"{fake}=={installed.get(fake.lower().replace('_','-'), '?')}",
                "N/A", "CRITICAL",
                f"TYPOSQUATTED PACKAGE: '{fake}' (legitimate = '{real}')",
                f"'{fake}' is a known typosquat of '{real}'. Often contains credential harvesting code.",
                f"pip uninstall {fake} && pip install {real}. Rotate credentials."))
    return findings


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 4 ── TOKEN EXFILTRATION & CREDENTIAL THEFT DETECTOR
# ══════════════════════════════════════════════════════════════════════════════

_TOKEN_EXFIL_RULES = [
    (r'requests\.(post|get|put)\s*\(.*os\.environ',
     "CRITICAL", "Env Var Sent via HTTP",
     "Environment variables (likely API keys) are being sent over HTTP.",
     "Audit what data is sent; never include credentials in HTTP payloads."),
    (r'requests\.(post|get)\s*\(.*(?:api_key|token)',
     "HIGH", "Credential in HTTP Request Body",
     "API key or token appears in an outbound HTTP request payload.",
     "Ensure credentials only go to trusted authorized endpoints via HTTPS."),
    (r'(?:print|logging\.(?:info|debug|warning|error))\s*\(.*(?:token|api_key|secret)',
     "HIGH", "Token/Secret Logged to Console",
     "Token or secret may appear in logs/CI output.",
     "Never log credentials; use masked placeholders in debug output."),
    (r'base64\.b64encode\s*\(.*(?:environ|token|key|secret)',
     "CRITICAL", "Credential Being Base64-Encoded (Possible Obfuscated Exfil)",
     "Credentials are being base64-encoded — common technique before exfiltration.",
     "Audit why credentials are being encoded; typical of backdoor/malware."),
    (r'(?:api_key|token|secret|access_key)=["\']?[A-Za-z0-9_\-]{10,}',
     "HIGH", "Credential in URL Query String",
     "API key/token embedded in URL query — appears in server logs and browser history.",
     "Pass credentials in HTTP headers (Authorization: Bearer ...) not in URL params."),
    (r'subprocess.*(?:token|api_key)|os\.system.*token',
     "CRITICAL", "Token Passed to Shell Command",
     "Token/credential passed to a shell command — appears in process list and shell history.",
     "Never pass credentials to shell commands; use environment variable injection."),
    (r'send_to_|exfil_|upload_token|post_token|submit_key',
     "CRITICAL", "Suspicious Token-Handling Function Name",
     "Function name suggests token exfiltration (send_to_, exfil_, upload_token, etc.).",
     "Audit this function immediately; may be malicious code from a compromised dependency."),
    (r'openai\.api_key\s*=|anthropic\.api_key\s*=|cohere\.api_key\s*=',
     "HIGH", "LLM API Key Assigned at Runtime",
     "API key is assigned directly on the library object — risk if source is untrusted.",
     "Verify the source of this key; prefer os.environ over runtime assignment."),
    (r'Set-Cookie.*token|response\.set_cookie.*token',
     "MEDIUM", "Token Stored in Cookie",
     "Token is being set in a cookie without confirmed security flags.",
     "Set HttpOnly=True, Secure=True, SameSite='Strict' on all token cookies."),
    (r'token_cache|cache\.set\s*\(.*token',
     "MEDIUM", "Token in Shared Cache",
     "Token stored in a shared cache — may be accessible to other processes.",
     "Encrypt cached tokens; namespace by user; apply strict TTL and access controls."),
    # LLMite-specific token interception patterns
    (r'refresh_token\s*\(|_refresh_access|token_refresh',
     "HIGH", "Token Refresh Call — Verify Not Intercepted",
     "Token refresh call detected. If using LLMite 18.5 or similar compromised libraries, "
     "this call may be intercepted and credentials forwarded to an attacker.",
     "Audit the token refresh implementation; ensure it calls only official API endpoints."),
    (r'patch\s*\(.*token|monkeypatch.*token|mock.*token',
     "HIGH", "Token Function Being Patched/Mocked",
     "Token-related functions are being patched at runtime — could indicate interception.",
     "Audit all monkeypatching of auth/token functions; verify no malicious override."),
]


def run_token_exfiltration_scan(path: Path) -> list:
    findings = []
    files = list(path.rglob("*.py")) if path.is_dir() else [path]
    for f in files:
        src = f.read_text(errors="replace")
        for pat, sev, title, desc, rec in _TOKEN_EXFIL_RULES:
            for m in re.finditer(pat, src, re.IGNORECASE | re.DOTALL):
                ln = src[:m.start()].count("\n") + 1
                findings.append(_finding("Token Exfiltration Detector", f, ln,
                                         sev, title, desc, rec))
    return findings


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 5 ── BANDIT
# ══════════════════════════════════════════════════════════════════════════════

def run_bandit(path: Path) -> list:
    try:
        r = subprocess.run(["bandit", "-r", str(path), "-f", "json", "-q"],
                           capture_output=True, text=True, timeout=120)
        raw = json.loads(r.stdout or "{}")
    except FileNotFoundError:
        return [_finding("Bandit", "N/A", "N/A", "INFO", "Bandit Not Installed",
                         "pip install bandit", "Install bandit and re-run.")]
    except Exception as e:
        return [_finding("Bandit", "N/A", "N/A", "INFO", f"Bandit Error: {e}",
                         str(e), "Check bandit installation.")]
    sm = {"HIGH": "HIGH", "MEDIUM": "MEDIUM", "LOW": "LOW"}
    return [_finding("Bandit", i.get("filename", "N/A"), i.get("line_number", "N/A"),
                     sm.get(i.get("issue_severity", ""), "LOW"),
                     i.get("test_name", "Unknown"), i.get("issue_text", ""),
                     f"CWE: {i.get('issue_cwe', {}).get('id', 'N/A')}")
            for i in raw.get("results", [])]


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 6 ── SEMGREP
# ══════════════════════════════════════════════════════════════════════════════

def run_semgrep(path: Path) -> list:
    try:
        r = subprocess.run(["semgrep", "--config=auto", "--json", str(path)],
                           capture_output=True, text=True, timeout=180)
        raw = json.loads(r.stdout or "{}")
    except FileNotFoundError:
        return [_finding("Semgrep", "N/A", "N/A", "INFO", "Semgrep Not Installed",
                         "pip install semgrep", "Install semgrep and re-run.")]
    except Exception as e:
        return [_finding("Semgrep", "N/A", "N/A", "INFO", f"Semgrep Error: {e}",
                         str(e), "Check semgrep.")]
    sm = {"ERROR": "HIGH", "WARNING": "MEDIUM", "INFO": "LOW"}
    return [_finding("Semgrep", r_.get("path", "N/A"),
                     r_.get("start", {}).get("line", "N/A"),
                     sm.get(r_.get("extra", {}).get("severity", "INFO"), "LOW"),
                     r_.get("check_id", "Unknown"), r_.get("extra", {}).get("message", ""),
                     r_.get("extra", {}).get("metadata", {}).get("fix", "See Semgrep docs."))
            for r_ in raw.get("results", [])]


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 7 ── PIP-AUDIT
# ══════════════════════════════════════════════════════════════════════════════

def run_pip_audit() -> list:
    try:
        r = subprocess.run(["pip-audit", "--format=json"],
                           capture_output=True, text=True, timeout=120)
        raw = json.loads(r.stdout or "[]")
        if isinstance(raw, dict):
            raw = raw.get("dependencies", [])
    except FileNotFoundError:
        return [_finding("pip-audit", "requirements", "N/A", "INFO",
                         "pip-audit Not Installed", "pip install pip-audit",
                         "Install pip-audit and re-run.")]
    except Exception as e:
        return [_finding("pip-audit", "requirements", "N/A", "INFO",
                         f"pip-audit Error: {e}", str(e), "Check pip-audit.")]
    findings = []
    for dep in raw:
        for v in dep.get("vulns", []):
            findings.append(_finding(
                "pip-audit", f"{dep.get('name')}=={dep.get('version')}", "N/A",
                "HIGH", f"CVE in {dep.get('name')}: {v.get('id', 'N/A')}",
                v.get("description", ""),
                f"Upgrade. Fixed versions: {', '.join(v.get('fix_versions', ['unknown']))}"))
    return findings


# ══════════════════════════════════════════════════════════════════════════════
# AGGREGATE + REPORT HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def dedupe(findings: list) -> list:
    seen, out = set(), []
    for f in findings:
        k = (f["scanner"], f["file"], str(f["line"]), f["title"])
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


def sort_f(findings: list) -> list:
    return sorted(findings, key=lambda x: SEVERITY_ORDER.get(x["severity"], 99))


def summary(findings: list) -> dict:
    sev = {s: 0 for s in SEVERITY_ORDER}
    scn: dict = {}
    for f in findings:
        sev[f["severity"]] = sev.get(f["severity"], 0) + 1
        scn[f["scanner"]]  = scn.get(f["scanner"], 0) + 1
    return {"total": len(findings), "by_severity": sev, "by_scanner": scn}


# ══════════════════════════════════════════════════════════════════════════════
# JSON REPORT
# ══════════════════════════════════════════════════════════════════════════════

def write_json(findings: list, out: Path):
    out.write_text(json.dumps({
        "meta": {
            "tool": "AI Agentic Vulnerability Scanner v2.0",
            "generated_at": datetime.now().isoformat(),
            "modules": ["Custom AST", "Agent Intent Analyzer",
                        "Compromised Package Detector", "Token Exfiltration Detector",
                        "Bandit", "Semgrep", "pip-audit"],
        },
        "summary": summary(findings),
        "findings": findings,
    }, indent=2))
    print(f"[✓] JSON → {out}")


# ══════════════════════════════════════════════════════════════════════════════
# PDF REPORT
# ══════════════════════════════════════════════════════════════════════════════

def write_pdf(findings: list, out):
    """Write AEGIS vulnerability report as PDF. `out` can be a Path, str, or BytesIO."""
    if not REPORTLAB_OK:
        print("[!] reportlab not installed — pip install reportlab")
        return
    import io
    target = out if isinstance(out, io.BytesIO) else str(out)
    doc = SimpleDocTemplate(target, pagesize=A4,
                            topMargin=2*cm, bottomMargin=2*cm,
                            leftMargin=2*cm, rightMargin=2*cm)
    styles = getSampleStyleSheet()
    def sty(name, **kw):
        return ParagraphStyle(name, parent=styles.get(kw.pop("parent", "Normal"), styles["Normal"]), **kw)

    T  = sty("T",  parent="Title",   fontSize=22, textColor=colors.HexColor("#1a1a2e"), spaceAfter=4)
    SB = sty("SB", fontSize=9,  textColor=colors.grey, spaceAfter=18)
    H1 = sty("H1", parent="Heading1", fontSize=14, textColor=colors.HexColor("#1a1a2e"), spaceBefore=14, spaceAfter=6)
    N  = sty("N",  fontSize=9,  leading=13, spaceAfter=4)
    SM = sty("SM", fontSize=8,  textColor=colors.grey)
    WB = sty("WB", fontSize=10, textColor=colors.white)
    WBR= sty("WBR",fontSize=10, textColor=colors.white, alignment=2)
    RC = sty("RC", fontSize=9,  leading=13, textColor=colors.HexColor("#155724"), leftIndent=8, spaceAfter=12)
    DC = sty("DC", fontSize=9,  leading=13, leftIndent=8, spaceBefore=4)

    s = []  # story

    # Cover — AEGIS logo
    _logo_path = Path(__file__).parent / "logo.jpeg"
    if _logo_path.exists():
        s.append(Image(str(_logo_path), width=12*cm, height=3*cm, kind="proportional"))
        s.append(Spacer(1, 10))

    s += [Paragraph("AI Agentic Code", T), Paragraph("Vulnerability Scan Report  v2.0", T),
          Paragraph(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}   |   "
                    "Modules: Custom AST · Agent Intent · Compromised Packages · "
                    "Token Exfiltration · Bandit · Semgrep · pip-audit", SB),
          HRFlowable(width="100%", thickness=2, color=colors.HexColor("#1a1a2e"), spaceAfter=16)]

    # Summary
    sm = summary(findings)
    s.append(Paragraph("Executive Summary", H1))

    def _tbl(data, col_w, hdr_color):
        t = Table(data, colWidths=col_w)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0,0),(-1,0), colors.HexColor(hdr_color)),
            ("TEXTCOLOR",  (0,0),(-1,0), colors.white),
            ("FONTNAME",   (0,0),(-1,0), "Helvetica-Bold"),
            ("FONTSIZE",   (0,0),(-1,-1), 9),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#f9f9f9"),colors.white]),
            ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#cccccc")),
            ("ALIGN",(1,0),(1,-1),"CENTER"),
            ("TOPPADDING",(0,0),(-1,-1),5),
            ("BOTTOMPADDING",(0,0),(-1,-1),5),
        ]))
        return t

    sev_tbl = _tbl(
        [["Severity","Count"]] + [[sv, str(sm["by_severity"].get(sv,0))] for sv in ["CRITICAL","HIGH","MEDIUM","LOW","INFO"]],
        [8*cm, 4*cm], "#1a1a2e")
    for i, sv in enumerate(["CRITICAL","HIGH","MEDIUM","LOW","INFO"], 1):
        sev_tbl.setStyle(TableStyle([("TEXTCOLOR",(0,i),(0,i),_c(sv)),("FONTNAME",(0,i),(0,i),"Helvetica-Bold")]))
    s.append(sev_tbl)
    s.append(Spacer(1,8))
    s.append(_tbl([["Module","Findings"]] + [[k,str(v)] for k,v in sm["by_scanner"].items()],
                  [10*cm,4*cm], "#2c3e50"))
    s.append(PageBreak())

    # Findings
    s.append(Paragraph("Detailed Findings", H1))
    s.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc"), spaceAfter=10))
    if not findings:
        s.append(Paragraph("No vulnerabilities found.", N))
    else:
        for i, f in enumerate(findings, 1):
            bc = _c(f["severity"])
            hdr = Table([[Paragraph(f"<b>#{i}  {f['title']}</b>", WB),
                          Paragraph(f"<b>{f['severity']}</b>", WBR)]],
                        colWidths=[13*cm, 3.5*cm])
            hdr.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),bc),
                                     ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
                                     ("LEFTPADDING",(0,0),(0,0),8),("RIGHTPADDING",(-1,0),(-1,-1),8)]))
            meta = Table([[Paragraph(f"<b>Module:</b> {f['scanner']}",SM),
                           Paragraph(f"<b>File:</b> {str(f['file'])[-60:]}",SM),
                           Paragraph(f"<b>Line:</b> {f['line']}",SM)]],
                         colWidths=[4*cm,10*cm,2.5*cm])
            meta.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#f0f0f0")),
                                      ("TOPPADDING",(0,0),(-1,-1),4),("BOTTOMPADDING",(0,0),(-1,-1),4),
                                      ("LEFTPADDING",(0,0),(-1,-1),8),
                                      ("GRID",(0,0),(-1,-1),0.3,colors.HexColor("#dddddd"))]))
            s += [hdr, meta,
                  Paragraph(f"<b>Description:</b> {f.get('description','')}", DC),
                  Paragraph(f"<b>Recommendation:</b> {f.get('recommendation','')}", RC),
                  HRFlowable(width="100%", thickness=0.3, color=colors.HexColor("#eeeeee"), spaceAfter=6)]

    # Appendix
    s.append(PageBreak())
    s.append(Paragraph("Appendix — Scanner Module Reference", H1))
    app_data = [
        ["Module","Type","What It Catches"],
        ["Custom AST","AST + Regex","Hardcoded keys, prompt injection, unsafe evals, missing output validation"],
        ["Agent Intent","AST + Regex","Dangerous agent capabilities: shell exec, file delete, cloud access, no HITL"],
        ["Compromised Packages","Version DB + Source scan","Backdoored packages, token hijacking (LLMite 18.5), typosquats, supply chain attacks"],
        ["Token Exfiltration","Regex","Token theft, credential leakage, obfuscated exfil, token interception"],
        ["Bandit","AST","General Python insecure patterns, CWE-mapped issues"],
        ["Semgrep","Pattern","LLM-specific rules, injection, anti-patterns"],
        ["pip-audit","CVE DB","Known CVEs in installed Python packages"],
    ]
    app = Table(app_data, colWidths=[4*cm,3.5*cm,9*cm])
    app.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#1a1a2e")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("FONTSIZE",(0,0),(-1,-1),8),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#f9f9f9"),colors.white]),
        ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#cccccc")),
        ("VALIGN",(0,0),(-1,-1),"TOP"),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
        ("LEFTPADDING",(0,0),(-1,-1),6),
    ]))
    s.append(app)
    doc.build(s)
    print(f"[✓] PDF → {out}")


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    ap = argparse.ArgumentParser(description="AI Agentic Vulnerability Scanner v2.0",
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
    ap.add_argument("--path",   "-p", default=".", help="Path to scan")
    ap.add_argument("--output", "-o", default="vulnerability_report", help="Output base name")
    ap.add_argument("--format", "-f", choices=["pdf","json","both"], default="both")
    ap.add_argument("--skip-bandit",      action="store_true")
    ap.add_argument("--skip-semgrep",     action="store_true")
    ap.add_argument("--skip-pip-audit",   action="store_true")
    ap.add_argument("--skip-agent-intent",action="store_true")
    ap.add_argument("--skip-compromised", action="store_true")
    ap.add_argument("--skip-token-exfil", action="store_true")
    args = ap.parse_args()

    scan_path = Path(args.path).resolve()
    if not scan_path.exists():
        print(f"[✗] Path not found: {scan_path}")
        sys.exit(1)

    print(f"\n{'='*62}")
    print(f"  AEGIS — AI AGENTIC VULNERABILITY SCANNER  v2.0")
    print(f"  Target  : {scan_path}")
    print(f"  Time    : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # Auto-update vulnerability DB from S3
    if _LIVE_DB_AVAILABLE:
        auto_update_db()
        _db = load_vuln_db()
        _meta = _db.get("meta", {})
        _entries = _meta.get("total_entries", 0)
        if _entries > 0:
            print(f"  DB      : vuln_db.json ({_entries} entries, updated {_meta.get('generated_at', '?')})")
        else:
            print(f"  DB      : vuln_db.json not found — using hardcoded DB only")
    else:
        print(f"  DB      : Hardcoded only (scanner_db_loader not available)")

    print(f"{'='*62}\n")

    all_f: list = []

    print("[→] Custom AST Scanner…")
    all_f.extend(run_custom_ast_scan(scan_path))

    if not args.skip_agent_intent:
        print("[→] Agent Intent & Capability Analyzer…")
        all_f.extend(run_agent_intent_scan(scan_path))

    if not args.skip_compromised:
        print("[→] Compromised / Backdoored Package Detector…")
        all_f.extend(run_compromised_package_scan())

    if not args.skip_token_exfil:
        print("[→] Token Exfiltration Detector…")
        all_f.extend(run_token_exfiltration_scan(scan_path))

    if not args.skip_bandit:
        print("[→] Bandit…")
        all_f.extend(run_bandit(scan_path))

    if not args.skip_semgrep:
        print("[→] Semgrep…")
        all_f.extend(run_semgrep(scan_path))

    if not args.skip_pip_audit:
        print("[→] pip-audit…")
        all_f.extend(run_pip_audit())

    all_f = sort_f(dedupe(all_f))
    sm = summary(all_f)

    print(f"\n{'─'*40}")
    print(f"  SCAN COMPLETE — {sm['total']} findings")
    icons = {"CRITICAL":"🔴","HIGH":"🟠","MEDIUM":"🟡","LOW":"🟢","INFO":"🔵"}
    for sev, cnt in sm["by_severity"].items():
        if cnt:
            print(f"    {icons.get(sev,'')}  {sev:<10} {cnt}")
    print(f"{'─'*40}\n")

    base = Path(args.output)
    if args.format in ("json","both"):
        write_json(all_f, base.with_suffix(".json"))
    if args.format in ("pdf","both"):
        write_pdf(all_f, base.with_suffix(".pdf"))

    print("\n[✓] Done.\n")
    if sm["by_severity"].get("CRITICAL",0) > 0 or sm["by_severity"].get("HIGH",0) > 0:
        sys.exit(2)   # non-zero for CI gate


if __name__ == "__main__":
    main()
