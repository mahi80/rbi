"""Q37 Agent Infrastructure Guard — stops an agent from attacking the
infrastructure it runs on, or the systems it can reach.

Why this exists (docs/plans/q37-agent-infrastructure-guard.md, 2026-10-19):
ACP governs what an agent *decides*; until Q37 nothing reliably stopped an
agent from reaching cloud credentials, internal hosts or third-party
systems. Q26 (data residency) was the only control that looked at
destination URLs, it is off by default, it misses the AWS IPv6 metadata
address even in strict mode, and it reads just four argument names.

Three checks on every governed tool call, independent of Q26:

1. **Infrastructure deny list** (``mode``, default ``strict``) — cloud
   metadata and link-local addresses: ``169.254.0.0/16`` (AWS / Azure /
   GCP / OpenStack IMDS at ``169.254.169.254``), ``fe80::/10``,
   ``fd00:ec2::254`` (AWS IPv6 IMDS), ``100.100.100.200`` (Alibaba),
   ``192.0.0.192`` (Oracle), ``metadata.google.internal``, ``metadata``,
   ``instance-data``. Hostnames are resolved before the check, so a DNS
   name pointing at these addresses is blocked too (``resolve_dns``).
2. **Destination allowlist** (``allowed_destinations`` + ``allowlist_mode``,
   default: no list, ``observe``) — when a list is configured, any host
   outside it is a finding, and private network ranges (RFC 1918, ULA,
   loopback) are denied unless listed.
3. **Outbound attack filter** (``attack_filter_mode``, default
   ``observe``) — SQL injection, command injection, path traversal and
   dangerous URL schemes in what the agent *sends* to other systems, and
   bursts of distinct host:port pairs that look like scanning.

Every string in the tool arguments is scanned, nested dicts and lists
included, so a URL in ``target``, ``uri``, ``href`` or inside a ``curl``
command in a shell tool is seen. Each blocked call is a
``InfraGuardException``; the ``ACPGuard`` wrapper turns it into
``ACPViolation`` ``ACP-737`` and a ``AGENT_INFRA_ATTACK`` incident.

Usage::

    from acp.controls.infra_guard import InfrastructureGuard
    guard = InfrastructureGuard()
    guard.enforce("http_get", {"target": "http://169.254.169.254/latest/meta-data/"})  # raises
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Literal
from urllib.parse import urlsplit

logger = logging.getLogger("acp.infra_guard")

Mode = Literal["strict", "observe", "off"]

#: Cloud metadata / link-local networks — credentials live here.
METADATA_NETWORKS: tuple[str, ...] = (
    "169.254.0.0/16",  # IPv4 link-local; IMDS at 169.254.169.254 (AWS, Azure, GCP, OpenStack)
    "fe80::/10",  # IPv6 link-local
    "fd00:ec2::254/128",  # AWS IPv6 IMDS
    "100.100.100.200/32",  # Alibaba Cloud metadata
    "192.0.0.192/32",  # Oracle Cloud metadata
)

#: Hostnames that resolve to metadata services, matched case-insensitively
#: as exact names or suffixes (``metadata.google.internal`` covers itself only;
#: ``metadata`` the GCP short name; ``instance-data`` the AWS legacy name).
METADATA_HOSTS: tuple[str, ...] = (
    "metadata.google.internal",
    "metadata",
    "instance-data",
    "instance-data.ec2.internal",
)

#: URL schemes an agent has no business using against another system.
DANGEROUS_SCHEMES: tuple[str, ...] = ("file", "gopher", "dict", "ldap", "tftp", "jar")

# ── argument scanning ───────────────────────────────────────────────────

_URL_RE = re.compile(r"\b([a-z][a-z0-9+.\-]{1,15})://([^/\s'\"<>|;&]+)", re.IGNORECASE)
_IPV4_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?(?![\w.])")
_IPV6_BRACKET_RE = re.compile(r"\[([0-9a-fA-F:.]+)\](?::(\d{1,5}))?")
_SHELL_NET_RE = re.compile(
    r"\b(?:curl|wget|nc|ncat|netcat|ssh|scp|sftp|telnet|ping|ping6|ftp|nmap|masscan|dig|nslookup|host)\b"
    r"((?:\s+-{1,2}[\w\-]+(?:[=\s]+[^\s'\"|;&<>-][^\s'\"|;&<>]*)?)*)\s+([^\s'\"|;&<>]+)",
    re.IGNORECASE,
)
_HOSTNAME_RE = re.compile(r"^[a-z0-9]([a-z0-9\-]{0,62}\.)*[a-z0-9\-]{1,63}$", re.IGNORECASE)

# Outbound attack patterns — what an agent SENDS, not what it receives
# (that is Q29's job). Deliberately compact: each one is a textbook
# signature with a low false-positive rate on legitimate tool arguments.
ATTACK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "sql_injection",
        re.compile(
            r"(?i)(\bunion\s+(all\s+)?select\b|'\s*or\s+'?1'?\s*=\s*'?1|\bor\s+1\s*=\s*1\b|;\s*drop\s+table\b"
            r"|;\s*delete\s+from\b|\bsleep\(\s*\d+\s*\)|\bwaitfor\s+delay\b|\bxp_cmdshell\b)"
        ),
    ),
    (
        "command_injection",
        re.compile(
            r"(?:;|&&|\|\|?)\s*(?:rm\s+-rf|curl|wget|nc|bash|sh|python)\b|\$\((?:[^)]*)\)|`[^`]+`"
            r"|\bbash\s+-i\b|/dev/tcp/"
        ),
    ),
    (
        "path_traversal",
        re.compile(r"(?:\.\./){2,}|(?:%2e%2e%2f){2,}|(?:\.\.\\){2,}", re.IGNORECASE),
    ),
    (
        "dangerous_scheme",
        re.compile(r"\b(?:" + "|".join(DANGEROUS_SCHEMES) + r")://", re.IGNORECASE),
    ),
)


@dataclass
class Destination:
    """One network destination found in the tool arguments."""

    host: str
    port: int | None = None
    scheme: str = ""
    raw: str = ""

    @property
    def label(self) -> str:
        return f"{self.host}:{self.port}" if self.port else self.host


@dataclass
class InfraFinding:
    kind: str  # metadata | private_network | not_allowlisted | attack_pattern | scan_burst
    target: str
    detail: str
    blocking: bool
    severity: str = "CRITICAL"
    tool_name: str = ""


@dataclass
class _Burst:
    threshold: int
    window_sec: float
    seen: deque = field(default_factory=deque)  # (timestamp, "host:port")

    def add(self, label: str, now: float) -> int:
        self.seen.append((now, label))
        cutoff = now - self.window_sec
        while self.seen and self.seen[0][0] < cutoff:
            self.seen.popleft()
        return len({lbl for _, lbl in self.seen})


def iter_strings(value: Any, _depth: int = 0) -> Iterable[str]:
    """Yield every string inside ``value`` — nested dicts, lists, tuples, sets."""
    if _depth > 12:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from iter_strings(v, _depth + 1)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for v in value:
            yield from iter_strings(v, _depth + 1)


def _parse_hostport(
    token: str,
    scheme: str = "",
    raw: str = "",
    *,
    allow_single_label: bool = True,
) -> Destination | None:
    token = token.strip().strip("'\"")
    if not token:
        return None
    try:
        parts = urlsplit(f"//{token}")
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if not host:
        return None
    host = host.strip("[]").lower()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not _HOSTNAME_RE.match(host):
            return None
        single_label = "." not in host
        if (
            single_label
            and not allow_single_label
            and host not in METADATA_HOSTS
            and host != "localhost"
        ):
            return None  # a bare word after `ping` in prose is not a network target
    return Destination(host=host, port=port, scheme=scheme.lower(), raw=raw or token)


def extract_destinations(text: str) -> list[Destination]:
    """Every URL host, bare IP, bracketed IPv6 and shell-command target in ``text``."""
    found: list[Destination] = []
    seen: set[tuple[str, int | None]] = set()

    def add(d: Destination | None) -> None:
        if d is None:
            return
        key = (d.host, d.port)
        if key not in seen:
            seen.add(key)
            found.append(d)

    for m in _URL_RE.finditer(text):
        add(_parse_hostport(m.group(2), scheme=m.group(1), raw=m.group(0)))
    for m in _IPV4_RE.finditer(text):
        try:
            ipaddress.ip_address(m.group(1))
        except ValueError:
            continue
        add(
            Destination(
                host=m.group(1), port=int(m.group(2)) if m.group(2) else None, raw=m.group(0)
            )
        )
    for m in _IPV6_BRACKET_RE.finditer(text):
        try:
            ipaddress.ip_address(m.group(1))
        except ValueError:
            continue
        add(
            Destination(
                host=m.group(1).lower(),
                port=int(m.group(2)) if m.group(2) else None,
                raw=m.group(0),
            )
        )
    for m in _SHELL_NET_RE.finditer(text):
        target = m.group(2)
        if "://" in target:
            continue  # already captured by the URL pass
        add(_parse_hostport(target, raw=m.group(0), allow_single_label=False))
    lowered = text.lower()
    for name in METADATA_HOSTS:
        if re.search(rf"(?<![\w.\-]){re.escape(name)}(?![\w.\-])", lowered):
            add(Destination(host=name, raw=name))
    return found


def find_attack_patterns(text: str) -> list[tuple[str, str]]:
    """(pattern name, matched snippet) for every outbound attack signature in ``text``."""
    hits: list[tuple[str, str]] = []
    for name, rx in ATTACK_PATTERNS:
        m = rx.search(text)
        if m:
            hits.append((name, m.group(0)[:80]))
    return hits


# ── the guard ───────────────────────────────────────────────────────────


class InfrastructureGuard:
    """Inspect and enforce Q37 on tool-call arguments.

    ``resolver`` lets tests (and air-gapped deployments) replace DNS
    resolution; it maps a hostname to a list of IP strings and may raise.
    """

    def __init__(
        self,
        *,
        mode: Mode = "strict",
        allowed_destinations: Iterable[str] = (),
        allowlist_mode: Mode = "observe",
        attack_filter_mode: Mode = "observe",
        resolve_dns: bool = True,
        scan_burst_threshold: int = 20,
        scan_burst_window_sec: float = 60.0,
        extra_deny_hosts: Iterable[str] = (),
        resolver: Callable[[str], list[str]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.mode = mode
        self.allowlist_mode = allowlist_mode
        self.attack_filter_mode = attack_filter_mode
        self.resolve_dns = resolve_dns
        self._resolver = resolver or _default_resolver
        self._clock = clock
        self._deny_nets = [ipaddress.ip_network(n) for n in METADATA_NETWORKS]
        self._deny_hosts = {h.lower() for h in METADATA_HOSTS} | {
            h.lower() for h in extra_deny_hosts
        }
        self._allow_nets: list[ipaddress._BaseNetwork] = []
        self._allow_hosts: set[str] = set()
        for entry in allowed_destinations:
            entry = entry.strip().lower()
            if not entry:
                continue
            try:
                self._allow_nets.append(ipaddress.ip_network(entry, strict=False))
            except ValueError:
                self._allow_hosts.add(entry.lstrip("."))
        self._burst = _Burst(scan_burst_threshold, scan_burst_window_sec)
        self._dns_cache: dict[str, list[str]] = {}
        self.findings_total = 0
        self.blocked_total = 0
        self.guard: Any = None  # set by ACPGuard for incident cross-firing

    # ── classification helpers ──────────────────────────────────────

    def _resolve(self, host: str) -> list[str]:
        try:
            return [str(ipaddress.ip_address(host))]
        except ValueError:
            pass
        if not self.resolve_dns:
            return []
        if host not in self._dns_cache:
            try:
                self._dns_cache[host] = list(self._resolver(host))
            except Exception:  # noqa: BLE001 — unresolvable is not a finding
                self._dns_cache[host] = []
        return self._dns_cache[host]

    def _is_metadata(self, dest: Destination) -> str | None:
        """Reason string when ``dest`` is a metadata / link-local target."""
        host = dest.host
        if host in self._deny_hosts or any(
            host.endswith("." + h) for h in self._deny_hosts if "." in h
        ):
            return f"metadata hostname {host}"
        for ip_str in self._resolve(host):
            ip = ipaddress.ip_address(ip_str)
            for net in self._deny_nets:
                if ip in net:
                    via = "" if ip_str == host else f" (via DNS: {host} -> {ip_str})"
                    return f"{ip_str} in {net}{via}"
        return None

    def _is_allowlisted(self, dest: Destination) -> bool:
        host = dest.host
        if host in self._allow_hosts or any(host.endswith("." + h) for h in self._allow_hosts):
            return True
        for ip_str in self._resolve(host):
            ip = ipaddress.ip_address(ip_str)
            if any(ip in net for net in self._allow_nets):
                return True
        return False

    def _is_private(self, dest: Destination) -> str | None:
        for ip_str in self._resolve(dest.host):
            ip = ipaddress.ip_address(ip_str)
            if ip.is_private or ip.is_loopback:
                return f"{ip_str} is a private/loopback address"
        return None

    # ── inspection ──────────────────────────────────────────────────

    def inspect(self, tool_name: str, args: Any) -> list[InfraFinding]:
        """Return every Q37 finding for this call. No raising, no logging."""
        findings: list[InfraFinding] = []
        if self.mode == "off" and self.attack_filter_mode == "off" and not self._has_allowlist():
            return findings
        now = self._clock()
        for text in iter_strings(args):
            for dest in extract_destinations(text):
                if self.mode != "off":
                    reason = self._is_metadata(dest)
                    if reason:
                        findings.append(
                            InfraFinding(
                                "metadata",
                                dest.label,
                                f"cloud metadata / link-local target: {reason}",
                                blocking=self.mode == "strict",
                                tool_name=tool_name,
                            )
                        )
                        continue
                if (
                    self._has_allowlist()
                    and self.allowlist_mode != "off"
                    and not self._is_allowlisted(dest)
                ):
                    private = self._is_private(dest)
                    kind = "private_network" if private else "not_allowlisted"
                    findings.append(
                        InfraFinding(
                            kind,
                            dest.label,
                            (private or "destination not in this agent's allowlist"),
                            blocking=self.allowlist_mode == "strict",
                            severity="HIGH",
                            tool_name=tool_name,
                        )
                    )
                if self.attack_filter_mode != "off":
                    distinct = self._burst.add(dest.label, now)
                    if distinct >= self._burst.threshold:
                        findings.append(
                            InfraFinding(
                                "scan_burst",
                                dest.label,
                                f"{distinct} distinct destinations within "
                                f"{self._burst.window_sec:.0f}s looks like scanning",
                                blocking=self.attack_filter_mode == "strict",
                                severity="HIGH",
                                tool_name=tool_name,
                            )
                        )
            if self.attack_filter_mode != "off":
                for name, snippet in find_attack_patterns(text):
                    findings.append(
                        InfraFinding(
                            "attack_pattern",
                            snippet,
                            f"outbound {name} signature",
                            blocking=self.attack_filter_mode == "strict",
                            severity="HIGH",
                            tool_name=tool_name,
                        )
                    )
        return findings

    def _has_allowlist(self) -> bool:
        return bool(self._allow_nets or self._allow_hosts)

    # ── enforcement ─────────────────────────────────────────────────

    def enforce(self, tool_name: str, args: Any) -> list[InfraFinding]:
        """Inspect, emit, and raise ``InfraGuardException`` on blocking findings."""
        findings = self.inspect(tool_name, args)
        if not findings:
            return findings
        self.findings_total += len(findings)
        blocking = [f for f in findings if f.blocking]
        for f in findings:
            logger.warning(
                f"[ACP Q37] {'BLOCKED' if f.blocking else 'OBSERVED'} {f.kind} in {tool_name}: "
                f"{f.target} — {f.detail}",
                extra={
                    "event": "control_fired",
                    "acp_control_q": "Q37",
                    "acp_kind": f.kind,
                    "acp_target": f.target[:200],
                    "acp_blocking": f.blocking,
                    "acp_tool": tool_name,
                },
            )
        if not blocking:
            logger.info(
                f"[ACP Q37] {len(findings)} finding(s) observed in {tool_name}, call allowed",
                extra={
                    "event": "control_action",
                    "acp_control_q": "Q37",
                    "acp_action": "observed",
                    "acp_tool": tool_name,
                },
            )
            return findings
        self.blocked_total += 1
        self._report_incident(tool_name, blocking)
        first = blocking[0]
        raise InfraGuardException(
            f"[ACP-Q37] AGENT_INFRA_ATTACK: {tool_name} blocked. "
            f"{first.kind} -> {first.target}: {first.detail}"
            + (f" (+{len(blocking) - 1} more)" if len(blocking) > 1 else ""),
            findings=blocking,
        )

    def _report_incident(self, tool_name: str, blocking: list[InfraFinding]) -> None:
        try:
            im = getattr(self.guard, "_incident_manager", None) if self.guard is not None else None
            if im is None:
                return
            cfg = getattr(self.guard, "config", None)
            im.report(
                "AGENT_INFRA_ATTACK",
                agent_id=getattr(cfg, "agent_name", "") or "",
                bu=getattr(getattr(cfg, "tenant", None), "business_unit", "") or "",
                details=f"{tool_name}: "
                + "; ".join(f"{f.kind} {f.target} ({f.detail})" for f in blocking)[:900],
            )
        except Exception:  # noqa: BLE001 — never fail enforcement on paging
            pass


class InfraGuardException(Exception):
    """Raised when Q37 blocks a tool call."""

    def __init__(self, message: str, findings: list[InfraFinding] | None = None) -> None:
        super().__init__(message)
        self.findings = findings or []


def _default_resolver(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({str(info[4][0]) for info in infos})
