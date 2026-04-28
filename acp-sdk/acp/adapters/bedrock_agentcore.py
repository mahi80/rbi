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

logger = logging.getLogger("acp.adapters.bedrock_agentcore")
F = TypeVar("F", bound=Callable[..., Any])

# Per-process counter for the dashboard heartbeat cadence. The adapter
# emits one heartbeat every ``HEARTBEAT_EVERY_N_TOOLS`` governed tool
# calls — same cadence as ``scripts/banking_demo_agent.py`` (the
# LangGraph reference), so dashboard graphs stay comparable across
# frameworks.
HEARTBEAT_EVERY_N_TOOLS = 5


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

    # ── Real customer-deploy validation (v0.5.1) ────────────────────
    # Pre-v0.5.1 the adapter generated configs (runtime, gateway, IAM,
    # CloudWatch metrics, SNS topics) but never reached out to the ACP
    # dashboard at runtime. Live LangGraph agents on vm-mirofish send
    # heartbeats every 5 tool calls; AgentCore agents had no equivalent
    # path, so the dashboard ``/agents/{id}/monitor`` view stayed empty
    # for AgentCore-hosted workloads. The two methods below close that
    # gap: ``emit_dashboard_heartbeat`` for direct POSTs and
    # ``wrap_agentcore_app`` to instrument the BedrockAgentCoreApp
    # entrypoint so each invoke counts.

    def emit_dashboard_heartbeat(
        self,
        *,
        agent_id: str | None = None,
        extra_metrics: dict[str, Any] | None = None,
        timeout_seconds: float = 3.0,
    ) -> bool:
        """POST one heartbeat to the configured ACP dashboard.

        Reads ``ACP_DASHBOARD_URL`` from the environment (or
        ``self.guard.config.dashboard_url`` if set on the guard).
        Returns True on a 2xx response, False otherwise — caller is
        expected to treat heartbeats as best-effort: a failed
        heartbeat must NOT break agent execution.

        ``agent_id`` defaults to the guard's agent_name. ``extra_metrics``
        is merged into the body so callers can attach AgentCore-specific
        signals (session id, gateway interceptor counters, etc.).
        """
        dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "").rstrip("/")
        if not dashboard_url:
            logger.debug("[AgentCore heartbeat] ACP_DASHBOARD_URL unset; skipping")
            return False

        agent = agent_id or self.guard.config.agent_name
        metrics = self.guard.get_metrics()
        body = {
            "agent_id": agent,
            "framework": "bedrock_agentcore",
            "business_unit": self.guard.config.tenant.business_unit,
            "iterations": metrics.get("iterations", 0),
            "cost_usd": metrics.get("cost_usd", 0.0),
            "override_rate": metrics.get("override_rate", 0.0),
            "ts": time.time(),
        }
        if extra_metrics:
            # Caller-supplied keys take precedence over guard metrics
            # so AgentCore-specific telemetry (session_id, region) wins.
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
                        f"[AgentCore heartbeat] -> {dashboard_url} agent={agent} "
                        f"iter={body['iterations']} cost=${body['cost_usd']:.4f}"
                    )
                else:
                    logger.warning(
                        f"[AgentCore heartbeat] non-2xx ({resp.status}) from dashboard"
                    )
                return ok
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            # Network failures must NOT break agent execution. The
            # AgentCore runtime keeps running; the heartbeat is
            # best-effort observability, not a control-plane gate.
            logger.debug(f"[AgentCore heartbeat] failed (non-fatal): {e}")
            return False

    def wrap_agentcore_app(self, app: Any) -> Any:
        """Wrap a ``BedrockAgentCoreApp`` so each invocation is governed.

        The AgentCore SDK pattern is::

            from bedrock_agentcore.runtime import BedrockAgentCoreApp
            app = BedrockAgentCoreApp()

            @app.entrypoint
            async def handler(event, context):
                ...

        ``app.entrypoint`` registers ``handler`` as the function the
        runtime invokes. This wrap intercepts that registered function
        with the same pre/post_tool_call shape ``guarded_tool`` uses,
        plus a heartbeat every ``HEARTBEAT_EVERY_N_TOOLS`` invocations.

        Returns the same app so the ``govern()`` contract holds. If
        the app has no entrypoint registered (or no ``entrypoint``
        attribute at all), warn and return unchanged — same graceful-
        degradation contract as the EvoAgentX adapter.
        """
        # The entrypoint may live in different places depending on
        # AgentCore SDK version. Check the common attributes.
        ep = getattr(app, "_entrypoint", None) or getattr(app, "entrypoint_fn", None)
        if ep is None:
            # Some SDK versions store the entrypoint inside `app.handlers`
            # as a dict keyed by name.
            handlers = getattr(app, "handlers", None)
            if isinstance(handlers, dict) and handlers:
                first_name = next(iter(handlers))
                ep = handlers[first_name]

        if ep is None:
            logger.warning(
                "BedrockAgentCoreAdapter.wrap_agentcore_app: no entrypoint "
                "registered on app; skipping governance wrap"
            )
            return app

        if getattr(ep, "_acp_wrapped", False):
            logger.debug("[AgentCore] entrypoint already wrapped; skipping re-wrap")
            return app

        guard = self.guard
        adapter = self
        is_async = inspect.iscoroutinefunction(ep)
        ep_name = getattr(ep, "__name__", "agentcore_entrypoint")

        if is_async:

            @functools.wraps(ep)
            async def async_governed(*args: Any, **kwargs: Any) -> Any:
                tool_name = f"agentcore.{ep_name}"
                try:
                    guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
                except ACPViolation:
                    raise
                try:
                    result = await ep(*args, **kwargs)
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

            async_governed._acp_wrapped = True  # type: ignore[attr-defined]
            governed = async_governed
        else:

            @functools.wraps(ep)
            def sync_governed(*args: Any, **kwargs: Any) -> Any:
                tool_name = f"agentcore.{ep_name}"
                try:
                    guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
                except ACPViolation:
                    raise
                try:
                    result = ep(*args, **kwargs)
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

            sync_governed._acp_wrapped = True  # type: ignore[attr-defined]
            governed = sync_governed

        # Update wherever the SDK looks for the entrypoint. We touch
        # all the common storage locations defensively.
        try:
            if hasattr(app, "_entrypoint"):
                app._entrypoint = governed
            if hasattr(app, "entrypoint_fn"):
                app.entrypoint_fn = governed
            handlers = getattr(app, "handlers", None)
            if isinstance(handlers, dict):
                for k in list(handlers.keys()):
                    if handlers[k] is ep:
                        handlers[k] = governed
        except (AttributeError, TypeError) as e:
            logger.warning(f"[AgentCore] entrypoint swap partially failed: {e}")

        # Pin the live guard onto the app so callers (and the Scope D
        # verifier) can introspect post-govern state. Same convention
        # the openai_agents and mcp wrappers use.
        try:
            setattr(app, "_acp_guard", self.guard)
        except (AttributeError, TypeError):
            pass

        logger.info(
            "[ACP] BedrockAgentCoreApp wrapped — entrypoint %s now governed",
            ep_name,
            extra={"event": "auto_wrap", "acp_framework": "bedrock_agentcore",
                   "acp_wrapped_count": 1,
                   "acp_agent": getattr(self.guard.config, "agent_name", "")},
        )
        return app


# ── Helpers (module-private) ──────────────────────────────────────────


def _extract_tokens_cost(result: Any) -> tuple[int, float]:
    """Pull (tokens_used, cost_usd) out of an AgentCore invoke result.

    Three sources tried in priority order:
      1. ``result["_acp_tokens"]`` / ``result["_acp_cost"]`` — the
         convention the LangGraph + MSAF adapters use.
      2. ``result["usage"]["input_tokens"]`` etc. — Bedrock InvokeModel
         response shape (Claude / Anthropic models).
      3. Otherwise zero — caller is expected to set explicit values
         on the result dict if it wants Q11 to track.
    """
    if not isinstance(result, dict):
        return 0, 0.0
    tokens = int(result.pop("_acp_tokens", 0) or 0)
    cost = float(result.pop("_acp_cost", 0.0) or 0.0)
    if not tokens:
        usage = result.get("usage") or {}
        if isinstance(usage, dict):
            tokens = int(
                (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)
            )
    return tokens, cost
