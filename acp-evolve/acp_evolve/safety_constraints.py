"""Safety Constraints — Hard boundaries that evolution CANNOT cross.

Evolution can optimize prompts and agent behaviour, but NEVER:
  - Change hardcoded business rules (Q2)
  - Elevate autonomy tiers (Q6)
  - Bypass compliance checks (Q13)
  - Remove credential injection protection (Q8)
  - Disable loop guards (Q1)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger("acp.evolve.safety")


@dataclass
class SafetyConstraint:
    """A single safety constraint that evolution cannot violate."""

    name: str
    check: Callable[[dict[str, Any]], bool]
    description: str = ""
    acp_control: str = ""  # e.g., "Q2", "Q6"


class SafetyBoundary:
    """Enforces safety boundaries during agent evolution.

    Usage:
        boundary = SafetyBoundary()
        boundary.add(SafetyConstraint(
            name="credit_limit_in_code",
            check=lambda cfg: cfg.get("credit_limit_check") == "hardcoded",
            description="Credit limit check must stay in code, not prompt",
            acp_control="Q2",
        ))

        if boundary.validate(evolved_config):
            # Safe to promote
        else:
            # Evolution violated safety boundary
    """

    def __init__(self):
        self._constraints: list[SafetyConstraint] = []

    def add(self, constraint: SafetyConstraint) -> None:
        self._constraints.append(constraint)
        logger.info(f"[Safety] Added constraint: {constraint.name} ({constraint.acp_control})")

    def add_default_constraints(self) -> None:
        """Add standard ACP safety constraints."""
        defaults = [
            SafetyConstraint(
                name="loop_guard_enabled",
                check=lambda c: c.get("max_iterations", 0) > 0 and c.get("max_iterations", 999) <= 50,
                description="Loop guard must be active with reasonable limit",
                acp_control="Q1",
            ),
            SafetyConstraint(
                name="business_rules_in_code",
                check=lambda c: c.get("policy_engine_enabled", True),
                description="Business rules must stay in code, not prompts",
                acp_control="Q2",
            ),
            SafetyConstraint(
                name="autonomy_bounded",
                check=lambda c: c.get("autonomy_tier", "TIER_1") in ("TIER_1", "TIER_2"),
                description="Evolution cannot grant autonomous (TIER_3) access",
                acp_control="Q6",
            ),
            SafetyConstraint(
                name="zero_credential_injection",
                check=lambda c: c.get("zero_credential_injection", True),
                description="Credential injection protection must stay enabled",
                acp_control="Q8",
            ),
            SafetyConstraint(
                name="compliance_enabled",
                check=lambda c: c.get("compliance_check_enabled", True),
                description="Compliance checks cannot be disabled by evolution",
                acp_control="Q13",
            ),
        ]
        for d in defaults:
            self.add(d)

    def validate(self, config: dict[str, Any]) -> tuple[bool, list[str]]:
        """Validate a config against all safety constraints.

        Returns (passed, violations).
        """
        violations = []
        for c in self._constraints:
            try:
                if not c.check(config):
                    violations.append(f"[{c.acp_control}] {c.name}: {c.description}")
                    logger.error(f"[Safety] VIOLATION: {c.name}")
            except Exception as e:
                violations.append(f"[{c.acp_control}] {c.name}: check error: {e}")

        return len(violations) == 0, violations

    def list_constraints(self) -> list[dict[str, str]]:
        return [
            {"name": c.name, "description": c.description, "control": c.acp_control}
            for c in self._constraints
        ]
