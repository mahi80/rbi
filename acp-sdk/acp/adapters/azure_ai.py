"""Azure AI Foundry Adapter — Wraps Azure AI Foundry agents with ACP governance.

Translates ACP controls into Azure AI Foundry mechanisms:
  Q1  → max_turns + MaxTurnsExceeded handling + tool_call_timeout
  Q3  → Agent versioning (agent_name:version) + deployment slots
  Q4  → AI Foundry tracing + Application Insights correlation
  Q6  → approval_required flag in tool definition + Teams approval card
  Q8  → Managed Identity for Azure resources; Key Vault references
  Q9  → response_format=json_object for structured; function calling for determinism
  Q11 → 3-tier budget enforcement + Teams adaptive cards for budget approvals
  Q13 → Microsoft Purview Compliance Manager integration
  Q18 → Azure AI project-level isolation per BU
  Q23 → AI Foundry evaluation datasets + red team tools

Supports both Azure AI Foundry Agent Service and Azure AI SDK patterns.
"""

from __future__ import annotations

import functools
import logging
import os
import time
from typing import Any, Callable, TypeVar

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.azure_ai_foundry")
F = TypeVar("F", bound=Callable[..., Any])


class AzureAIFoundryAdapter:
    """Adapts ACP controls to Azure AI Foundry Agent Service.

    Usage:
        from acp.adapters.azure_ai import AzureAIFoundryAdapter

        adapter = AzureAIFoundryAdapter(guard)

        # Get agent configuration for Foundry
        agent_config = adapter.get_agent_config()

        # Get thread configuration
        thread_config = adapter.get_thread_config()

        # Wrap tool functions
        @adapter.guarded_function
        def sap_query(query: str) -> dict:
            return sap.execute(query)

        # Generate Purview compliance mapping
        compliance = adapter.get_purview_config()
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    @staticmethod
    def _is_claude_deployment(deployment_name: str) -> bool:
        """Check whether a Foundry deployment name points at an Anthropic model.

        Matches common patterns like ``claude-opus-4-6``, ``claude-sonnet-4-6``,
        or ``Claude-Haiku-4-5``. Case-insensitive, prefix-based.
        """
        if not deployment_name:
            return False
        return "claude" in deployment_name.lower()

    def get_agent_config(self) -> dict[str, Any]:
        """Get Azure AI Foundry agent configuration.

        By default this targets an Azure OpenAI deployment (gpt-4o), mapping
        to ``AIProjectClient.agents.create_agent()`` parameters. When the
        environment declares a Foundry *inference* endpoint via
        ``AZURE_AI_FOUNDRY_ENDPOINT`` and the deployment name looks like a
        Claude model, the returned config switches ``provider`` and ``model``
        so that consumers (``PolicyLLM``, ``acp_govern``) can route through
        the ``azure-ai-inference`` SDK's ``ChatCompletionsClient`` instead of
        the Azure OpenAI client. This is additive — existing callers that only
        read ``name``/``metadata`` keep working.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier

        foundry_endpoint = os.environ.get("AZURE_AI_FOUNDRY_ENDPOINT", "")
        foundry_deployment = os.environ.get("AZURE_AI_FOUNDRY_DEPLOYMENT", "")
        use_foundry_claude = (
            bool(foundry_endpoint)
            and bool(foundry_deployment)
            and self._is_claude_deployment(foundry_deployment)
        )

        if use_foundry_claude:
            provider = "azure-ai-foundry"
            model = foundry_deployment
            endpoint = foundry_endpoint
        else:
            provider = "azure-openai"
            model = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
            endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "")

        return {
            "provider": provider,
            "model": model,
            "endpoint": endpoint,
            "name": cfg.agent_name,
            "instructions": None,  # Loaded from shared/instructions/ directory
            "temperature": cfg.determinism.temperature,
            "response_format": (
                {"type": "json_object"} if cfg.determinism.enforce_json_schema
                else {"type": "text"}
            ),
            "tool_resources": {},
            "metadata": {
                "acp_version": cfg.agent_version,
                "acp_bu": cfg.tenant.business_unit,
                "acp_tier": tier.value,
                "acp_risk": cfg.risk_rating.value,
            },
        }

    def get_thread_config(self) -> dict[str, Any]:
        """Get thread (conversation) configuration.

        Maps to AIProjectClient.agents.create_thread() and run parameters.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier

        config: dict[str, Any] = {
            "max_turns": cfg.loop_guard.max_iterations,
            "tool_call_timeout_sec": cfg.loop_guard.timeout_per_node_sec,
            "metadata": {
                "business_unit": cfg.tenant.business_unit,
                "autonomy_tier": tier.value,
            },
        }

        if tier == AutonomyTier.TIER_2:
            config["approval_required"] = True
            config["approval_channel"] = "teams"

        return config

    def get_tool_config(self, tool_name: str, requires_approval: bool = False) -> dict[str, Any]:
        """Get tool-level configuration for Foundry Agent Service.

        Foundry supports tool_choice for deterministic control.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier

        is_write = any(w in tool_name.lower() for w in cfg.autonomy.require_approval_for)
        needs_approval = requires_approval or (tier == AutonomyTier.TIER_2 and is_write)

        return {
            "type": "function",
            "function": {
                "name": tool_name,
            },
            "metadata": {
                "acp_approval_required": needs_approval,
                "acp_business_unit": cfg.tenant.business_unit,
            },
        }

    def get_versioning_config(self) -> dict[str, Any]:
        """Get agent versioning configuration for Foundry.

        Foundry supports agent_name:version references and deployment slots.
        """
        cfg = self.guard.config

        return {
            "agent_reference": f"{cfg.agent_name}:{cfg.agent_version}",
            "deployment_strategy": "blue_green",
            "rollback_enabled": True,
            "version_history_retention": 10,
            "approval_required_for_publish": cfg.risk_rating.value in ("CRITICAL", "HIGH"),
        }

    def get_purview_config(self) -> dict[str, Any]:
        """Generate Microsoft Purview compliance configuration.

        Maps ACP compliance controls to Purview policies.
        """
        cfg = self.guard.config

        return {
            "classification": {
                "sensitivity_label": cfg.security.data_classification.value,
                "business_unit": cfg.tenant.business_unit,
                "data_residency": "in",
            },
            "dlp_policies": [
                {
                    "name": f"ACP_{cfg.tenant.business_unit}_AgentDLP",
                    "rules": [
                        {
                            "name": "BlockCrossBUData",
                            "condition": "data.business_unit != agent.business_unit",
                            "action": "block_and_audit",
                        },
                        {
                            "name": "BlockCredentialInPrompt",
                            "condition": "prompt contains credential_pattern",
                            "action": "block_and_alert",
                        },
                    ],
                },
            ],
            "audit": {
                "log_all_agent_actions": True,
                "retention_days": cfg.compliance.retention_days,
                "sentinel_integration": True,
                "defender_for_cloud": True,
            },
            "compliance_frameworks": cfg.compliance.frameworks,
        }

    def get_project_config(self) -> dict[str, Any]:
        """Get Azure AI Foundry project configuration for BU isolation.

        Each BU gets its own Foundry project for data isolation.
        """
        bu = self.guard.config.tenant.business_unit

        return {
            "project_name": f"acp-{bu}",
            "resource_group": f"rg-acp-{bu}",
            "endpoint_pattern": f"https://acp-{bu}.services.ai.azure.com/api/projects/acp-{bu}",
            "rbac": {
                "agent_developers": f"SG_{bu}_AI_Developers",
                "agent_operators": f"SG_{bu}_AI_Operators",
                "agent_viewers": f"SG_{bu}_AI_Viewers",
            },
            "networking": {
                "private_endpoint": True,
                "vnet_integration": True,
            },
        }

    def get_evaluation_config(self) -> dict[str, Any]:
        """Get AI Foundry evaluation configuration for quality metrics (Q7).

        Uses Foundry's built-in evaluation datasets and custom metrics.
        """
        cfg = self.guard.config

        return {
            "evaluation_datasets": [
                f"acp_{cfg.tenant.business_unit}_golden_set",
            ],
            "metrics": [
                {"name": "groundedness", "threshold": 0.8},
                {"name": "relevance", "threshold": 0.85},
                {"name": "coherence", "threshold": 0.9},
                {"name": "fluency", "threshold": 0.9},
                {
                    "name": "acp_business_impact",
                    "type": "custom",
                    "threshold": cfg.quality.compliance_rate_target,
                },
            ],
            "continuous_evaluation": True,
            "alert_on_degradation": True,
        }

    def get_budget_config(self) -> dict[str, Any]:
        """Get 3-tier budget enforcement configuration for Azure.

        Uses Teams adaptive cards for budget approval workflow.
        """
        cfg = self.guard.config.cost

        return {
            "budget_per_task_usd": cfg.budget_per_task_usd,
            "budget_mode": cfg.budget_mode,
            "tiers": {
                "soft_limit": {
                    "threshold_pct": cfg.soft_limit_pct,
                    "action": "teams_notification",
                    "description": "Warning sent via Teams, agent continues",
                },
                "approval_trigger": {
                    "threshold_pct": cfg.approval_trigger_pct,
                    "action": "teams_approval_card",
                    "description": "Agent pauses, adaptive card sent for approval",
                    "auto_approve_timeout_min": cfg.auto_approve_timeout_min,
                },
                "hard_block": {
                    "threshold_pct": cfg.hard_block_pct,
                    "action": "immediate_stop",
                    "description": "Agent stopped, manual restart required",
                },
            },
        }

    def get_notification_config(self) -> dict[str, Any]:
        """Get Azure-native notification configuration.

        Uses Teams webhooks, Azure Monitor alerts, and Sentinel for real-time notifications.
        """
        bu = self.guard.config.tenant.business_unit
        agent = self.guard.config.agent_name

        return {
            "channels": {
                "teams": {
                    "webhook_url": "${TEAMS_WEBHOOK_URL}",
                    "adaptive_cards": True,
                    "events": ["budget_warning", "budget_approval", "policy_violation", "off_hours_access"],
                },
                "azure_monitor": {
                    "action_group": f"ag-acp-{bu}",
                    "alert_rules": [
                        {
                            "name": f"acp-budget-soft-{agent}",
                            "severity": 3,
                            "description": "Budget soft limit reached",
                        },
                        {
                            "name": f"acp-budget-hard-{agent}",
                            "severity": 1,
                            "description": "Budget hard block triggered",
                        },
                        {
                            "name": f"acp-policy-violation-{agent}",
                            "severity": 1,
                            "description": "Content policy violation detected",
                        },
                    ],
                },
                "sentinel": {
                    "workspace": f"acp-sentinel-{bu}",
                    "analytics_rules": ["ACP_BudgetExceeded", "ACP_PolicyViolation", "ACP_OffHoursAccess"],
                },
            },
            "off_hours_detection": {
                "enabled": True,
                "business_hours_start": 9,
                "business_hours_end": 18,
                "escalate_to_critical": True,
            },
        }

    def get_nl_policy_config(self) -> dict[str, Any]:
        """Configuration for natural language policy generation on Azure.

        Uses Azure OpenAI as the LLM provider for converting English policies to regex.
        Falls back to built-in keyword extraction if Azure OpenAI is unavailable.
        """
        return {
            "provider": "azure",
            "deployment": "${AZURE_OPENAI_DEPLOYMENT}",
            "endpoint": "${AZURE_OPENAI_ENDPOINT}",
            "fallback": "built-in",
            "default_policies_count": 30,
            "categories": ["sql", "infra", "credential", "pii", "code", "env", "business"],
            "pattern_library_size": 40,
            "api_endpoint": "/api/global-policies/generate",
        }

    def guarded_function(self, func: F) -> F:
        """Decorator for Azure AI Foundry function tools with ACP governance."""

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
                self.guard.post_tool_call(tool_name=tool_name, result=result, success=True)
                logger.debug(f"[Foundry] Tool '{tool_name}' completed in {elapsed:.0f}ms")
                return result
            except ACPViolation:
                raise
            except Exception as e:
                self.guard.post_tool_call(tool_name=tool_name, success=False, error=str(e))
                raise

        return wrapper  # type: ignore[return-value]


# Backward compatibility alias
AzureAIAdapter = AzureAIFoundryAdapter
