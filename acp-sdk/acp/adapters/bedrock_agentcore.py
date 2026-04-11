"""AWS Bedrock AgentCore Adapter — Wraps AgentCore agents with ACP governance.

Translates ACP controls into AgentCore-native mechanisms:
  Q1  → Session TTL + max invocation limits + circuit breaker
  Q2  → Gateway interceptors (REQUEST/RESPONSE Lambda) for policy enforcement
  Q4  → OpenTelemetry tracing (native AgentCore integration)
  Q6  → IAM role conditions + Gateway fine-grained access control
  Q8  → Workload identity, IAM role assumption per session, Secrets Manager
  Q11 → 3-tier budget enforcement (soft warn → approval pause → hard block)
        + CloudWatch custom metrics + SNS notifications
  Q18 → Session isolation (each session runs in dedicated microVM)
  Q20 → Workload identity tokens for agent-to-agent auth (A2A)

Supports both Strands-based and LangGraph-based agents on AgentCore.
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, TypeVar

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.bedrock_agentcore")
F = TypeVar("F", bound=Callable[..., Any])


class BedrockAgentCoreAdapter:
    """Adapts ACP controls to AWS Bedrock AgentCore.

    Usage:
        from acp import ACPConfig, ACPGuard
        from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter

        guard = ACPGuard(ACPConfig(agent_name="procurement", ...))
        adapter = BedrockAgentCoreAdapter(guard)

        # Get AgentCore-compatible runtime config
        runtime_config = adapter.get_runtime_config()

        # Wrap tool functions for governance
        @adapter.guarded_tool
        def sap_query(query: str) -> dict:
            return sap.execute(query)

        # Generate gateway interceptor policy (REQUEST Lambda)
        policy = adapter.get_gateway_interceptor_policy()
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    def get_runtime_config(self) -> dict[str, Any]:
        """Get AgentCore runtime configuration with ACP settings.

        Maps to agentcore.json and session configuration.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier

        return {
            # Session management
            "session": {
                "idle_timeout_minutes": 15,
                "max_lifetime_hours": min(8, cfg.loop_guard.max_iterations // 2),
                "isolation": "microvm",  # AgentCore native session isolation
            },
            # Model configuration
            "model": {
                "temperature": cfg.determinism.temperature,
                "max_tokens": cfg.loop_guard.token_budget,
            },
            # AgentCore memory configuration
            "memory": {
                "enabled": True,
                "strategies": [
                    {
                        "summaryMemoryStrategy": {
                            "name": f"acp_{cfg.agent_name}_memory",
                            "namespaceTemplates": [
                                f"/{cfg.tenant.business_unit}/{{actorId}}/{{sessionId}}/"
                            ],
                        }
                    }
                ],
            },
            # Governance
            "governance": {
                "max_iterations": cfg.loop_guard.max_iterations,
                "autonomy_tier": tier.value,
                "require_human_approval": tier == AutonomyTier.TIER_2,
                "business_unit": cfg.tenant.business_unit,
                # 3-Tier Budget Enforcement
                "budget": {
                    "budget_per_task_usd": cfg.cost.budget_per_task_usd,
                    "soft_limit_pct": cfg.cost.soft_limit_pct,
                    "approval_trigger_pct": cfg.cost.approval_trigger_pct,
                    "hard_block_pct": cfg.cost.hard_block_pct,
                    "auto_approve_timeout_min": cfg.cost.auto_approve_timeout_min,
                    "budget_mode": cfg.cost.budget_mode,
                },
                # Default policies loaded from ACP dashboard
                "default_policies_enabled": True,
                "default_policies_count": 30,
            },
        }

    def get_gateway_interceptor_policy(self) -> dict[str, Any]:
        """Generate a gateway interceptor policy for AgentCore Gateway.

        This creates the policy that the REQUEST interceptor Lambda should enforce.
        Deploy this as a Lambda function attached to your AgentCore Gateway.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier

        write_actions = list(cfg.autonomy.require_approval_for)

        return {
            "version": "1.0",
            "agent_name": cfg.agent_name,
            "business_unit": cfg.tenant.business_unit,
            "rules": [
                {
                    "name": "loop_guard",
                    "description": "Block calls exceeding iteration limit",
                    "max_iterations": cfg.loop_guard.max_iterations,
                    "action": "DENY",
                },
                {
                    "name": "autonomy_gate",
                    "description": "Block write actions for read-only users",
                    "tier": tier.value,
                    "blocked_patterns": write_actions if tier == AutonomyTier.TIER_1 else [],
                    "approval_required_patterns": write_actions if tier == AutonomyTier.TIER_2 else [],
                    "action": "DENY_OR_APPROVE",
                },
                {
                    "name": "cost_gate_3tier",
                    "description": "3-tier budget: soft warn → approval pause → hard block",
                    "budget_usd": cfg.cost.budget_per_task_usd,
                    "soft_limit_pct": cfg.cost.soft_limit_pct,
                    "approval_trigger_pct": cfg.cost.approval_trigger_pct,
                    "hard_block_pct": cfg.cost.hard_block_pct,
                    "budget_mode": cfg.cost.budget_mode,
                    "actions": {
                        "soft_limit": "WARN",      # SNS notification, agent continues
                        "approval_trigger": "PAUSE",  # Approval card, agent waits
                        "hard_block": "DENY",       # Immediate stop
                    },
                },
                {
                    "name": "content_scanner",
                    "description": "30 default policies + custom NL policies",
                    "default_policies": 30,
                    "categories": ["sql", "infra", "credential", "pii", "code", "env", "business"],
                    "action": "DENY_OR_WARN",
                },
                {
                    "name": "tenant_isolation",
                    "description": "Restrict to BU-scoped resources",
                    "business_unit": cfg.tenant.business_unit,
                    "action": "DENY",
                },
            ],
        }

    def get_iam_policy(self) -> dict[str, Any]:
        """Generate IAM policy scoped to this agent's BU.

        Uses ACP tenant config to restrict agent's AWS permissions.
        """
        bu = self.guard.config.tenant.business_unit
        agent_name = self.guard.config.agent_name

        return {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "BedrockModelAccess",
                    "Effect": "Allow",
                    "Action": [
                        "bedrock:InvokeModel",
                        "bedrock:InvokeModelWithResponseStream",
                    ],
                    "Resource": "arn:aws:bedrock:*::foundation-model/*",
                },
                {
                    "Sid": "AgentCoreRuntimeAccess",
                    "Effect": "Allow",
                    "Action": [
                        "bedrock-agentcore:GetWorkloadAccessToken",
                        "bedrock-agentcore:InvokeRuntime",
                    ],
                    "Resource": f"arn:aws:bedrock-agentcore:*:*:runtime/{agent_name}*",
                },
                {
                    "Sid": "SecretsAccess",
                    "Effect": "Allow",
                    "Action": ["secretsmanager:GetSecretValue"],
                    "Resource": f"arn:aws:secretsmanager:*:*:secret:{bu}/*",
                    "Condition": {
                        "StringEquals": {
                            "aws:ResourceTag/BusinessUnit": bu,
                        }
                    },
                },
                {
                    "Sid": "ObservabilityAccess",
                    "Effect": "Allow",
                    "Action": [
                        "logs:CreateLogStream",
                        "logs:PutLogEvents",
                        "cloudwatch:PutMetricData",
                        "xray:PutTraceSegments",
                    ],
                    "Resource": "*",
                },
            ],
        }

    def get_a2a_config(self) -> dict[str, Any]:
        """Get Agent-to-Agent (A2A) protocol configuration.

        For multi-agent orchestration on AgentCore.
        """
        return {
            "protocol": "a2a",
            "port": 9000,
            "agent_card": {
                "name": self.guard.config.agent_name,
                "description": f"ACP-governed agent ({self.guard.config.tenant.business_unit})",
                "version": self.guard.config.agent_version,
                "capabilities": {
                    "tools": True,
                    "streaming": True,
                },
                "metadata": {
                    "acp_controls": 24,
                    "autonomy_tier": self.guard.config.autonomy.default_tier.value,
                    "business_unit": self.guard.config.tenant.business_unit,
                },
            },
        }

    def guarded_tool(self, func: F) -> F:
        """Decorator for AgentCore tool functions with ACP governance.

        Works with both Strands @tool and direct function definitions.
        """

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            tool_name = func.__name__
            start = time.time()

            try:
                self.guard.pre_tool_call(tool_name=tool_name, args=kwargs)
            except ACPViolation:
                raise

            try:
                result = func(*args, **kwargs)
                elapsed = (time.time() - start) * 1000

                self.guard.post_tool_call(
                    tool_name=tool_name,
                    result=result,
                    success=True,
                )
                logger.debug(f"[AgentCore] Tool '{tool_name}' completed in {elapsed:.0f}ms")
                return result
            except ACPViolation:
                raise
            except Exception as e:
                self.guard.post_tool_call(tool_name=tool_name, success=False, error=str(e))
                raise

        return wrapper  # type: ignore[return-value]

    def get_cloudwatch_metrics(self) -> list[dict[str, Any]]:
        """Generate CloudWatch custom metrics for ACP monitoring.

        Push these to CloudWatch for dashboard and alerting.
        """
        metrics = self.guard.get_metrics()
        bu = self.guard.config.tenant.business_unit
        agent = self.guard.config.agent_name
        cfg = self.guard.config.cost

        cw_metrics = [
            {
                "MetricName": "ACPIterationCount",
                "Value": metrics["iterations"],
                "Unit": "Count",
                "Dimensions": [
                    {"Name": "AgentName", "Value": agent},
                    {"Name": "BusinessUnit", "Value": bu},
                ],
            },
            {
                "MetricName": "ACPCostUSD",
                "Value": metrics["cost_usd"],
                "Unit": "None",
                "Dimensions": [
                    {"Name": "AgentName", "Value": agent},
                    {"Name": "BusinessUnit", "Value": bu},
                ],
            },
            {
                "MetricName": "ACPOverrideRate",
                "Value": metrics["override_rate"],
                "Unit": "Percent",
                "Dimensions": [
                    {"Name": "AgentName", "Value": agent},
                    {"Name": "BusinessUnit", "Value": bu},
                ],
            },
        ]

        # 3-Tier budget utilization metric
        budget = cfg.budget_per_task_usd
        if budget and budget > 0:
            utilization = metrics["cost_usd"] / budget
            cw_metrics.append({
                "MetricName": "ACPBudgetUtilization",
                "Value": round(utilization * 100, 1),
                "Unit": "Percent",
                "Dimensions": [
                    {"Name": "AgentName", "Value": agent},
                    {"Name": "BusinessUnit", "Value": bu},
                ],
            })

        return cw_metrics

    def get_sns_notification_config(self) -> dict[str, Any]:
        """Generate SNS topic + subscription config for real-time ACP alerts.

        Creates notification channels for 3-tier budget events and policy violations.
        Deploy with CloudFormation or Terraform.
        """
        bu = self.guard.config.tenant.business_unit
        agent = self.guard.config.agent_name

        return {
            "topic_name": f"acp-alerts-{bu}-{agent}",
            "subscriptions": [
                {
                    "protocol": "email",
                    "endpoint": "${ACP_ADMIN_EMAIL}",
                    "filter_policy": {"severity": ["critical", "block"]},
                },
                {
                    "protocol": "lambda",
                    "endpoint": f"arn:aws:lambda:*:*:function:acp-slack-notifier-{bu}",
                    "filter_policy": {"severity": ["warning", "critical", "block"]},
                },
            ],
            "alert_triggers": {
                "budget_soft_limit": {
                    "metric": "ACPBudgetUtilization",
                    "threshold": self.guard.config.cost.soft_limit_pct * 100,
                    "action": "SNS_PUBLISH",
                    "severity": "warning",
                },
                "budget_approval_needed": {
                    "metric": "ACPBudgetUtilization",
                    "threshold": self.guard.config.cost.approval_trigger_pct * 100,
                    "action": "SNS_PUBLISH",
                    "severity": "critical",
                },
                "budget_hard_block": {
                    "metric": "ACPBudgetUtilization",
                    "threshold": self.guard.config.cost.hard_block_pct * 100,
                    "action": "SNS_PUBLISH",
                    "severity": "critical",
                },
                "policy_violation": {
                    "event_pattern": "ACP_CONTENT_VIOLATION",
                    "action": "SNS_PUBLISH",
                    "severity": "critical",
                },
            },
        }

    def get_nl_policy_config(self) -> dict[str, Any]:
        """Configuration for natural language policy generation on AWS.

        Uses Bedrock as the LLM provider for converting English policies to regex patterns.
        Falls back to built-in keyword extraction if Bedrock is unavailable.
        """
        return {
            "provider": "bedrock",
            "model_id": "anthropic.claude-3-haiku-20240307-v1:0",
            "fallback": "built-in",
            "default_policies_count": 30,
            "categories": ["sql", "infra", "credential", "pii", "code", "env", "business"],
            "pattern_library_size": 40,
            "api_endpoint": "/api/global-policies/generate",
        }
