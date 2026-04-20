"""Q6: Autonomy Tiers — Three-tier model with role-based access control.

ABG Risk: A plant operator must have lower autonomy than a CDO. An agent that can
autonomously raise SAP POs needs tiered controls. Wrong autonomy = control failure
reportable under ISO 45001.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import AutonomyConfig, AutonomyTier

logger = logging.getLogger("acp.autonomy")


@dataclass
class ApprovalRequest:
    """A pending human approval request."""

    request_id: str
    action: str
    tool_name: str
    args: dict[str, Any]
    user_role: str
    tier: AutonomyTier
    requested_at: float = field(default_factory=time.time)
    approved: bool | None = None
    approved_by: str = ""
    approved_at: float | None = None


class AutonomyGate:
    """Enforces autonomy tiers based on user roles.

    TIER 1 — Read-only Copilot: query, summarise, recommend
    TIER 2 — Supervised Execution: agent acts, human approves before commit
    TIER 3 — Autonomous: agent acts and commits, full audit trail

    Usage:
        gate = AutonomyGate(config)
        gate.check_permission("operator", "sap_create_po", {"amount": 50000})
        # Raises AutonomyViolation for TIER_1 users on write actions
    """

    def __init__(self, config: AutonomyConfig):
        self.config = config
        self._pending_approvals: list[ApprovalRequest] = []
        self._approval_log: list[dict[str, Any]] = []

    def get_tier(self, user_role: str) -> AutonomyTier:
        """Get autonomy tier for a user role."""
        return self.config.tier_role_mapping.get(user_role, self.config.default_tier)

    def check_permission(
        self,
        user_role: str,
        tool_name: str,
        args: dict[str, Any] | None = None,
    ) -> AutonomyTier:
        """Check if a user has permission for an action.

        Returns the tier if allowed.
        Raises AutonomyViolation if the action exceeds the user's tier.
        """
        tier = self.get_tier(user_role)
        is_write = self._is_write_action(tool_name)

        if tier == AutonomyTier.TIER_1 and is_write:
            raise AutonomyViolation(
                f"TIER_1 users ({user_role}) cannot perform write actions. "
                f"Tool: {tool_name}. Escalate to a manager for TIER_2 access."
            )

        if tier == AutonomyTier.TIER_2 and is_write:
            logger.info(
                f"[Q6] TIER_2 write requires approval: {tool_name} by {user_role}"
            )

        return tier

    def request_approval(
        self,
        request_id: str,
        user_role: str,
        tool_name: str,
        args: dict[str, Any] | None = None,
    ) -> ApprovalRequest:
        """Create an approval request for TIER_2 supervised execution."""
        tier = self.get_tier(user_role)
        req = ApprovalRequest(
            request_id=request_id,
            action="tool_call",
            tool_name=tool_name,
            args=args or {},
            user_role=user_role,
            tier=tier,
        )
        self._pending_approvals.append(req)
        logger.info(
            f"[Q6] Approval requested: {request_id} for {tool_name}",
            extra={"event": "control_action", "acp_control_q": "Q6",
                   "acp_request_id": request_id, "acp_tool": tool_name,
                   "acp_state": "requested"},
        )
        return req

    def approve(self, request_id: str, approved_by: str) -> None:
        """Approve a pending request."""
        for req in self._pending_approvals:
            if req.request_id == request_id:
                req.approved = True
                req.approved_by = approved_by
                req.approved_at = time.time()
                self._approval_log.append({
                    "request_id": request_id,
                    "action": "approved",
                    "by": approved_by,
                    "timestamp": time.time(),
                })
                logger.info(
                    f"[Q6] Approved: {request_id} by {approved_by}",
                    extra={"event": "control_action", "acp_control_q": "Q6",
                           "acp_request_id": request_id, "acp_state": "approved",
                           "acp_approved_by": approved_by},
                )
                return
        raise ValueError(f"Approval request {request_id} not found")

    def deny(self, request_id: str, denied_by: str, reason: str = "") -> None:
        """Deny a pending request."""
        for req in self._pending_approvals:
            if req.request_id == request_id:
                req.approved = False
                self._approval_log.append({
                    "request_id": request_id,
                    "action": "denied",
                    "by": denied_by,
                    "reason": reason,
                    "timestamp": time.time(),
                })
                logger.info(
                    f"[Q6] Denied: {request_id} by {denied_by}: {reason}",
                    extra={"event": "control_fired", "acp_control_q": "Q6",
                           "acp_request_id": request_id, "acp_state": "denied",
                           "acp_denied_by": denied_by, "acp_reason": str(reason)[:200]},
                )
                return
        raise ValueError(f"Approval request {request_id} not found")

    def _is_write_action(self, tool_name: str) -> bool:
        """Check if a tool name indicates a write/modify action."""
        return any(
            action in tool_name.lower()
            for action in self.config.require_approval_for
        )

    def get_pending(self) -> list[ApprovalRequest]:
        """Get all pending approval requests."""
        return [r for r in self._pending_approvals if r.approved is None]

    def get_approval_log(self) -> list[dict[str, Any]]:
        """Get full approval audit log."""
        return list(self._approval_log)


class AutonomyViolation(Exception):
    """Raised when an action exceeds the user's autonomy tier."""


class ApprovalRequired(Exception):
    """Raised when a TIER_2 write action requires human approval before execution."""

    def __init__(self, approval_id: str, tool_name: str, message: str = ""):
        self.approval_id = approval_id
        self.tool_name = tool_name
        super().__init__(message or f"Approval required: {approval_id} for {tool_name}")
