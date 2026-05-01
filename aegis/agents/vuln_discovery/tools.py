"""Tools for the Vulnerability Discovery agent.

Read-only scans on dependency manifests, config files, and code paths.
Walking-skeleton implementations use mock data; production swaps:
  - dependency_scan → Snyk / Trivy / OSV
  - config_scan → Checkov / kube-bench / internal policy engine
  - code_scan → Semgrep / CodeQL
  - supply_chain_anomaly → npm/PyPI advisory feed + dependency drift
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Finding:
    id: str
    severity: str  # critical | high | medium | low | info
    confidence: float
    category: str  # dependency_cve | misconfig | logic_flaw | supply_chain
    affected_component: str
    evidence: str
    recommended_remediation: str
    cvss_estimate: float | None = None


# ---- Tool: dependency CVE scan ----------------------------------------

# Stand-in DB. Production: OSV.dev API or internal mirror.
_KNOWN_CVE_DB = {
    "litellm": {
        "1.82.7": {
            "cve": "PYSEC-2026-LITELLM-IS",
            "cvss": 9.8,
            "summary": "Malicious package version (TeamPCP infostealer).",
        },
        "1.82.8": {
            "cve": "PYSEC-2026-LITELLM-IS",
            "cvss": 9.8,
            "summary": "Malicious package version (TeamPCP infostealer).",
        },
    },
    "log4j-core": {
        "2.14.1": {"cve": "CVE-2021-44228", "cvss": 10.0, "summary": "Log4Shell RCE."},
    },
    "openssl": {
        "1.1.1k": {"cve": "CVE-2022-0778", "cvss": 7.5, "summary": "Infinite loop in BN_mod_sqrt."},
    },
}


def dependency_scan(manifest: dict) -> list[Finding]:
    findings: list[Finding] = []
    for package, version in (manifest or {}).items():
        cves = _KNOWN_CVE_DB.get(package, {})
        if version in cves:
            cve = cves[version]
            sev = "critical" if cve["cvss"] >= 9 else "high" if cve["cvss"] >= 7 else "medium"
            findings.append(
                Finding(
                    id=f"VULN-{cve['cve']}-{package}",
                    severity=sev,
                    confidence=0.95,
                    category="dependency_cve",
                    affected_component=f"{package}=={version}",
                    evidence=cve["summary"],
                    recommended_remediation=f"Pin {package} to a non-vulnerable version; rebuild and redeploy",
                    cvss_estimate=cve["cvss"],
                )
            )
    return findings


# ---- Tool: config scan -----------------------------------------------

def config_scan(config: dict) -> list[Finding]:
    findings: list[Finding] = []
    if config.get("debug_endpoint_exposed"):
        findings.append(
            Finding(
                id="VULN-CFG-DEBUG-001",
                severity="high",
                confidence=0.9,
                category="misconfig",
                affected_component=config.get("service", "unknown"),
                evidence="Debug endpoint reachable from non-internal network",
                recommended_remediation="Restrict debug endpoint to localhost or remove",
                cvss_estimate=7.5,
            )
        )
    if (config.get("tls_min_version") or "").lower() in ("tls1.0", "tls1.1"):
        findings.append(
            Finding(
                id="VULN-CFG-TLS-001",
                severity="medium",
                confidence=0.95,
                category="misconfig",
                affected_component=config.get("service", "unknown"),
                evidence=f"TLS minimum version is {config.get('tls_min_version')}",
                recommended_remediation="Set tls_min_version to TLS 1.2 or 1.3",
                cvss_estimate=5.3,
            )
        )
    perms = config.get("iam_role_permissions", [])
    if "*:*" in perms or "AdministratorAccess" in perms:
        findings.append(
            Finding(
                id="VULN-CFG-IAM-001",
                severity="high",
                confidence=0.92,
                category="misconfig",
                affected_component=config.get("iam_role_name", "unknown"),
                evidence="IAM role grants wildcard or AdministratorAccess",
                recommended_remediation="Replace wildcard with least-privilege scoped policy",
                cvss_estimate=8.0,
            )
        )
    return findings


# ---- Tool: code scan (logic-flaw heuristics) -------------------------

def code_scan(code_paths: list[dict]) -> list[Finding]:
    """Each entry: {'path': str, 'snippet': str, 'context': dict}"""
    findings: list[Finding] = []
    for entry in code_paths or []:
        snippet = entry.get("snippet", "").lower()
        path = entry.get("path", "?")
        # BOLA/IDOR: route uses :id without authorization check
        if "user_id" in snippet and "request" in snippet and "is_admin" not in snippet and "owner" not in snippet:
            findings.append(
                Finding(
                    id=f"VULN-CODE-BOLA-{abs(hash(path)) % 10000}",
                    severity="high",
                    confidence=0.6,
                    category="logic_flaw",
                    affected_component=path,
                    evidence="Route appears to read user_id from request without ownership check",
                    recommended_remediation="Add explicit 'request.user == record.owner' enforcement",
                    cvss_estimate=7.0,
                )
            )
        # Hardcoded secret
        if any(token in snippet for token in ("password = \"", "api_key = \"", "secret = \"", "token = \"")):
            findings.append(
                Finding(
                    id=f"VULN-CODE-SECRET-{abs(hash(path)) % 10000}",
                    severity="critical",
                    confidence=0.85,
                    category="misconfig",
                    affected_component=path,
                    evidence="Hardcoded credential pattern in source",
                    recommended_remediation="Move secret to Vault / HSM; rotate the leaked value",
                    cvss_estimate=8.5,
                )
            )
    return findings


# ---- Tool: supply chain anomaly --------------------------------------

def supply_chain_anomaly(events: list[dict]) -> list[Finding]:
    findings: list[Finding] = []
    for ev in events or []:
        if ev.get("publish_age_seconds", 1e9) < 600 and ev.get("major_version_bump"):
            findings.append(
                Finding(
                    id=f"VULN-SC-{ev.get('package', 'unknown')}",
                    severity="high",
                    confidence=0.7,
                    category="supply_chain",
                    affected_component=ev.get("package", "unknown"),
                    evidence=(
                        f"Major version bump published {ev.get('publish_age_seconds')}s ago "
                        f"(LiteLLM-style window — withhold rollout pending review)"
                    ),
                    recommended_remediation="Block in internal mirror until approved; verify maintainer + signature",
                    cvss_estimate=8.0,
                )
            )
    return findings
