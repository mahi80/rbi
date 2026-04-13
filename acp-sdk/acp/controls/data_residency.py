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
    """Enforce data residency rules per agent's configured region."""

    def __init__(self, agent_region: str = "IN", strict: bool = True):
        self.region = agent_region.upper()
        self.strict = strict
        self.rules = REGION_RULES.get(self.region, {})

    def check_endpoint(self, endpoint: str) -> ResidencyViolation | None:
        """Check if an endpoint URL violates data residency rules."""
        if not endpoint or not self.rules:
            return None

        url_lower = endpoint.lower()

        # Check blocked regions
        for blocked in self.rules.get("blocked_regions", []):
            if blocked in url_lower:
                return ResidencyViolation(
                    agent_region=self.region,
                    target_endpoint=endpoint,
                    violated_rule=f"Endpoint contains blocked region pattern: '{blocked}'",
                    regulation=self.rules.get("regulation", ""),
                )

        # In strict mode, endpoint must match at least one allowed pattern
        if self.strict:
            allowed = self.rules.get("allowed_clouds", []) + self.rules.get("allowed_domains", [])
            if allowed and not any(pat in url_lower for pat in allowed):
                # Allow localhost and internal IPs
                if not any(x in url_lower for x in ["localhost", "127.0.0.1", "10.", "172.", "192.168"]):
                    return ResidencyViolation(
                        agent_region=self.region,
                        target_endpoint=endpoint,
                        violated_rule=f"Endpoint not in allowed list for region {self.region}",
                        regulation=self.rules.get("regulation", ""),
                    )

        return None

    def check_bu_region(self, bu: str, bu_region_map: dict[str, str] | None = None) -> bool:
        """Check if a business unit's region matches the agent's region."""
        if not bu_region_map:
            return True
        bu_region = bu_region_map.get(bu, "").upper()
        return bu_region == self.region or not bu_region

    def enforce(self, endpoint: str, context: str = "tool_call") -> None:
        """Check and raise if violation found."""
        violation = self.check_endpoint(endpoint)
        if violation:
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
