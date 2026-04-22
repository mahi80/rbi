"""Q26 Data Residency Enforcement — Ensures data stays in the correct jurisdiction.

Validates that agent operations don't cross geographic boundaries that violate
data localization laws (RBI India, GDPR EU, UK DPA, US state laws).

Usage:
    from acp.controls.data_residency import DataResidencyGuard
    guard = DataResidencyGuard(agent_region="IN")
    guard.check_endpoint("https://api.eu-west-1.amazonaws.com/data")  # raises!
"""

import re
from dataclasses import dataclass


# Region → allowed endpoint patterns
REGION_RULES = {
    "IN": {
        "name": "India (RBI)",
        "allowed_clouds": ["ap-south-1", "ap-south-2", "centralindia", "southindia", "westindia"],
        "allowed_domains": [".in", ".co.in", "ap-south"],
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
        "allowed_domains": [".us", ".com", "us-east", "us-west"],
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


class DataResidencyGuard:
    """Enforce data residency rules per agent's configured region.

    v2 (2026-04-22): accepts an optional ``guard`` parameter so every
    ``check_endpoint`` / ``enforce`` call emits an audit row. Before v2
    this control enforced silently — regulators asking *"prove data
    never left EU"* got no audit trail of allowed egresses, only
    evidence of blocked ones (and even those were raised, not emitted).
    """

    def __init__(self, agent_region: str = "IN", strict: bool = True, *, guard: object | None = None):
        self.region = agent_region.upper()
        self.strict = strict
        self.rules = REGION_RULES.get(self.region, {})
        self.guard = guard

    def _emit(self, endpoint: str, context: str, violation: ResidencyViolation | None) -> None:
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
                    "endpoint": endpoint[:256],  # cap to keep audit row slim
                    "context": context,
                    "strict": self.strict,
                },
                result={
                    "allowed": allowed,
                    "violation_rule": violation.violated_rule if violation else None,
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

    def check_endpoint(self, endpoint: str, context: str = "tool_call") -> ResidencyViolation | None:
        """Check if an endpoint URL violates data residency rules.

        Emits an audit row for every call — allow OR block — so the
        operator has a paper trail of every egress attempt and its
        verdict.
        """
        if not endpoint or not self.rules:
            # No rules configured or empty endpoint — treat as pass,
            # but still emit so the regulator knows a check occurred.
            self._emit(endpoint, context, None)
            return None

        url_lower = endpoint.lower()

        # Check blocked regions
        for blocked in self.rules.get("blocked_regions", []):
            if blocked in url_lower:
                v = ResidencyViolation(
                    agent_region=self.region,
                    target_endpoint=endpoint,
                    violated_rule=f"Endpoint contains blocked region pattern: '{blocked}'",
                    regulation=self.rules.get("regulation", ""),
                )
                self._emit(endpoint, context, v)
                return v

        # In strict mode, endpoint must match at least one allowed pattern
        if self.strict:
            allowed = self.rules.get("allowed_clouds", []) + self.rules.get("allowed_domains", [])
            if allowed and not any(pat in url_lower for pat in allowed):
                # Allow localhost and internal IPs
                if not any(x in url_lower for x in ["localhost", "127.0.0.1", "10.", "172.", "192.168"]):
                    v = ResidencyViolation(
                        agent_region=self.region,
                        target_endpoint=endpoint,
                        violated_rule=f"Endpoint not in allowed list for region {self.region}",
                        regulation=self.rules.get("regulation", ""),
                    )
                    self._emit(endpoint, context, v)
                    return v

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
