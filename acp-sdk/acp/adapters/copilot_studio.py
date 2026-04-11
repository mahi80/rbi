"""Microsoft Copilot Studio Adapter — Wraps Copilot agents with ACP governance.

Translates ACP controls into Copilot Studio mechanisms:
  Q1  → Topic loop detection + fallback escalation
  Q2  → Power Automate flow with hardcoded approval conditions
  Q6  → Approval flow in Power Automate per user AAD group
  Q8  → Entra ID auth + AAD Conditional Access for sensitive connectors
  Q9  → Slot filling for deterministic data collection; generative for exploration
  Q13 → DLP policies via Power Platform admin center
  Q18 → Environment-level isolation per BU

Copilot Studio is primarily low-code/no-code, so this adapter generates:
  - Topic configurations (JSON) for import
  - Power Automate flow definitions for governance
  - DLP policy recommendations
  - REST API calls for programmatic agent management
"""

from __future__ import annotations

import logging
import time
from typing import Any

from ..config import AutonomyTier
from ..guard import ACPGuard

logger = logging.getLogger("acp.adapters.copilot_studio")


class CopilotStudioAdapter:
    """Adapts ACP controls to Microsoft Copilot Studio.

    Usage:
        adapter = CopilotStudioAdapter(guard)

        # Generate governance topic for import into Copilot Studio
        topic = adapter.generate_governance_topic()

        # Generate DLP policy recommendations
        dlp = adapter.get_dlp_policy()

        # Generate Power Automate approval flow definition
        flow = adapter.get_approval_flow_definition()
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    def generate_governance_topic(self) -> dict[str, Any]:
        """Generate a Copilot Studio system topic for ACP governance.

        This topic acts as a pre-check before any tool/action execution.
        Import this into your Copilot Studio agent as a system topic.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier

        return {
            "topicName": "ACP_Governance_Check",
            "description": f"ACP governance gate for {cfg.agent_name}",
            "triggerType": "system",
            "isSystemTopic": True,
            "nodes": [
                {
                    "type": "Condition",
                    "name": "CheckAutonomyTier",
                    "condition": f"user.aad_group IN {self._get_tier_groups(tier)}",
                    "trueBranch": "AllowAction",
                    "falseBranch": "EscalateToHuman",
                },
                {
                    "type": "Condition",
                    "name": "CheckIterationLimit",
                    "condition": f"conversation.iteration_count < {cfg.loop_guard.max_iterations}",
                    "trueBranch": "AllowAction",
                    "falseBranch": "LoopDetected",
                },
                {
                    "type": "Message",
                    "name": "LoopDetected",
                    "text": (
                        "I've reached the maximum number of steps for this request. "
                        "Let me connect you with a human agent for further assistance."
                    ),
                },
                {
                    "type": "TransferToAgent",
                    "name": "EscalateToHuman",
                    "message": "This action requires manager approval. Transferring to a human agent.",
                },
                {
                    "type": "Action",
                    "name": "AllowAction",
                    "actionType": "continue",
                },
            ],
        }

    def generate_escalation_topic(self) -> dict[str, Any]:
        """Generate an escalation topic for TIER_2 supervised execution."""
        return {
            "topicName": "ACP_Escalation",
            "description": "Handles escalation from ACP governance checks",
            "triggerPhrases": [
                "I need approval",
                "This requires manager sign-off",
                "Escalate this action",
            ],
            "nodes": [
                {
                    "type": "Message",
                    "text": (
                        "This action requires approval from your manager. "
                        "I'll send an approval request via Teams."
                    ),
                },
                {
                    "type": "Action",
                    "actionType": "power_automate",
                    "flowName": "ACP_Approval_Flow",
                    "inputs": {
                        "action_description": "{Topic.ActionDescription}",
                        "user_email": "{User.Email}",
                        "agent_name": self.guard.config.agent_name,
                        "business_unit": self.guard.config.tenant.business_unit,
                    },
                },
                {
                    "type": "Condition",
                    "condition": "ApprovalFlow.Approved == true",
                    "trueBranch": "ProceedWithAction",
                    "falseBranch": "ActionDenied",
                },
                {
                    "type": "Message",
                    "name": "ActionDenied",
                    "text": "The action was not approved. Let me know if you need anything else.",
                },
            ],
        }

    def get_dlp_policy(self) -> dict[str, Any]:
        """Generate DLP (Data Loss Prevention) policy for Power Platform.

        Maps ACP security controls to Copilot Studio DLP rules.
        """
        cfg = self.guard.config

        return {
            "policyName": f"ACP_{cfg.tenant.business_unit}_DLP",
            "description": f"ACP governance DLP policy for {cfg.tenant.business_unit}",
            "rules": [
                {
                    "name": "BlockSensitiveConnectors",
                    "description": "Block connectors that handle sensitive data across BU boundary",
                    "blockedConnectors": [
                        "sql_server" if cfg.security.data_classification.value == "RESTRICTED" else None,
                    ],
                    "classification": cfg.security.data_classification.value,
                },
                {
                    "name": "RequireAuthForHTTP",
                    "description": "All HTTP requests must use authenticated connections",
                    "httpPolicy": "authenticated_only",
                },
                {
                    "name": "BlockCrossEnvironment",
                    "description": "Prevent data flow between environments (BU isolation)",
                    "crossEnvironment": "blocked",
                    "allowedEnvironments": [cfg.tenant.business_unit],
                },
            ],
            "auditSettings": {
                "logAllActions": True,
                "retentionDays": cfg.compliance.retention_days,
                "sentinelIntegration": True,
            },
        }

    def get_approval_flow_definition(self) -> dict[str, Any]:
        """Generate Power Automate approval flow for TIER_2 actions.

        This flow sends a Teams approval card to the manager when
        a TIER_2 action requires human sign-off.
        """
        cfg = self.guard.config

        return {
            "flowName": "ACP_Approval_Flow",
            "trigger": "copilot_studio_action",
            "steps": [
                {
                    "type": "Teams_Approval",
                    "name": "RequestApproval",
                    "approvers": [f"{{manager_of_{cfg.tenant.business_unit}}}"],
                    "title": f"ACP Agent Action Approval — {cfg.agent_name}",
                    "details": (
                        f"Agent: {cfg.agent_name}\n"
                        f"Business Unit: {cfg.tenant.business_unit}\n"
                        f"Action: {{trigger.action_description}}\n"
                        f"User: {{trigger.user_email}}\n"
                        f"Risk Rating: {cfg.risk_rating.value}"
                    ),
                    "timeout_hours": 24,
                },
                {
                    "type": "Condition",
                    "condition": "approval.outcome == 'Approve'",
                    "trueAction": "ReturnApproved",
                    "falseAction": "ReturnDenied",
                },
                {
                    "type": "AuditLog",
                    "name": "LogDecision",
                    "logTo": "SharePoint_ACP_Audit",
                    "fields": {
                        "agent": cfg.agent_name,
                        "bu": cfg.tenant.business_unit,
                        "outcome": "{approval.outcome}",
                        "approver": "{approval.approver}",
                        "timestamp": "{utcNow()}",
                    },
                },
            ],
        }

    def get_environment_config(self) -> dict[str, Any]:
        """Generate Power Platform environment configuration for BU isolation."""
        bu = self.guard.config.tenant.business_unit

        return {
            "environmentName": f"ACP_{bu}",
            "type": "Sandbox" if self.guard.config.risk_rating.value in ("CRITICAL", "HIGH") else "Production",
            "securityGroup": f"SG_{bu}_Copilot_Users",
            "dlpPolicy": f"ACP_{bu}_DLP",
            "settings": {
                "enableAuditLogs": True,
                "enableMicrosoftPurview": True,
                "enableSentinelMonitoring": True,
                "dataResidency": self.guard.config.tenant.business_unit,
            },
        }

    def _get_tier_groups(self, tier: AutonomyTier) -> str:
        """Map autonomy tier to AAD groups."""
        groups = {
            AutonomyTier.TIER_1: "['Copilot_ReadOnly', 'Copilot_Operators']",
            AutonomyTier.TIER_2: "['Copilot_Managers', 'Copilot_ReadOnly', 'Copilot_Operators']",
            AutonomyTier.TIER_3: "['Copilot_Admins', 'Copilot_CDO']",
        }
        return groups.get(tier, "['Copilot_ReadOnly']")
