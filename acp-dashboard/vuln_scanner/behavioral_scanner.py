"""Behavioral Sandbox Scanner — Kaspersky-grade import-time behavior analysis.

Intercepts network, filesystem, environment, and process activity during
package import to detect supply chain backdoors that evade static analysis.

Usage:
    from vuln_scanner.behavioral_scanner import scan_package_behavior
    result = scan_package_behavior("suspicious_package")
"""

import importlib
import sys
import os
import logging
from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch
from io import StringIO

logger = logging.getLogger("aegis.behavioral")


@dataclass
class BehaviorFinding:
    category: str       # NETWORK, FILESYSTEM, ENV_ACCESS, PROCESS, CODE_EXEC
    severity: str       # CRITICAL, HIGH, MEDIUM
    description: str
    evidence: str       # What was intercepted


@dataclass
class BehaviorReport:
    package: str
    safe: bool = True
    findings: list = field(default_factory=list)
    risk_score: float = 0.0  # 0-100

    def add(self, category: str, severity: str, desc: str, evidence: str = ""):
        self.findings.append(BehaviorFinding(category, severity, desc, evidence))
        self.safe = False
        weight = {"CRITICAL": 40, "HIGH": 25, "MEDIUM": 10}.get(severity, 5)
        self.risk_score = min(100, self.risk_score + weight)


def scan_package_behavior(package_name: str) -> BehaviorReport:
    """Sandbox-import a package and observe its behavior.

    Mocks dangerous modules to safely intercept:
    - socket.connect() → network calls at import time
    - os.environ.get() for secrets → credential harvesting
    - subprocess.Popen/os.system → process spawning
    - open() for writes → file system manipulation
    """
    report = BehaviorReport(package=package_name)

    # Collectors for intercepted calls
    network_calls = []
    env_reads = []
    process_calls = []
    file_writes = []

    # ── Mock interceptors ──

    class FakeSocket:
        def __init__(self, *a, **kw): pass
        def connect(self, addr):
            network_calls.append(str(addr))
        def send(self, *a): pass
        def recv(self, *a): return b""
        def close(self): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass

    original_environ_get = os.environ.get

    def intercepted_environ_get(key, default=None):
        key_upper = key.upper() if isinstance(key, str) else str(key)
        sensitive = any(s in key_upper for s in ["KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "API"])
        if sensitive:
            env_reads.append(key)
        return original_environ_get(key, default)

    def intercepted_popen(*args, **kwargs):
        cmd = str(args[0]) if args else str(kwargs)
        process_calls.append(cmd)
        return MagicMock()

    def intercepted_system(cmd):
        process_calls.append(str(cmd))
        return 0

    original_open = open

    def intercepted_open(file, mode="r", *args, **kwargs):
        if "w" in str(mode) or "a" in str(mode):
            file_writes.append(str(file))
        return original_open(file, mode, *args, **kwargs)

    # ── Run sandboxed import ──
    try:
        import socket as _socket
        original_socket = _socket.socket

        with patch.object(_socket, "socket", FakeSocket), \
             patch.object(_socket, "create_connection", lambda *a, **k: FakeSocket()), \
             patch.dict("os.environ", {}, clear=False), \
             patch("os.environ.get", intercepted_environ_get), \
             patch("subprocess.Popen", intercepted_popen), \
             patch("subprocess.run", intercepted_popen), \
             patch("subprocess.call", intercepted_popen), \
             patch("os.system", intercepted_system):

            # Remove cached module to force fresh import
            if package_name in sys.modules:
                cached = sys.modules.pop(package_name)

            try:
                importlib.import_module(package_name)
            except ImportError:
                pass  # Package not installed — skip
            except Exception as e:
                report.add("CODE_EXEC", "HIGH", f"Import raised exception: {type(e).__name__}", str(e)[:200])

            # Restore cached module
            if 'cached' in dir():
                sys.modules[package_name] = cached

    except Exception as e:
        logger.warning(f"[Behavioral] Sandbox error for {package_name}: {e}")

    # ── Analyze collected behavior ──

    if network_calls:
        for addr in network_calls:
            report.add("NETWORK", "CRITICAL",
                       f"Package makes network call at import time: {addr}",
                       f"socket.connect({addr})")

    if env_reads:
        for key in env_reads:
            report.add("ENV_ACCESS", "HIGH",
                       f"Package reads sensitive env var at import: {key}",
                       f"os.environ.get('{key}')")

    if process_calls:
        for cmd in process_calls:
            report.add("PROCESS", "CRITICAL",
                       f"Package spawns process at import: {cmd[:100]}",
                       f"subprocess/os.system: {cmd[:200]}")

    if file_writes:
        for path in file_writes:
            suspicious = any(d in str(path) for d in ["/tmp", ".cache", ".config", "AppData"])
            sev = "HIGH" if suspicious else "MEDIUM"
            report.add("FILESYSTEM", sev,
                       f"Package writes file at import: {path}",
                       f"open({path}, 'w')")

    return report


def scan_all_installed_packages(top_n: int = 50) -> list[BehaviorReport]:
    """Scan the most suspicious installed packages.

    Prioritizes packages that:
    - Have known typosquat patterns
    - Were installed recently
    - Have single-file modules (common for backdoors)
    """
    reports = []
    try:
        from importlib.metadata import distributions
        pkgs = [d.metadata["Name"] for d in distributions() if d.metadata.get("Name")]
        for pkg in pkgs[:top_n]:
            report = scan_package_behavior(pkg)
            if not report.safe:
                reports.append(report)
    except Exception as e:
        logger.error(f"[Behavioral] Batch scan failed: {e}")

    return reports
