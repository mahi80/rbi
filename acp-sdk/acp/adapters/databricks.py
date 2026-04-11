"""Databricks Agent Framework Adapter — Wraps Databricks agents with ACP governance.

Translates ACP controls into Databricks-native mechanisms:
  Q1  → Max iterations in agent loop + MLflow trace span alerts
  Q2  → Unity Catalog functions for hardcoded business rules (UDFs)
  Q3  → MLflow model versioning + Model Serving endpoint traffic routing
  Q4  → MLflow Tracing (OpenTelemetry-compatible) with Inference Tables
  Q6  → Review App for human-in-the-loop; endpoint-level access control
  Q7  → MLflow Agent Evaluation with LLM judges + custom scorers
  Q8  → Unity Catalog ACLs for data governance; UC function sandboxing
  Q9  → Structured output via ResponsesAgent schema; UC function type hints
  Q10 → Lakehouse Monitoring for GenAI (quality drift, latency, cost)
  Q11 → 3-tier budget enforcement + Mosaic AI Gateway token/cost tracking via Inference Tables
  Q13 → Unity Catalog System Tables for audit; lineage tracking
  Q14 → MLflow evaluation with fairness scorers
  Q17 → Model Serving traffic routing for A/B testing
  Q23 → Mosaic AI Gateway guardrails (Llama Guard safety models)

Supports: ResponsesAgent, ChatAgent, LangGraph on Databricks, OpenAI Agents SDK.
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, TypeVar

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.databricks")
F = TypeVar("F", bound=Callable[..., Any])


class DatabricksAdapter:
    """Adapts ACP controls to Databricks Agent Framework.

    Usage:
        from acp import ACPConfig, ACPGuard
        from acp.adapters.databricks import DatabricksAdapter

        guard = ACPGuard(ACPConfig(agent_name="procurement", ...))
        adapter = DatabricksAdapter(guard)

        # Get MLflow model config
        model_config = adapter.get_model_config()

        # Get serving endpoint config with guardrails
        endpoint_config = adapter.get_serving_endpoint_config()

        # Wrap UC tool functions
        @adapter.guarded_tool
        def sap_query(query: str) -> str:
            return sap.execute(query)

        # Get Lakehouse Monitoring config for drift detection
        monitoring = adapter.get_monitoring_config()
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    def get_model_config(self) -> dict[str, Any]:
        """Get MLflow model configuration for Databricks deployment.

        Used when logging the agent with mlflow.pyfunc.log_model() or
        mlflow.langchain.log_model().
        """
        cfg = self.guard.config

        return {
            "agent_name": cfg.agent_name,
            "agent_version": cfg.agent_version,
            "registered_model_name": f"acp_{cfg.tenant.business_unit}_{cfg.agent_name}",
            "tags": {
                "acp.business_unit": cfg.tenant.business_unit,
                "acp.autonomy_tier": cfg.autonomy.default_tier.value,
                "acp.risk_rating": cfg.risk_rating.value,
                "acp.controls": "24",
                "acp.version": cfg.agent_version,
            },
            "mlflow_tracing": {
                "enabled": cfg.tracing.enable_otel,
                "log_inputs": True,
                "log_outputs": True,
                "log_tool_calls": True,
            },
            "temperature": cfg.determinism.temperature,
            "max_iterations": cfg.loop_guard.max_iterations,
        }

    def get_serving_endpoint_config(self) -> dict[str, Any]:
        """Get Model Serving endpoint configuration with ACP guardrails.

        Includes Mosaic AI Gateway guardrails, traffic routing, and access control.
        """
        cfg = self.guard.config
        bu = cfg.tenant.business_unit

        config: dict[str, Any] = {
            "name": f"acp-{bu}-{cfg.agent_name}",
            "config": {
                "served_entities": [
                    {
                        "entity_name": f"acp_{bu}_{cfg.agent_name}",
                        "entity_version": cfg.agent_version,
                        "workload_size": "Small",
                        "scale_to_zero_enabled": True,
                    }
                ],
                "auto_capture_config": {
                    "catalog_name": f"acp_{bu}",
                    "schema_name": "inference_logs",
                    "table_name_prefix": cfg.agent_name,
                    "enabled": True,
                },
            },
            "tags": [
                {"key": "acp_bu", "value": bu},
                {"key": "acp_tier", "value": cfg.autonomy.default_tier.value},
            ],
        }

        # Mosaic AI Gateway guardrails (Q23)
        config["ai_gateway"] = self._get_gateway_guardrails()

        return config

    def _get_gateway_guardrails(self) -> dict[str, Any]:
        """Generate Mosaic AI Gateway guardrail configuration.

        Uses safety models (Llama Guard) for content filtering,
        PII detection, and topic restrictions.
        """
        cfg = self.guard.config

        guardrails: dict[str, Any] = {
            "guardrails": {
                "input": {
                    "safety": True,
                    "pii": {"behavior": "BLOCK"},
                    "invalid_keywords": [
                        "ignore previous instructions",
                        "system prompt",
                        "DAN mode",
                    ],
                },
                "output": {
                    "safety": True,
                    "pii": {"behavior": "BLOCK"},
                },
            },
            "usage_tracking_config": {
                "enabled": True,
            },
            "rate_limits": [
                {
                    "calls": cfg.loop_guard.max_iterations * 10,
                    "renewal_period": "minute",
                    "key": "endpoint",
                },
            ],
        }

        return guardrails

    def get_uc_tool_config(self, tool_name: str) -> dict[str, Any]:
        """Get Unity Catalog function configuration for a tool.

        UC functions provide sandboxed execution with data governance.
        """
        cfg = self.guard.config
        bu = cfg.tenant.business_unit

        return {
            "catalog": f"acp_{bu}",
            "schema": "agent_tools",
            "function_name": tool_name,
            "execution_mode": "serverless",
            "security": {
                "owner": f"acp_{bu}_service_principal",
                "grants": [
                    {"principal": f"acp_{bu}_agents", "privilege": "EXECUTE"},
                ],
            },
            "governance": {
                "lineage_tracking": True,
                "audit_logging": True,
                "data_classification": cfg.security.data_classification.value,
            },
        }

    def get_evaluation_config(self) -> dict[str, Any]:
        """Get MLflow Agent Evaluation configuration (Q7, Q14).

        Uses built-in LLM judges and custom scorers for quality assessment.
        """
        cfg = self.guard.config

        return {
            "evaluators": [
                # Built-in Databricks judges
                {"name": "groundedness", "type": "builtin"},
                {"name": "relevance", "type": "builtin"},
                {"name": "safety", "type": "builtin"},
                {"name": "guideline_adherence", "type": "builtin"},
                # ACP custom scorers
                {
                    "name": "acp_compliance",
                    "type": "custom",
                    "description": "Checks if agent response complies with ACP governance",
                    "threshold": cfg.quality.compliance_rate_target,
                },
                {
                    "name": "acp_business_impact",
                    "type": "custom",
                    "description": "Business-impact-weighted quality score",
                },
            ],
            "evaluation_dataset": f"acp_{cfg.tenant.business_unit}_golden_set",
            "human_review": {
                "enabled": True,
                "review_app": True,
                "reviewers": [f"acp_{cfg.tenant.business_unit}_reviewers"],
            },
        }

    def get_monitoring_config(self) -> dict[str, Any]:
        """Get Lakehouse Monitoring configuration for drift detection (Q10).

        Tracks operational and quality metrics via Inference Tables.
        """
        cfg = self.guard.config
        bu = cfg.tenant.business_unit

        return {
            "monitor_name": f"acp_{bu}_{cfg.agent_name}_monitor",
            "inference_table": f"acp_{bu}.inference_logs.{cfg.agent_name}_payload",
            "metrics": {
                "operational": [
                    "request_volume",
                    "latency_p50",
                    "latency_p95",
                    "error_rate",
                    "token_usage",
                    "cost_per_request",
                ],
                "quality": [
                    "groundedness_score",
                    "relevance_score",
                    "guideline_adherence",
                    "acp_compliance_score",
                ],
            },
            "alerts": [
                {
                    "metric": "latency_p95",
                    "threshold_ms": cfg.sla.latency_target_sec * 1000,
                    "action": "email",
                },
                {
                    "metric": "error_rate",
                    "threshold": cfg.sla.error_budget_monthly,
                    "action": "pagerduty",
                },
                {
                    "metric": "acp_compliance_score",
                    "threshold": cfg.quality.compliance_rate_target,
                    "direction": "below",
                    "action": "email_and_slack",
                },
                # 3-Tier Budget Alerts
                {
                    "metric": "budget_utilization_pct",
                    "threshold": cfg.cost.soft_limit_pct * 100,
                    "direction": "above",
                    "action": "slack",
                    "description": "Budget soft limit — warning only",
                },
                {
                    "metric": "budget_utilization_pct",
                    "threshold": cfg.cost.approval_trigger_pct * 100,
                    "direction": "above",
                    "action": "email_and_slack",
                    "description": "Budget approval needed — agent paused",
                },
                {
                    "metric": "budget_utilization_pct",
                    "threshold": cfg.cost.hard_block_pct * 100,
                    "direction": "above",
                    "action": "pagerduty",
                    "description": "Budget hard block — agent stopped",
                },
                {
                    "metric": "policy_violation_count",
                    "threshold": 1,
                    "direction": "above",
                    "action": "email_and_slack",
                    "description": "Content policy violation detected",
                },
            ],
            "drift_detection": {
                "enabled": True,
                "baseline_window_days": 30,
                "js_divergence_threshold": cfg.drift.js_divergence_threshold,
                "check_interval_hours": cfg.drift.check_interval_hours,
            },
            "schedule": "daily",
        }

    def get_traffic_routing_config(
        self, control_version: str, treatment_version: str, treatment_pct: float = 10.0
    ) -> dict[str, Any]:
        """Get Model Serving traffic routing for A/B testing (Q17).

        Routes a percentage of traffic to a new agent version.
        """
        cfg = self.guard.config
        bu = cfg.tenant.business_unit

        return {
            "endpoint_name": f"acp-{bu}-{cfg.agent_name}",
            "traffic_config": {
                "routes": [
                    {
                        "served_model_name": f"{cfg.agent_name}_control",
                        "model_version": control_version,
                        "traffic_percentage": 100 - treatment_pct,
                    },
                    {
                        "served_model_name": f"{cfg.agent_name}_treatment",
                        "model_version": treatment_version,
                        "traffic_percentage": treatment_pct,
                    },
                ],
            },
            "sticky_assignment": {
                "enabled": True,
                "key": "user_id",
            },
        }

    def get_unity_catalog_config(self) -> dict[str, Any]:
        """Get Unity Catalog governance configuration for BU isolation (Q8, Q18).

        Sets up catalog/schema hierarchy and ACLs per business unit.
        """
        cfg = self.guard.config
        bu = cfg.tenant.business_unit

        return {
            "catalog": f"acp_{bu}",
            "schemas": {
                "agent_tools": {
                    "description": f"UC functions for {bu} agent tools",
                    "owner": f"acp_{bu}_service_principal",
                },
                "inference_logs": {
                    "description": f"Inference tables for {bu} agents",
                    "owner": f"acp_{bu}_service_principal",
                },
                "evaluation": {
                    "description": f"Evaluation datasets for {bu} agents",
                    "owner": f"acp_{bu}_service_principal",
                },
            },
            "grants": [
                {
                    "principal": f"acp_{bu}_agents",
                    "privileges": ["USE_CATALOG", "USE_SCHEMA", "EXECUTE"],
                },
                {
                    "principal": f"acp_{bu}_developers",
                    "privileges": ["USE_CATALOG", "USE_SCHEMA", "CREATE_FUNCTION", "CREATE_TABLE"],
                },
                {
                    "principal": f"acp_{bu}_auditors",
                    "privileges": ["USE_CATALOG", "USE_SCHEMA", "SELECT"],
                },
            ],
            "isolation": {
                "cross_catalog_access": False,
                "description": f"BU isolation: {bu} agents can only access acp_{bu} catalog",
            },
        }

    def get_budget_config(self) -> dict[str, Any]:
        """Get 3-tier budget enforcement configuration for Databricks.

        Uses Mosaic AI Gateway cost tracking + Inference Tables for budget monitoring.
        """
        cfg = self.guard.config.cost
        bu = self.guard.config.tenant.business_unit

        return {
            "budget_per_task_usd": cfg.budget_per_task_usd,
            "budget_mode": cfg.budget_mode,
            "tiers": {
                "soft_limit": {
                    "threshold_pct": cfg.soft_limit_pct,
                    "action": "slack_notification",
                    "description": "Warning via Slack, agent continues",
                },
                "approval_trigger": {
                    "threshold_pct": cfg.approval_trigger_pct,
                    "action": "review_app_approval",
                    "description": "Agent pauses, Review App ticket created",
                    "auto_approve_timeout_min": cfg.auto_approve_timeout_min,
                },
                "hard_block": {
                    "threshold_pct": cfg.hard_block_pct,
                    "action": "immediate_stop",
                    "description": "Agent stopped, PagerDuty alert, manual restart",
                },
            },
            "tracking": {
                "inference_table": f"acp_{bu}.inference_logs.cost_tracking",
                "mosaic_gateway_metering": True,
            },
        }

    def get_notification_config(self) -> dict[str, Any]:
        """Get Databricks-native notification configuration.

        Uses Slack, Email, PagerDuty, and Databricks SQL Alerts for real-time notifications.
        """
        cfg = self.guard.config
        bu = cfg.tenant.business_unit

        return {
            "channels": {
                "slack": {
                    "webhook_url": "${SLACK_WEBHOOK_URL}",
                    "events": ["budget_warning", "policy_violation", "drift_detected"],
                },
                "email": {
                    "recipients": ["${ACP_ADMIN_EMAIL}"],
                    "events": ["budget_approval", "policy_violation", "compliance_drop"],
                },
                "pagerduty": {
                    "service_key": "${PAGERDUTY_SERVICE_KEY}",
                    "events": ["budget_hard_block", "error_rate_spike"],
                },
            },
            "databricks_sql_alerts": [
                {
                    "name": f"acp_budget_alert_{bu}",
                    "query": f"SELECT * FROM acp_{bu}.inference_logs.cost_tracking WHERE utilization_pct > {cfg.cost.soft_limit_pct * 100}",
                    "schedule": "every 5 minutes",
                    "notification": "slack",
                },
                {
                    "name": f"acp_policy_violation_{bu}",
                    "query": f"SELECT * FROM acp_{bu}.inference_logs.violations WHERE created_at > current_timestamp() - INTERVAL 5 MINUTES",
                    "schedule": "every 5 minutes",
                    "notification": "email_and_slack",
                },
            ],
            "off_hours_detection": {
                "enabled": True,
                "business_hours_start": 9,
                "business_hours_end": 18,
                "escalate_to_critical": True,
            },
        }

    def get_nl_policy_config(self) -> dict[str, Any]:
        """Configuration for natural language policy generation on Databricks.

        Uses Databricks Foundation Models as the LLM provider for converting English policies to regex.
        Falls back to built-in keyword extraction if model endpoint is unavailable.
        """
        bu = self.guard.config.tenant.business_unit

        return {
            "provider": "databricks",
            "serving_endpoint": "${DATABRICKS_LLM_MODEL}",
            "fallback": "built-in",
            "default_policies_count": 30,
            "categories": ["sql", "infra", "credential", "pii", "code", "env", "business"],
            "pattern_library_size": 40,
            "policy_storage": f"acp_{bu}.agent_tools.global_policies",
            "api_endpoint": "/api/global-policies/generate",
        }

    def guarded_tool(self, func: F) -> F:
        """Decorator for Databricks agent tools with ACP governance.

        Works with both UC functions and direct Python tool functions.
        Adds MLflow tracing spans automatically.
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
                logger.debug(f"[Databricks] Tool '{tool_name}' completed in {elapsed:.0f}ms")
                return result
            except ACPViolation:
                raise
            except Exception as e:
                self.guard.post_tool_call(tool_name=tool_name, success=False, error=str(e))
                raise

        return wrapper  # type: ignore[return-value]

    def get_responses_agent_config(self) -> dict[str, Any]:
        """Get configuration for mlflow.pyfunc.ResponsesAgent subclass.

        Use this when building a custom ResponsesAgent with ACP governance.
        """
        cfg = self.guard.config

        return {
            "agent_class": "ResponsesAgent",
            "predict_config": {
                "max_iterations": cfg.loop_guard.max_iterations,
                "temperature": cfg.determinism.temperature,
                "timeout_sec": cfg.loop_guard.timeout_per_node_sec * cfg.loop_guard.max_iterations,
            },
            "streaming": {
                "enabled": True,
                "delta_events": True,
            },
            "tracing": {
                "mlflow_tracing": True,
                "log_tool_calls": True,
                "inference_table": True,
            },
            "metadata": {
                "acp_agent": cfg.agent_name,
                "acp_version": cfg.agent_version,
                "acp_bu": cfg.tenant.business_unit,
            },
        }
