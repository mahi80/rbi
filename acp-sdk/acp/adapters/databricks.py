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
import inspect
import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable, TypeVar

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

# Import shared cross-framework primitives from the Bedrock AgentCore
# adapter (PR #19) instead of redeclaring. This locks the heartbeat
# cadence consistency across LangGraph / AgentCore / Databricks
# dashboard graphs — see test_heartbeat_constant_imported_from_bedrock
# in tests/test_databricks_realdeploy.py for the contract.
from .bedrock_agentcore import HEARTBEAT_EVERY_N_TOOLS, _extract_tokens_cost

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

    # ── Real customer-deploy validation (v0.5.2) ────────────────────
    # Pre-v0.5.2 the adapter generated 14 config dicts (model, serving
    # endpoint, UC tools, evaluation, monitoring, traffic routing,
    # budget, notification, NL policy, ResponsesAgent...) but never
    # reached out to the ACP dashboard at runtime, and govern() on a
    # ChatAgent / ResponsesAgent instance fell through to _wrap_generic
    # which only iterates .tools — Databricks tools live in Unity
    # Catalog, not on the agent — so it was effectively a no-op.
    #
    # The three methods below mirror the Bedrock AgentCore PR #19
    # shape: emit_dashboard_heartbeat for direct POSTs,
    # wrap_chat_agent to instrument the .predict() boundary so each
    # invocation counts, and wrap_log_model_call to fire deploy-time
    # Q3 (Versioning) + Q13 (Compliance) signals at the
    # mlflow.pyfunc.log_model seam (the second integration point the
    # Scope D fixture has covered all along).

    def emit_dashboard_heartbeat(
        self,
        *,
        agent_id: str | None = None,
        extra_metrics: dict[str, Any] | None = None,
        timeout_seconds: float = 3.0,
    ) -> bool:
        """POST one heartbeat to the configured ACP dashboard.

        Reads ``ACP_DASHBOARD_URL`` from the environment. Returns True
        on a 2xx response, False otherwise — heartbeats are best-effort
        observability: a failed heartbeat must NOT break the
        ResponsesAgent.predict() call that triggered it. ``agent_id``
        defaults to the guard's agent_name. ``extra_metrics`` is merged
        into the body so callers can attach Databricks-specific
        signals (workspace_id, model registry version, UC catalog).
        """
        dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "").rstrip("/")
        if not dashboard_url:
            logger.debug("[Databricks heartbeat] ACP_DASHBOARD_URL unset; skipping")
            return False

        agent = agent_id or self.guard.config.agent_name
        metrics = self.guard.get_metrics()
        body = {
            "agent_id": agent,
            "framework": "databricks_mosaic",
            "business_unit": self.guard.config.tenant.business_unit,
            "iterations": metrics.get("iterations", 0),
            "cost_usd": metrics.get("cost_usd", 0.0),
            "override_rate": metrics.get("override_rate", 0.0),
            "ts": time.time(),
        }
        if extra_metrics:
            body.update(extra_metrics)

        try:
            req = urllib.request.Request(
                url=f"{dashboard_url}/api/agents/{agent}/heartbeat",
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-API-Key": os.environ.get("ACP_API_KEY", ""),
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                ok = 200 <= resp.status < 300
                if ok:
                    logger.debug(
                        f"[Databricks heartbeat] -> {dashboard_url} agent={agent} "
                        f"iter={body['iterations']} cost=${body['cost_usd']:.4f}"
                    )
                else:
                    logger.warning(
                        f"[Databricks heartbeat] non-2xx ({resp.status}) from dashboard"
                    )
                return ok
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            # Network failures must NOT break Mosaic AI Model Serving.
            # The serving endpoint keeps running; the heartbeat is
            # best-effort observability, not a control-plane gate.
            logger.debug(f"[Databricks heartbeat] failed (non-fatal): {e}")
            return False

    def wrap_chat_agent(self, agent: Any) -> Any:
        """Wrap a ``ChatAgent`` / ``ResponsesAgent`` with ACP governance.

        Monkey-patches ``agent.predict`` (sync) and ``agent.predict_stream``
        (async) so each call routes through pre/post_tool_call AND fires
        a heartbeat every ``HEARTBEAT_EVERY_N_TOOLS`` invocations.

        The two methods are wrapped independently — Mosaic AI agents
        often implement only one of the two (sync `predict` is required
        by the ResponsesAgent spec; `predict_stream` is optional). If
        only `predict` exists, only that one gets wrapped; same for the
        reverse.

        Returns the same agent object so the ``govern()`` contract holds.
        Idempotent (the ``_acp_wrapped`` marker on each method blocks
        double-wrap). Defensive: if neither `predict` nor `predict_stream`
        exists, log a warning and return unchanged — same graceful-
        degradation contract as the EvoAgentX adapter's wrap_workflow.

        Pins ``agent._acp_guard`` so callers (and the Scope D verifier)
        can introspect post-govern state. This is the convention the
        OpenAI Agents wrapper, MCP wrapper, and Bedrock AgentCore
        wrapper (post-PR #19) all use.
        """
        predict_fn = getattr(agent, "predict", None)
        stream_fn = getattr(agent, "predict_stream", None)

        if predict_fn is None and stream_fn is None:
            logger.warning(
                "DatabricksAdapter.wrap_chat_agent: object %r has neither "
                ".predict() nor .predict_stream() — skipping governance wrap",
                type(agent).__name__,
            )
            return agent

        guard = self.guard
        adapter = self
        cls_name = type(agent).__name__

        if predict_fn is not None and not getattr(predict_fn, "_acp_wrapped", False):
            tool_name = f"databricks.predict.{cls_name}"
            is_async = inspect.iscoroutinefunction(predict_fn)

            if is_async:

                @functools.wraps(predict_fn)
                async def async_governed_predict(*args: Any, **kwargs: Any) -> Any:
                    try:
                        guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
                    except ACPViolation:
                        raise
                    try:
                        result = await predict_fn(*args, **kwargs)
                        tokens, cost = _extract_tokens_cost(result)
                        guard.post_tool_call(
                            tool_name=tool_name, result=result,
                            tokens_used=tokens, cost_usd=cost, success=True,
                        )
                        if guard.state.tool_call_count % HEARTBEAT_EVERY_N_TOOLS == 0:
                            adapter.emit_dashboard_heartbeat()
                        return result
                    except Exception as e:
                        guard.post_tool_call(
                            tool_name=tool_name, success=False,
                            error=str(e), exception=e,
                        )
                        raise

                async_governed_predict._acp_wrapped = True  # type: ignore[attr-defined]
                governed_predict: Callable = async_governed_predict
            else:

                @functools.wraps(predict_fn)
                def sync_governed_predict(*args: Any, **kwargs: Any) -> Any:
                    try:
                        guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
                    except ACPViolation:
                        raise
                    try:
                        result = predict_fn(*args, **kwargs)
                        tokens, cost = _extract_tokens_cost(result)
                        guard.post_tool_call(
                            tool_name=tool_name, result=result,
                            tokens_used=tokens, cost_usd=cost, success=True,
                        )
                        if guard.state.tool_call_count % HEARTBEAT_EVERY_N_TOOLS == 0:
                            adapter.emit_dashboard_heartbeat()
                        return result
                    except Exception as e:
                        guard.post_tool_call(
                            tool_name=tool_name, success=False,
                            error=str(e), exception=e,
                        )
                        raise

                sync_governed_predict._acp_wrapped = True  # type: ignore[attr-defined]
                governed_predict = sync_governed_predict

            try:
                agent.predict = governed_predict
            except (AttributeError, TypeError) as e:
                logger.warning(f"[Databricks] predict swap failed: {e}")

        if stream_fn is not None and not getattr(stream_fn, "_acp_wrapped", False):
            stream_tool_name = f"databricks.predict_stream.{cls_name}"
            # predict_stream is typically a generator (sync) or
            # async-generator (async). Use a thin wrapper that audits
            # entry/exit on the generator function itself — we don't
            # need to govern individual chunks because the Q1/Q11
            # accounting is per-call, not per-chunk.
            stream_is_async = (
                inspect.isasyncgenfunction(stream_fn)
                or inspect.iscoroutinefunction(stream_fn)
            )

            if stream_is_async:

                @functools.wraps(stream_fn)
                async def async_governed_stream(*args: Any, **kwargs: Any) -> Any:
                    try:
                        guard.pre_tool_call(tool_name=stream_tool_name, args=kwargs or {})
                    except ACPViolation:
                        raise
                    try:
                        # Materialize the async generator chunks so we
                        # can compute final cost on completion. For the
                        # demo's purposes this is fine; production use
                        # cases stream chunks to clients and keep the
                        # cost computation lightweight via _acp_cost
                        # on the final chunk.
                        chunks = []
                        async for chunk in stream_fn(*args, **kwargs):
                            chunks.append(chunk)
                        tokens, cost = _extract_tokens_cost(chunks[-1] if chunks else None)
                        guard.post_tool_call(
                            tool_name=stream_tool_name, result={"chunk_count": len(chunks)},
                            tokens_used=tokens, cost_usd=cost, success=True,
                        )
                        if guard.state.tool_call_count % HEARTBEAT_EVERY_N_TOOLS == 0:
                            adapter.emit_dashboard_heartbeat()
                        for c in chunks:
                            yield c
                    except Exception as e:
                        guard.post_tool_call(
                            tool_name=stream_tool_name, success=False,
                            error=str(e), exception=e,
                        )
                        raise

                async_governed_stream._acp_wrapped = True  # type: ignore[attr-defined]
                governed_stream: Callable = async_governed_stream
            else:

                @functools.wraps(stream_fn)
                def sync_governed_stream(*args: Any, **kwargs: Any) -> Any:
                    try:
                        guard.pre_tool_call(tool_name=stream_tool_name, args=kwargs or {})
                    except ACPViolation:
                        raise
                    try:
                        chunks = list(stream_fn(*args, **kwargs))
                        tokens, cost = _extract_tokens_cost(chunks[-1] if chunks else None)
                        guard.post_tool_call(
                            tool_name=stream_tool_name, result={"chunk_count": len(chunks)},
                            tokens_used=tokens, cost_usd=cost, success=True,
                        )
                        if guard.state.tool_call_count % HEARTBEAT_EVERY_N_TOOLS == 0:
                            adapter.emit_dashboard_heartbeat()
                        for c in chunks:
                            yield c
                    except Exception as e:
                        guard.post_tool_call(
                            tool_name=stream_tool_name, success=False,
                            error=str(e), exception=e,
                        )
                        raise

                sync_governed_stream._acp_wrapped = True  # type: ignore[attr-defined]
                governed_stream = sync_governed_stream

            try:
                agent.predict_stream = governed_stream
            except (AttributeError, TypeError) as e:
                logger.warning(f"[Databricks] predict_stream swap failed: {e}")

        try:
            setattr(agent, "_acp_guard", self.guard)
        except (AttributeError, TypeError):
            pass

        logger.info(
            "[ACP] Databricks Mosaic agent wrapped — %s.predict %s governed",
            cls_name,
            "+ .predict_stream" if stream_fn is not None else "(no stream)",
            extra={"event": "auto_wrap", "acp_framework": "databricks_mosaic",
                   "acp_wrapped_count": int(predict_fn is not None) + int(stream_fn is not None),
                   "acp_agent": getattr(self.guard.config, "agent_name", "")},
        )
        return agent

    def wrap_log_model_call(self, log_model_callable: Callable | None = None) -> Callable:
        """Wrap ``mlflow.pyfunc.log_model`` so deploy-time governance fires.

        Returns a callable with the same signature as
        ``mlflow.pyfunc.log_model``. Each call fires:

          * ``pre_tool_call(tool_name="databricks.log_model")`` with the
            registration metadata (artifact_path, registered_model_name,
            signature) — Q3 Versioning gate
          * the real ``log_model`` runs
          * ``post_tool_call`` with the returned ModelInfo — Q13
            Compliance registry record

        Default arg ``None`` resolves the real ``mlflow.pyfunc.log_model``
        lazily, so the adapter doesn't import mlflow at module load
        (keeps the SDK light when Databricks isn't installed).

        Usage::

            from acp.adapters.databricks import DatabricksAdapter
            adapter = DatabricksAdapter(guard)
            governed_log_model = adapter.wrap_log_model_call()

            with mlflow.start_run():
                governed_log_model(
                    artifact_path="my_agent",
                    python_model=PortfolioAgent(),
                    registered_model_name="catalog.schema.portfolio_agent",
                )
        """
        guard = self.guard

        if log_model_callable is None:
            # Lazy import — adapter must NOT require mlflow at module load.
            try:
                import mlflow.pyfunc as _mlflow_pyfunc  # type: ignore
                log_model_callable = _mlflow_pyfunc.log_model
            except ImportError as e:
                raise ImportError(
                    "wrap_log_model_call() needs mlflow installed when called "
                    "without an explicit log_model_callable argument; "
                    f"got: {e}"
                ) from e

        @functools.wraps(log_model_callable)
        def governed_log_model(*args: Any, **kwargs: Any) -> Any:
            tool_name = "databricks.log_model"
            audit_args = {
                "artifact_path": kwargs.get("artifact_path", ""),
                "registered_model_name": kwargs.get("registered_model_name", ""),
                "signature_present": "signature" in kwargs,
                "python_model_class": (
                    type(kwargs.get("python_model")).__name__
                    if kwargs.get("python_model") is not None
                    else ""
                ),
            }
            try:
                guard.pre_tool_call(tool_name=tool_name, args=audit_args)
            except ACPViolation:
                raise
            try:
                result = log_model_callable(*args, **kwargs)
                guard.post_tool_call(
                    tool_name=tool_name, result=audit_args,
                    tokens_used=0, cost_usd=0.0, success=True,
                )
                logger.info(
                    f"[Databricks] log_model intercepted: artifact_path="
                    f"{audit_args['artifact_path']!r} "
                    f"registered_model_name={audit_args['registered_model_name']!r}"
                )
                return result
            except Exception as e:
                guard.post_tool_call(
                    tool_name=tool_name, success=False,
                    error=str(e), exception=e,
                )
                raise

        governed_log_model._acp_wrapped = True  # type: ignore[attr-defined]
        return governed_log_model
