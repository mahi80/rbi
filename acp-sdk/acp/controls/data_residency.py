"""Q26 Data Residency Enforcement — Ensures data stays in the correct jurisdiction.

Validates that agent operations don't cross geographic boundaries that violate
data localization laws (RBI India, GDPR EU, UK DPA, US state laws).

Matching is on the parsed hostname only (``urllib.parse``), with real
CIDR checks (``ipaddress``) for loopback / private addresses. Endpoints of
decentralized / permissionless compute networks are tagged
``UNKNOWN_JURISDICTION`` and denied in strict mode.

Usage:
    from acp.controls.data_residency import DataResidencyGuard
    guard = DataResidencyGuard(agent_region="IN")
    guard.check_endpoint("https://api.eu-west-1.amazonaws.com/data")  # raises!
"""

import ipaddress
from dataclasses import dataclass
from urllib.parse import urlsplit


# Outcome tag for endpoints whose jurisdiction cannot be established —
# decentralized / permissionless compute networks route a request to
# whichever node operator bids, in any country.
UNKNOWN_JURISDICTION = "UNKNOWN_JURISDICTION"

# Known gateways of decentralized / permissionless AI-compute networks.
# Matched as host suffixes (``flop.finance`` also covers
# ``api.flop.finance``). Extend per deployment via the
# ``unknown_jurisdiction_domains`` constructor argument.
DECENTRALIZED_COMPUTE_DOMAINS = (
    "flop.finance",
    "akash.network",
    "io.net",
)


# Region → allowed endpoint patterns
REGION_RULES = {
    "IN": {
        "name": "India (RBI)",
        "allowed_clouds": ["ap-south-1", "ap-south-2", "centralindia", "southindia", "westindia"],
        "allowed_domains": [".in", ".co.in"],
        "blocked_regions": ["eu-", "us-", "uk-"],
        "regulation": "RBI Data Localization Directive (April 2018)",
    },
    "EU": {
        "name": "European Union (GDPR)",
        "allowed_clouds": ["eu-west-1", "eu-west-2", "eu-west-3", "eu-central-1", "eu-south-1", "eu-north-1",
                           "westeurope", "northeurope", "francecentral", "germanywestcentral"],
        "allowed_domains": [".eu", "eu-west", "eu-central", "eu-south", "eu-north"],
        "blocked_regions": ["us-", "ap-south", "ap-southeast"],
        "regulation": "GDPR Article 44-49 (International Transfers)",
    },
    "UK": {
        "name": "United Kingdom (UK DPA)",
        "allowed_clouds": ["eu-west-2", "uksouth", "ukwest"],
        "allowed_domains": [".uk", ".co.uk", "eu-west-2", "uksouth"],
        "blocked_regions": [],
        "regulation": "UK Data Protection Act 2018, UK GDPR",
    },
    "US": {
        "name": "United States",
        "allowed_clouds": ["us-east-1", "us-east-2", "us-west-1", "us-west-2", "eastus", "westus", "centralus"],
        # ".com" is deliberately absent — it says nothing about where
        # the server is, so allowing it waved through every global host.
        "allowed_domains": [".us", "us-east", "us-west"],
        "blocked_regions": [],
        "regulation": "State-level (CCPA, CPRA, VCDPA)",
    },
}


@dataclass
class ResidencyViolation:
    agent_region: str
    target_endpoint: str
    violated_rule: str
    regulation: str
    severity: str = "CRITICAL"
    outcome: str = "BLOCKED"


def _parse_host(endpoint: str) -> str:
    """Return the lowercased hostname of ``endpoint`` ('' if none).

    Accepts full URLs and bare ``host[:port][/path]`` strings. Userinfo,
    port, path, query and fragment are discarded.
    """
    raw = endpoint.strip()
    try:
        host = urlsplit(raw).hostname
        if not host and "://" not in raw:
            host = urlsplit("//" + raw).hostname
    except ValueError:
        return ""
    return (host or "").rstrip(".").lower()


def _is_internal_host(host: str) -> bool:
    """Loopback or private-network address, by real CIDR membership."""
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    # is_private also covers 169.254/16 (link-local, incl. cloud
    # metadata) — not "the operator's own infra", so exclude it.
    return ip.is_loopback or (ip.is_private and not ip.is_link_local)


def _host_matches_suffix(host: str, suffixes) -> bool:
    return any(host == d or host.endswith("." + d) for d in suffixes)


def _labels_match_region(labels: list[str], token: str) -> bool:
    """Match a cloud-region token against whole DNS labels.

    ``us-`` (trailing dash) is a prefix: matches ``us-east-1``.
    ``ap-south`` matches ``ap-south`` / ``ap-south-1`` but not
    ``ap-southeast-1``.
    """
    for label in labels:
        if token.endswith("-"):
            if label.startswith(token):
                return True
        elif label == token or (
            label.startswith(token) and label[len(token)] in "-0123456789"
        ):
            return True
    return False


def _host_matches_pattern(host: str, labels: list[str], pattern: str) -> bool:
    if pattern.startswith("."):
        return host.endswith(pattern)
    return _labels_match_region(labels, pattern)


class DataResidencyGuard:
    """Enforce data residency rules per agent's configured region.

    v2 (2026-04-22): accepts an optional ``guard`` parameter so every
    ``check_endpoint`` / ``enforce`` call emits an audit row. Before v2
    this control enforced silently — regulators asking *"prove data
    never left EU"* got no audit trail of allowed egresses, only
    evidence of blocked ones (and even those were raised, not emitted).
    """

    def __init__(
        self,
        agent_region: str = "IN",
        strict: bool = True,
        *,
        guard: object | None = None,
        deny_unknown_jurisdiction: bool | None = None,
        unknown_jurisdiction_domains: tuple[str, ...] | list[str] = (),
    ):
        self.region = agent_region.upper()
        self.strict = strict
        self.rules = REGION_RULES.get(self.region, {})
        self.guard = guard
        self.deny_unknown_jurisdiction = strict if deny_unknown_jurisdiction is None else deny_unknown_jurisdiction
        self.unknown_jurisdiction_domains = tuple(DECENTRALIZED_COMPUTE_DOMAINS) + tuple(
            d.lower().lstrip(".") for d in unknown_jurisdiction_domains
        )

    def _emit(
        self,
        endpoint: str,
        context: str,
        violation: ResidencyViolation | None,
        *,
        outcome: str | None = None,
    ) -> None:
        """Fire an audit row for every residency check, allow or block.

        Regulator's question: *"show me the log of cross-border
        calls this agent attempted this quarter"* — this emission
        makes that log exist.
        """
        try:
            from ..observability._audit_emit import emit_tool_audit
            allowed = violation is None
            emit_tool_audit(
                self.guard,
                tool_name=f"q26_residency.check_endpoint",
                args={
                    "agent_region": self.region,
                    "endpoint": (endpoint or "")[:256],  # cap to keep audit row slim
                    "host": _parse_host(endpoint or ""),
                    "context": context,
                    "strict": self.strict,
                },
                result={
                    "allowed": allowed,
                    "violation_rule": violation.violated_rule if violation else None,
                    "outcome": outcome or (violation.outcome if violation else "ALLOW"),
                    "regulation": self.rules.get("regulation", ""),
                },
                success=allowed,
                span_type="control_decision",
                framework="",
                error=f"residency_blocked: {violation.violated_rule}" if violation else None,
                extra_metadata={
                    "acp_control_q": "Q26",
                    "agent_region": self.region,
                    "region_name": self.rules.get("name", ""),
                },
            )
        except Exception:
            pass  # telemetry must never break the enforcement path

    def _deny(self, endpoint: str, context: str, rule: str, outcome: str) -> ResidencyViolation:
        v = ResidencyViolation(
            agent_region=self.region,
            target_endpoint=endpoint,
            violated_rule=rule,
            regulation=self.rules.get("regulation", ""),
            outcome=outcome,
        )
        self._emit(endpoint, context, v, outcome=outcome)
        return v

    def check_endpoint(self, endpoint: str, context: str = "tool_call") -> ResidencyViolation | None:
        """Check if an endpoint URL violates data residency rules.

        Matching is done against the parsed hostname only — never the
        path, query, fragment or userinfo — so ``https://evil.xyz/?r=.in``
        or ``https://ap-south-1@evil.xyz`` cannot borrow an allowed
        pattern. Order of evaluation:

        1. Known decentralized / permissionless compute gateways →
           ``UNKNOWN_JURISDICTION`` (denied when ``deny_unknown_jurisdiction``,
           which defaults to ``strict``).
        2. Loopback / RFC1918 / ULA addresses (real CIDR checks) → allow.
        3. Blocked cloud-region tokens → ``BLOCKED_REGION``.
        4. Strict mode: host must match an allowed cloud region or domain
           suffix → otherwise ``NOT_ALLOWLISTED``.

        Emits an audit row for every call — allow OR block — so the
        operator has a paper trail of every egress attempt and its
        verdict.
        """
        if not endpoint or not self.rules:
            # No rules configured or empty endpoint — treat as pass,
            # but still emit so the regulator knows a check occurred.
            self._emit(endpoint, context, None)
            return None

        host = _parse_host(endpoint)
        if not host:
            if self.strict:
                return self._deny(endpoint, context, "Endpoint host could not be parsed", "UNPARSEABLE")
            self._emit(endpoint, context, None)
            return None

        if _host_matches_suffix(host, self.unknown_jurisdiction_domains):
            if self.deny_unknown_jurisdiction:
                return self._deny(
                    endpoint, context,
                    f"Endpoint host '{host}' is a decentralized/permissionless compute "
                    f"gateway with no verifiable jurisdiction",
                    UNKNOWN_JURISDICTION,
                )
            self._emit(endpoint, context, None, outcome=UNKNOWN_JURISDICTION)
            return None

        if _is_internal_host(host):
            self._emit(endpoint, context, None, outcome="ALLOW_INTERNAL")
            return None

        labels = host.split(".")
        for blocked in self.rules.get("blocked_regions", []):
            if _labels_match_region(labels, blocked):
                return self._deny(
                    endpoint, context,
                    f"Endpoint contains blocked region pattern: '{blocked}'",
                    "BLOCKED_REGION",
                )

        # In strict mode, the host must match at least one allowed pattern
        if self.strict:
            allowed = self.rules.get("allowed_clouds", []) + self.rules.get("allowed_domains", [])
            if allowed and not any(_host_matches_pattern(host, labels, pat) for pat in allowed):
                return self._deny(
                    endpoint, context,
                    f"Endpoint not in allowed list for region {self.region}",
                    "NOT_ALLOWLISTED",
                )

        self._emit(endpoint, context, None)  # explicit allow emission
        return None

    def check_bu_region(self, bu: str, bu_region_map: dict[str, str] | None = None) -> bool:
        """Check if a business unit's region matches the agent's region."""
        if not bu_region_map:
            return True
        bu_region = bu_region_map.get(bu, "").upper()
        return bu_region == self.region or not bu_region

    def enforce(self, endpoint: str, context: str = "tool_call") -> None:
        """Check and raise if violation found. Emission happens inside
        ``check_endpoint`` so both allows and blocks land in audit_log."""
        violation = self.check_endpoint(endpoint, context=context)
        if violation:
            # Q27 auto-wire: P1 DATA_RESIDENCY_VIOLATION incident so
            # CISO/DPO are notified of any cross-border egress attempt.
            try:
                if self.guard is not None and getattr(self.guard, "_incident_manager", None):
                    self.guard._incident_manager.report(
                        "DATA_RESIDENCY_VIOLATION",
                        agent_id=getattr(getattr(self.guard, "config", None), "agent_name", "") or "",
                        bu=getattr(getattr(getattr(self.guard, "config", None), "tenant", None), "business_unit", "") or "",
                        details=f"{self.region} -> {endpoint}: {violation.violated_rule}",
                    )
            except Exception:
                pass
            raise DataResidencyException(
                f"[ACP-Q26] DATA_RESIDENCY: {context} blocked. "
                f"Agent region {self.region} ({self.rules.get('name', '')}) "
                f"cannot access {endpoint}. "
                f"Regulation: {violation.regulation}",
                violation=violation,
            )


class DataResidencyException(Exception):
    """Raised when a data residency rule is violated."""
    def __init__(self, message: str, violation: ResidencyViolation | None = None):
        super().__init__(message)
        self.violation = violation
