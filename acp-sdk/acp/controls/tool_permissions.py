"""Q30 Tool Permission Matrix — Per-agent allowlist/blocklist for MCP tools.

Enforces principle of least privilege: each agent can only call tools
it's explicitly authorized to use. Auto-detects destructive tools from
MCP annotations (destructiveHint, idempotentHint, openWorldHint).

Usage:
    from acp.controls.tool_permissions import ToolPermissionMatrix
    matrix = ToolPermissionMatrix(policies={
        "research_agent": {"allow": ["search", "read_file"], "deny": ["delete_file"]},
    })
    result = matrix.check("research_agent", "delete_file")
    # result.allowed == False, result.reason == "DENIED_BY_POLICY"
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger("acp.tool_permissions")


@dataclass
class ToolPermissionResult:
    """Result of a tool permission check."""

    allowed: bool = False
    tool_name: str = ""
    agent_name: str = ""
    reason: str = ""  # ALLOWED, DENIED_BY_POLICY, NOT_IN_ALLOWLIST, REQUIRES_APPROVAL, DESTRUCTIVE
    requires_approval: bool = False
    policy_source: str = ""  # "agent_policy", "bu_policy", "global_default"


@dataclass
class AgentToolPolicy:
    """Tool access policy for a single agent."""

    allow_list: list[str] = field(default_factory=list)  # Empty = allow all (unless deny blocks)
    deny_list: list[str] = field(default_factory=list)
    require_approval_list: list[str] = field(default_factory=list)
    bu: str = ""
    tier: str = ""  # TIER_1, TIER_2, TIER_3


# BU-level default policies — restrict high-risk BUs more aggressively
BU_DEFAULT_POLICIES: dict[str, dict] = {
    "banking": {
        "deny": ["delete_account", "transfer_funds", "modify_kyc", "drop_table"],
        "require_approval": ["create_account", "update_balance", "execute_sql"],
    },
    "wealth": {
        "deny": ["execute_trade", "liquidate_portfolio", "modify_kyc"],
        "require_approval": ["place_order", "rebalance_portfolio"],
    },
    "insurance": {
        "deny": ["approve_claim", "cancel_policy"],
        "require_approval": ["initiate_claim", "modify_premium"],
    },
}


class ToolPermissionMatrix:
    """Enforce per-agent tool access control with MCP annotation awareness.

    Evaluation order:
        1. Agent-level deny list (hard block)
        2. BU-level deny list (hard block)
        3. MCP destructiveHint annotation (requires approval)
        4. Agent-level require_approval list
        5. Agent-level allow list (if set, acts as allowlist)
        6. Default: allow (open) or deny (closed) based on default_deny
    """

    def __init__(
        self,
        policies: dict[str, dict] | None = None,
        bu_policies: dict[str, dict] | None = None,
        default_deny: bool = False,
        auto_escalate_destructive: bool = True,
    ):
        self.default_deny = default_deny
        self.auto_escalate_destructive = auto_escalate_destructive
        self._agent_policies: dict[str, AgentToolPolicy] = {}
        self._bu_policies = bu_policies or BU_DEFAULT_POLICIES

        if policies:
            for agent, config in policies.items():
                self._agent_policies[agent] = AgentToolPolicy(
                    allow_list=config.get("allow", []),
                    deny_list=config.get("deny", []),
                    require_approval_list=config.get("require_approval", []),
                    bu=config.get("bu", ""),
                    tier=config.get("tier", ""),
                )

    def register_agent(self, agent_name: str, policy: AgentToolPolicy) -> None:
        """Register or update an agent's tool policy."""
        self._agent_policies[agent_name] = policy

    def check(
        self,
        agent_name: str,
        tool_name: str,
        mcp_annotations: dict | None = None,
    ) -> ToolPermissionResult:
        """Check if an agent is allowed to call a specific tool.

        Args:
            agent_name: The agent requesting tool access.
            tool_name: The MCP tool being called.
            mcp_annotations: MCP tool annotations (destructiveHint, etc.).

        Returns:
            ToolPermissionResult with allowed/denied status and reason.
        """
        tool_lower = tool_name.lower()
        policy = self._agent_policies.get(agent_name)

        # 1. Agent-level deny list
        if policy and tool_lower in [t.lower() for t in policy.deny_list]:
            logger.warning(
                f"[Q30] DENIED: agent={agent_name} tool={tool_name} reason=AGENT_DENY_LIST",
                extra={"event": "control_fired", "acp_control_q": "Q30",
                       "acp_agent": agent_name, "acp_tool": tool_name,
                       "acp_verdict": "denied", "acp_reason": "AGENT_DENY_LIST"},
            )
            return ToolPermissionResult(
                allowed=False, tool_name=tool_name, agent_name=agent_name,
                reason="DENIED_BY_POLICY", policy_source="agent_policy",
            )

        # 2. BU-level deny list
        bu = policy.bu if policy else ""
        if bu and bu.lower() in self._bu_policies:
            bu_deny = self._bu_policies[bu.lower()].get("deny", [])
            if tool_lower in [t.lower() for t in bu_deny]:
                logger.warning(
                    f"[Q30] DENIED: agent={agent_name} tool={tool_name} reason=BU_DENY_LIST bu={bu}",
                    extra={"event": "control_fired", "acp_control_q": "Q30",
                           "acp_agent": agent_name, "acp_tool": tool_name,
                           "acp_verdict": "denied", "acp_reason": "BU_DENY_LIST",
                           "acp_bu": bu},
                )
                return ToolPermissionResult(
                    allowed=False, tool_name=tool_name, agent_name=agent_name,
                    reason="DENIED_BY_BU_POLICY", policy_source="bu_policy",
                )

        # 3. MCP destructiveHint annotation
        if mcp_annotations and self.auto_escalate_destructive:
            if mcp_annotations.get("destructiveHint", False):
                logger.info(
                    f"[Q30] APPROVAL_REQUIRED: agent={agent_name} tool={tool_name} reason=DESTRUCTIVE_HINT",
                    extra={"event": "control_action", "acp_control_q": "Q30",
                           "acp_agent": agent_name, "acp_tool": tool_name,
                           "acp_verdict": "requires_approval",
                           "acp_reason": "DESTRUCTIVE_HINT"},
                )
                return ToolPermissionResult(
                    allowed=True, tool_name=tool_name, agent_name=agent_name,
                    reason="REQUIRES_APPROVAL_DESTRUCTIVE", requires_approval=True,
                    policy_source="mcp_annotation",
                )

        # 4. Agent-level require_approval
        if policy and tool_lower in [t.lower() for t in policy.require_approval_list]:
            return ToolPermissionResult(
                allowed=True, tool_name=tool_name, agent_name=agent_name,
                reason="REQUIRES_APPROVAL", requires_approval=True,
                policy_source="agent_policy",
            )

        # 5. BU-level require_approval
        if bu and bu.lower() in self._bu_policies:
            bu_approval = self._bu_policies[bu.lower()].get("require_approval", [])
            if tool_lower in [t.lower() for t in bu_approval]:
                return ToolPermissionResult(
                    allowed=True, tool_name=tool_name, agent_name=agent_name,
                    reason="REQUIRES_APPROVAL", requires_approval=True,
                    policy_source="bu_policy",
                )

        # 6. Agent-level allow list (if set, acts as strict allowlist)
        if policy and policy.allow_list:
            if tool_lower in [t.lower() for t in policy.allow_list]:
                return ToolPermissionResult(
                    allowed=True, tool_name=tool_name, agent_name=agent_name,
                    reason="ALLOWED", policy_source="agent_policy",
                )
            logger.warning(
                f"[Q30] DENIED: agent={agent_name} tool={tool_name} reason=NOT_IN_ALLOWLIST",
                extra={"event": "control_fired", "acp_control_q": "Q30",
                       "acp_agent": agent_name, "acp_tool": tool_name,
                       "acp_verdict": "denied", "acp_reason": "NOT_IN_ALLOWLIST"},
            )
            return ToolPermissionResult(
                allowed=False, tool_name=tool_name, agent_name=agent_name,
                reason="NOT_IN_ALLOWLIST", policy_source="agent_policy",
            )

        # 7. Default policy
        if self.default_deny:
            return ToolPermissionResult(
                allowed=False, tool_name=tool_name, agent_name=agent_name,
                reason="DEFAULT_DENY", policy_source="global_default",
            )

        return ToolPermissionResult(
            allowed=True, tool_name=tool_name, agent_name=agent_name,
            reason="ALLOWED", policy_source="global_default",
        )

    def enforce(self, agent_name: str, tool_name: str,
                mcp_annotations: dict | None = None) -> ToolPermissionResult:
        """Check and raise if tool access is denied."""
        result = self.check(agent_name, tool_name, mcp_annotations)
        if not result.allowed:
            raise ToolAccessDenied(
                f"[ACP-Q30] TOOL_DENIED: agent='{agent_name}' cannot call tool='{tool_name}'. "
                f"Reason: {result.reason} (source: {result.policy_source})",
                result=result,
            )
        return result


class ToolAccessDenied(Exception):
    """Raised when an agent tries to call a tool it's not authorized for."""

    def __init__(self, message: str, result: ToolPermissionResult | None = None):
        super().__init__(message)
        self.result = result
