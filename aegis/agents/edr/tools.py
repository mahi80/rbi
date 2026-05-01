"""Tools for the EDR/Host specialist."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class ToolResult:
    name: str
    data: dict
    weight: str


# ---- Suspicious process patterns --------------------------------------

_SUSPICIOUS_PROCESS_PARENTS = {
    # office binaries spawning script interpreters → classic macro abuse
    "winword.exe":     {"powershell.exe", "cmd.exe", "wscript.exe", "cscript.exe"},
    "excel.exe":       {"powershell.exe", "cmd.exe", "wscript.exe", "cscript.exe"},
    "outlook.exe":     {"powershell.exe", "cmd.exe", "rundll32.exe"},
    # web servers spawning shells → webshell / RCE
    "w3wp.exe":        {"cmd.exe", "powershell.exe", "bash"},
    "nginx":           {"sh", "bash", "python", "perl"},
    "apache2":         {"sh", "bash"},
    # lsass dumping
    "rundll32.exe":    {"comsvcs.dll"},
}

_SUSPICIOUS_CMDLINE_PATTERNS = [
    r"-enc[odedcommand]*\s+[A-Za-z0-9+/=]{40,}",       # base64 PowerShell
    r"DownloadString\(",                                 # PS download
    r"IEX\s*\(",                                          # PS in-memory exec
    r"\bnc\b.*-e\s+/?bin/sh",                            # netcat reverse shell
    r"bash\s+-i\s+>&\s+/dev/tcp/",                       # bash reverse shell
    r"mimikatz",
    r"procdump.*lsass",
    r"vssadmin\s+delete\s+shadows",                      # ransomware indicator
]
_CMDLINE_RX = re.compile("|".join(_SUSPICIOUS_CMDLINE_PATTERNS), re.IGNORECASE)


def parent_process_tree(parent: str | None, child: str | None, cmdline: str | None) -> ToolResult:
    parent_l = (parent or "").lower()
    child_l = (child or "").lower()
    cmdline_v = cmdline or ""
    suspicious_parent_child = False
    if parent_l in _SUSPICIOUS_PROCESS_PARENTS:
        if any(c in child_l for c in _SUSPICIOUS_PROCESS_PARENTS[parent_l]):
            suspicious_parent_child = True
    cmdline_match = bool(_CMDLINE_RX.search(cmdline_v))
    weight = "high" if (suspicious_parent_child or cmdline_match) else "low"
    return ToolResult(
        name="parent_process_tree",
        data={
            "parent": parent,
            "child": child,
            "suspicious_pair": suspicious_parent_child,
            "cmdline_indicators": cmdline_match,
            "cmdline": cmdline_v[:200],
        },
        weight=weight,
    )


# ---- Lateral movement check -------------------------------------------

# Known east-west "good" patterns: client -> app, app -> db, app -> redis, etc.
_KNOWN_GOOD_FLOWS = {
    ("app_tier", "db_tier"),
    ("app_tier", "cache_tier"),
    ("frontend_tier", "app_tier"),
    ("ci_runner", "artifact_store"),
}


def lateral_movement_check(src_zone: str | None, dst_zone: str | None, port: int | None,
                           uses_smb_or_winrm: bool = False) -> ToolResult:
    if not (src_zone and dst_zone):
        return ToolResult(name="lateral_movement", data={"verdict": "insufficient_data"}, weight="low")
    flow_known = (src_zone, dst_zone) in _KNOWN_GOOD_FLOWS
    smb_winrm = uses_smb_or_winrm or port in (445, 5985, 5986, 3389)
    cross_zone_admin = (not flow_known) and smb_winrm
    return ToolResult(
        name="lateral_movement",
        data={
            "src_zone": src_zone,
            "dst_zone": dst_zone,
            "port": port,
            "flow_known": flow_known,
            "admin_protocol": smb_winrm,
            "cross_zone_admin": cross_zone_admin,
        },
        weight="high" if cross_zone_admin else "medium" if not flow_known else "low",
    )


# ---- IOC match --------------------------------------------------------

# Stand-in IOC list. Production: pulled by Threat Intel agent.
_IOC_HASHES = {
    "44d88612fea8a8f36de82e1278abb02f": "EICAR test (training)",
    "9b8c1bdc1f3f3e6c9e4b8c1bdc1f3f3e": "Cobalt Strike beacon (sample)",
}
_IOC_DOMAINS = {"evil.example.com", "c2.attacker.test"}
_IOC_IPS = {"203.0.113.66", "198.51.100.99"}


def ioc_match(file_hash: str | None, dest_domain: str | None, dest_ip: str | None) -> ToolResult:
    matches: list[str] = []
    if file_hash and file_hash in _IOC_HASHES:
        matches.append(f"hash:{file_hash}={_IOC_HASHES[file_hash]}")
    if dest_domain and dest_domain in _IOC_DOMAINS:
        matches.append(f"domain:{dest_domain}")
    if dest_ip and dest_ip in _IOC_IPS:
        matches.append(f"ip:{dest_ip}")
    return ToolResult(
        name="ioc_match",
        data={"matches": matches, "n": len(matches)},
        weight="high" if matches else "low",
    )


# ---- File integrity diff ----------------------------------------------

# Stand-in: known-good hashes for sensitive paths.
_BASELINE_HASHES = {
    "/etc/passwd": "baseline_hash_passwd",
    "/etc/shadow": "baseline_hash_shadow",
    "/etc/sudoers": "baseline_hash_sudoers",
    "C:\\Windows\\System32\\drivers\\etc\\hosts": "baseline_hash_hosts",
}


def file_integrity_diff(path: str | None, current_hash: str | None) -> ToolResult:
    if not path or path not in _BASELINE_HASHES:
        return ToolResult(name="file_integrity", data={"path": path, "tracked": False}, weight="low")
    expected = _BASELINE_HASHES[path]
    drifted = current_hash != expected
    return ToolResult(
        name="file_integrity",
        data={"path": path, "tracked": True, "drifted": drifted, "expected": expected, "actual": current_hash},
        weight="high" if drifted else "low",
    )


# ---- DNS exfiltration / tunneling check -----------------------------

# Heuristics: long-label DNS queries, high-entropy subdomain content,
# burst frequency to a single second-level domain. Real DNS exfil
# scenarios (Iodine, dnscat2, custom) exhibit at least two of these.
def _entropy(s: str) -> float:
    from math import log2
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for c in s:
        counts[c] = counts.get(c, 0) + 1
    n = len(s)
    return -sum((c / n) * log2(c / n) for c in counts.values() if c > 0)


def dns_exfil_check(dns_queries: list[str] | None,
                    dns_query_count_5min: int | None = None) -> ToolResult:
    if not dns_queries:
        return ToolResult(name="dns_exfil", data={"verdict": "no_data"}, weight="low")
    long_label_count = 0
    high_entropy_count = 0
    domains_seen: dict[str, int] = {}
    for q in dns_queries:
        labels = q.lower().rstrip(".").split(".")
        if labels and len(labels[0]) >= 40:
            long_label_count += 1
        if labels and _entropy(labels[0]) >= 4.0:
            high_entropy_count += 1
        # Count by registered second-level + TLD
        if len(labels) >= 2:
            sld = ".".join(labels[-2:])
            domains_seen[sld] = domains_seen.get(sld, 0) + 1
    top_domain, top_count = (max(domains_seen.items(), key=lambda kv: kv[1])
                              if domains_seen else (None, 0))
    burst = bool(dns_query_count_5min and dns_query_count_5min >= 200)
    high_concentration = top_count >= 50

    severity = sum([
        long_label_count >= 5,
        high_entropy_count >= 5,
        burst,
        high_concentration,
    ])
    if severity >= 3:
        weight = "high"
    elif severity >= 1:
        weight = "medium"
    else:
        weight = "low"

    return ToolResult(name="dns_exfil", data={
        "queries_count": len(dns_queries),
        "long_label_count": long_label_count,
        "high_entropy_count": high_entropy_count,
        "top_domain": top_domain, "top_count": top_count,
        "burst": burst, "high_concentration": high_concentration,
        "exfil_likely": severity >= 2,
    }, weight=weight)


def run_all_tools(alert: dict) -> list[ToolResult]:
    return [
        parent_process_tree(alert.get("parent_process"), alert.get("child_process"), alert.get("cmdline")),
        lateral_movement_check(
            alert.get("src_zone"),
            alert.get("dst_zone"),
            alert.get("dst_port"),
            alert.get("uses_smb_or_winrm", False),
        ),
        ioc_match(alert.get("file_hash"), alert.get("dest_domain"), alert.get("dest_ip")),
        file_integrity_diff(alert.get("file_path"), alert.get("file_hash_current")),
        dns_exfil_check(alert.get("dns_queries"), alert.get("dns_query_count_5min")),
    ]
