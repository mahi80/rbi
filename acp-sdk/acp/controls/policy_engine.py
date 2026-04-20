"""Q2: Policy Engine — Enforces business rules in code, not prompts.

ABG Risk: Credit limits, dispatch caps, CPCB compliance thresholds must NEVER live
inside an LLM prompt. Prompt drift can silently bypass business rules.
Golden rule: if a rule has a financial or safety consequence → code, not prompt.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger("acp.policy_engine")


@dataclass
class PolicyResult:
    """Result of a policy evaluation."""

    allowed: bool
    policy_name: str
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class Policy:
    """A single business rule enforced in code.

    Usage:
        credit_limit = Policy(
            name="credit_limit_check",
            description="PO amount must not exceed customer credit limit",
            check=lambda ctx: ctx["amount"] <= ctx["credit_limit"],
            deny_message="PO amount {amount} exceeds credit limit {credit_limit}",
        )
    """

    def __init__(
        self,
        name: str,
        check: Callable[[dict[str, Any]], bool],
        description: str = "",
        deny_message: str = "Policy violation",
        severity: str = "CRITICAL",
        applies_to: list[str] | None = None,
    ):
        self.name = name
        self.check = check
        self.description = description
        self.deny_message = deny_message
        self.severity = severity
        self.applies_to = applies_to  # list of tool names this policy applies to

    def evaluate(self, context: dict[str, Any]) -> PolicyResult:
        """Evaluate this policy against the given context."""
        try:
            allowed = self.check(context)
            reason = "" if allowed else self.deny_message.format(**context)
            return PolicyResult(allowed=allowed, policy_name=self.name, reason=reason)
        except Exception as e:
            return PolicyResult(
                allowed=False,
                policy_name=self.name,
                reason=f"Policy evaluation error: {e}",
            )


class PolicyEngine:
    """Manages and evaluates business rules for tool calls.

    Usage:
        engine = PolicyEngine()
        engine.add_policy(Policy(
            name="max_po_amount",
            check=lambda ctx: ctx.get("amount", 0) <= 1_000_000,
            deny_message="PO amount exceeds 10L limit",
            applies_to=["sap_create_po"],
        ))

        results = engine.evaluate("sap_create_po", {"amount": 500_000})
        if not all(r.allowed for r in results):
            blocked_policies = [r for r in results if not r.allowed]
            raise PolicyViolation(blocked_policies)
    """

    def __init__(self, enforce_strict: bool = True):
        self.enforce_strict = enforce_strict
        self._policies: list[Policy] = []
        self._evaluation_log: list[dict[str, Any]] = []

    def add_policy(self, policy: Policy) -> None:
        """Register a policy."""
        self._policies.append(policy)
        logger.info(
            f"[Q2] Registered policy: {policy.name}",
            extra={"event": "control_action", "acp_control_q": "Q2",
                   "acp_policy_name": policy.name, "acp_action": "register"},
        )

    def add_policies(self, policies: list[Policy]) -> None:
        """Register multiple policies."""
        for p in policies:
            self.add_policy(p)

    def evaluate(
        self, tool_name: str, context: dict[str, Any]
    ) -> list[PolicyResult]:
        """Evaluate all applicable policies for a tool call.

        Args:
            tool_name: The tool being called
            context: Arguments/context for the tool call

        Returns:
            List of PolicyResult objects

        Raises:
            PolicyViolation if enforce_strict=True and any policy is violated
        """
        applicable = [
            p for p in self._policies
            if p.applies_to is None or tool_name in p.applies_to
        ]

        results = []
        for policy in applicable:
            result = policy.evaluate(context)
            results.append(result)

            log_entry = {
                "tool": tool_name,
                "policy": result.policy_name,
                "allowed": result.allowed,
                "reason": result.reason,
            }
            self._evaluation_log.append(log_entry)

            if not result.allowed:
                logger.warning(
                    f"[Q2] Policy '{result.policy_name}' DENIED tool '{tool_name}': {result.reason}"
                )

        violations = [r for r in results if not r.allowed]
        if violations and self.enforce_strict:
            raise PolicyViolation(violations)

        return results

    def get_evaluation_log(self) -> list[dict[str, Any]]:
        """Return the full evaluation log for audit."""
        return list(self._evaluation_log)

    def list_policies(self) -> list[dict[str, str]]:
        """List all registered policies."""
        return [
            {"name": p.name, "description": p.description, "severity": p.severity}
            for p in self._policies
        ]


class PolicyViolation(Exception):
    """Raised when one or more policies are violated."""

    def __init__(self, violations: list[PolicyResult]):
        self.violations = violations
        names = ", ".join(v.policy_name for v in violations)
        reasons = "; ".join(v.reason for v in violations if v.reason)
        super().__init__(f"Policy violations: [{names}] — {reasons}")
