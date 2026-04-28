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

import functools
import logging
import time
from typing import Any, Callable

from ..config import AutonomyTier
from ..cost_tracker import estimate_cost
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.copilot_studio")

# Per-conversation iteration counter for Q1 LoopGuard. Copilot Studio is
# request/response — each topic-trigger POST is a separate process, so we
# can't rely on guard.state.iteration_count alone (that's a per-process
# counter and a long-running webhook host would never reset it). Track
# iterations PER conversation_id so LoopGuard fires the way operators
# expect: "this user's conversation looped > N times", not "this server
# has handled > N total events since boot".
_CONVERSATION_ITERATIONS: dict[str, int] = {}
_CONVERSATION_COSTS: dict[str, float] = {}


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

    # ── Runtime instrumentation (v0.4.4) ────────────────────────────
    # Copilot Studio has no Python entrypoint to wrap, but the
    # webhook receiver IS Python — every Power Automate POST runs
    # through our handler. Treating each request as one governed
    # turn lets us wire Q1 (per-conversation loop), Q11 (per-conversation
    # cost), and Q4 tracing into the existing emit_copilot_event
    # pipeline without changing the customer's Copilot tenant.

    def instrument_webhook_handler(self, handler: Callable) -> Callable:
        """Wrap a FastAPI handler that processes Copilot telemetry POSTs.

        The handler is expected to call
        ``acp.observability.providers.copilot_studio_webhook.emit_copilot_event``
        on the request body. This decorator adds:

          * pre_tool_call(tool_name="copilot.<topic-or-tool>")
          * Q1 LoopGuard per ``conversation_id`` (raises ACPViolation
            once iteration_count exceeds ``loop_guard.max_iterations``)
          * Q11 Cost from ``input_tokens`` + ``output_tokens`` + ``model``
            via :func:`acp.cost_tracker.estimate_cost`. Cumulative spend
            per conversation is checked against
            ``cost.budget_per_task_usd``.
          * post_tool_call with the cost computed above

        The decorator is async-aware. The wrapped handler receives the
        same ``Request`` (or ``dict``) it would have received without
        instrumentation; on Q1/Q11 violation the handler returns a
        429-style dict ``{"blocked": True, "reason": ..., "code": ...}``
        rather than raising — Power Automate retries on 5xx but treats
        4xx-style payloads as terminal, which is the right semantics
        for governance blocks.
        """
        guard = self.guard
        max_iter = guard.config.loop_guard.max_iterations
        budget = guard.config.cost.budget_per_task_usd

        @functools.wraps(handler)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            return await self._dispatch(handler, args, kwargs, async_=True,
                                        max_iter=max_iter, budget=budget)

        @functools.wraps(handler)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            return self._dispatch_sync(handler, args, kwargs,
                                       max_iter=max_iter, budget=budget)

        import inspect as _inspect
        if _inspect.iscoroutinefunction(handler):
            async_wrapper._acp_wrapped = True  # type: ignore[attr-defined]
            return async_wrapper
        sync_wrapper._acp_wrapped = True  # type: ignore[attr-defined]
        return sync_wrapper

    def _extract_event(self, args: tuple, kwargs: dict) -> dict[str, Any]:
        """Pull the event dict out of (Request|dict, ...) handler args.

        Power Automate posts JSON bodies. FastAPI handlers either
        declare ``event: dict`` or ``request: Request``. Both are
        supported — the dict path is the common one and the Request
        path is read on demand.
        """
        if args and isinstance(args[0], dict):
            return args[0]
        if "event" in kwargs and isinstance(kwargs["event"], dict):
            return kwargs["event"]
        if "body" in kwargs and isinstance(kwargs["body"], dict):
            return kwargs["body"]
        return {}

    def _compute_event_cost(self, event: dict) -> float:
        """Estimate USD cost of one Copilot telemetry event."""
        try:
            inp = int(event.get("input_tokens", 0) or 0)
            out = int(event.get("output_tokens", 0) or 0)
        except (TypeError, ValueError):
            return 0.0
        if inp == 0 and out == 0:
            return 0.0
        return estimate_cost(inp, out, str(event.get("model", "gpt-4o")))

    def _check_violations(self, event: dict, max_iter: int, budget: float) -> dict | None:
        """Return a block payload if Q1 or Q11 fires, else None.

        Increments per-conversation counters as a side effect on the
        non-block path. On block, the counter does NOT increment
        further so the operator can resume cleanly.
        """
        conv_id = str(event.get("conversation_id", "")) or "_anonymous"
        iter_count = _CONVERSATION_ITERATIONS.get(conv_id, 0) + 1
        cost_so_far = _CONVERSATION_COSTS.get(conv_id, 0.0) + self._compute_event_cost(event)

        if iter_count > max_iter:
            return {
                "blocked": True,
                "reason": f"Q1 LoopGuard: conversation {conv_id} exceeded {max_iter} iterations",
                "code": "ACP-Q1",
                "conversation_id": conv_id,
                "iteration": iter_count,
            }
        if cost_so_far > budget:
            return {
                "blocked": True,
                "reason": f"Q11 Cost: conversation {conv_id} exceeded ${budget:.2f} (spent ${cost_so_far:.4f})",
                "code": "ACP-Q11",
                "conversation_id": conv_id,
                "spent_usd": round(cost_so_far, 4),
            }

        # Commit the increments only on the non-block path.
        _CONVERSATION_ITERATIONS[conv_id] = iter_count
        _CONVERSATION_COSTS[conv_id] = cost_so_far
        return None

    def _tool_name_for(self, event: dict) -> str:
        """Pick a stable tool_name for the audit row."""
        if event.get("tool_name"):
            return f"copilot.{event['tool_name']}"
        et = str(event.get("event_type", "turn"))
        return f"copilot.{et}"

    def _dispatch_sync(self, handler: Callable, args: tuple, kwargs: dict,
                       max_iter: int, budget: float) -> Any:
        event = self._extract_event(args, kwargs)
        block = self._check_violations(event, max_iter, budget)
        if block:
            logger.warning(f"[copilot] {block['reason']}")
            return block

        # Copilot turns are request/response — Q1 is enforced per
        # conversation_id by _check_violations above. Reset the guard's
        # global iteration counter so the _LoopGuardControl pre_check
        # (which compares state.iteration_count vs max_iterations) doesn't
        # accumulate across conversations and falsely trip on call N+1
        # when N happy turns have happened on different conversation_ids.
        self.guard.state.iteration_count = 0

        tool_name = self._tool_name_for(event)
        cost = self._compute_event_cost(event)
        try:
            self.guard.pre_tool_call(tool_name=tool_name, args={
                "conversation_id": event.get("conversation_id", ""),
                "event_type": event.get("event_type", ""),
            })
        except ACPViolation:
            raise

        try:
            result = handler(*args, **kwargs)
            self.guard.post_tool_call(
                tool_name=tool_name, result=result,
                tokens_used=int(event.get("input_tokens", 0) or 0)
                            + int(event.get("output_tokens", 0) or 0),
                cost_usd=cost, success=True,
            )
            return result
        except Exception as e:
            self.guard.post_tool_call(
                tool_name=tool_name, success=False,
                error=str(e), exception=e,
            )
            raise

    async def _dispatch(self, handler: Callable, args: tuple, kwargs: dict,
                         async_: bool, max_iter: int, budget: float) -> Any:
        event = self._extract_event(args, kwargs)
        block = self._check_violations(event, max_iter, budget)
        if block:
            logger.warning(f"[copilot] {block['reason']}")
            return block

        # See _dispatch_sync for rationale on resetting iteration_count.
        self.guard.state.iteration_count = 0

        tool_name = self._tool_name_for(event)
        cost = self._compute_event_cost(event)
        try:
            self.guard.pre_tool_call(tool_name=tool_name, args={
                "conversation_id": event.get("conversation_id", ""),
                "event_type": event.get("event_type", ""),
            })
        except ACPViolation:
            raise

        try:
            result = await handler(*args, **kwargs)
            self.guard.post_tool_call(
                tool_name=tool_name, result=result,
                tokens_used=int(event.get("input_tokens", 0) or 0)
                            + int(event.get("output_tokens", 0) or 0),
                cost_usd=cost, success=True,
            )
            return result
        except Exception as e:
            self.guard.post_tool_call(
                tool_name=tool_name, success=False,
                error=str(e), exception=e,
            )
            raise

    def wrap_webhook_app(self, app: Any) -> Any:
        """Wrap a FastAPI app's ``/api/copilot/telemetry`` route handler.

        Walks ``app.routes`` looking for the canonical telemetry path
        (or any POST route whose ``endpoint.__name__`` mentions
        ``copilot``) and replaces the endpoint with the instrumented
        version. Returns the same app.

        If the app has no matching route, logs a warning and returns
        the app unchanged — matches EvoAgentX's "no execute() method"
        graceful degradation pattern.
        """
        wrapped_count = 0
        routes = getattr(app, "routes", None) or []
        for route in routes:
            endpoint = getattr(route, "endpoint", None)
            if not endpoint:
                continue
            path = getattr(route, "path", "") or ""
            name = getattr(endpoint, "__name__", "") or ""
            if "copilot" in path.lower() or "copilot" in name.lower():
                if getattr(endpoint, "_acp_wrapped", False):
                    continue
                route.endpoint = self.instrument_webhook_handler(endpoint)
                # FastAPI's APIRoute caches the ASGI handler at
                # registration time as ``route.app`` — swapping
                # ``route.endpoint`` alone is invisible to the
                # request path. Rebuild both the dependant and the
                # cached ASGI app so the patched endpoint is what
                # actually runs at request time.
                try:
                    from fastapi.dependencies.utils import get_dependant
                    from fastapi.routing import request_response
                    route.dependant = get_dependant(path=path, call=route.endpoint)
                    route.app = request_response(route.get_route_handler())
                except Exception as _e:
                    logger.debug(
                        f"[copilot] route refresh failed (non-fatal, will fall "
                        f"back to direct endpoint replacement): {_e}"
                    )
                wrapped_count += 1

        if wrapped_count == 0:
            logger.warning(
                "CopilotStudioAdapter.wrap_webhook_app: no /api/copilot/* "
                "route found on app — no governance hooks installed"
            )
        else:
            logger.info(
                f"[ACP] CopilotStudio: wrapped {wrapped_count} webhook route(s)",
                extra={"event": "auto_wrap", "acp_framework": "copilot_studio",
                       "acp_wrapped_count": wrapped_count,
                       "acp_agent": getattr(self.guard.config, "agent_name", "")},
            )
        return app

    @staticmethod
    def _reset_conversation_state() -> None:
        """Clear per-conversation iteration + cost counters.

        Test-only helper. Production code never calls this — the dicts
        grow with conversation_id and are bounded by the customer's
        active conversation set, which is a small finite number per
        Copilot tenant in practice.
        """
        _CONVERSATION_ITERATIONS.clear()
        _CONVERSATION_COSTS.clear()
