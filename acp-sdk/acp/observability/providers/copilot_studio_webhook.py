"""Copilot Studio telemetry helper.

Copilot Studio is SaaS — no Python runtime to patch in the customer's
process. The integration path is a webhook: the customer configures an
HTTP action in Power Automate / Azure Logic Apps that POSTs every bot
turn event to the ACP dashboard.

This module provides:
  - `emit_copilot_event(event_dict, guard=None)` — translate a Copilot
    event into an ACP audit event / llm_call span and emit via the
    shared helpers. Use this from a local forwarder if you don't want
    to POST directly from Power Automate.
  - The Power Automate connector template (JSON) inline in the docstring
    below for customer reference.

Expected event shape (what Copilot Studio Application Insights emits,
simplified):
    {
      "conversation_id": "...",
      "activity_type": "message" | "event" | "invoke",
      "event_type": "bot_reply" | "user_input_requested" | "tool_invoked",
      "model": "gpt-4o" | "gpt-5" | ...,
      "input_tokens": 123,
      "output_tokens": 45,
      "latency_ms": 820,
      "tool_name": "lookupCustomer",      # if tool_invoked
      "tool_input": {...},
      "tool_output": "...",
      "success": true
    }

Power Automate connector config (paste into HTTP action):
    Method:  POST
    URI:     {{ACP_DASHBOARD_URL}}/api/copilot/telemetry
             (e.g. https://your-dashboard.example.com/api/copilot/telemetry)
    Headers: Content-Type: application/json
             X-API-Key: <your ACP_API_KEY>
    Body:    @{triggerBody()}   (raw Copilot Studio turn event)
"""
from __future__ import annotations

import logging
from typing import Any

from acp.observability._audit_emit import emit_tool_audit
from acp.observability._emitter import build_llm_span, emit_llm_span

logger = logging.getLogger("acp.copilot_studio_webhook")

_PROVIDER = "copilot_studio"


def _is_llm_event(evt: dict) -> bool:
    return bool(evt.get("model")) and (
        evt.get("event_type") in ("bot_reply", "llm_call", "message_created")
        or "input_tokens" in evt
        or "output_tokens" in evt
    )


def _is_hitl_pause(evt: dict) -> bool:
    t = str(evt.get("event_type", "")).lower()
    return t in ("user_input_requested", "adaptive_card_shown", "input_choice_requested")


def emit_copilot_event(event: dict, guard: Any | None = None) -> bool:
    """Translate a Copilot Studio turn event into the ACP audit/trace pipeline.

    Returns True if at least one span/audit row was emitted.
    """
    if not isinstance(event, dict):
        return False

    emitted = False

    if _is_llm_event(event):
        try:
            emit_llm_span(build_llm_span(
                model=str(event.get("model", "unknown")),
                provider=_PROVIDER,
                input_tokens=int(event.get("input_tokens", 0) or 0),
                output_tokens=int(event.get("output_tokens", 0) or 0),
                duration_ms=int(event.get("latency_ms", 0) or 0),
                prompt_preview=str(event.get("user_message", ""))[:1000],
                response_preview=str(event.get("bot_reply", ""))[:1000],
                token_source="copilot_telemetry",
                extra_metadata={"conversation_id": str(event.get("conversation_id", ""))[:200]},
            ))
            emitted = True
        except Exception as e:
            logger.debug(f"[copilot] llm span emit failed: {e}")

    if _is_hitl_pause(event):
        try:
            emit_tool_audit(
                guard,
                tool_name=f"copilot.user_input_requested",
                args={"adaptive_card": event.get("adaptive_card") or event.get("card")},
                result=None,
                success=True,
                span_type="hitl_pause",
                framework="copilot_studio",
                extra_metadata={
                    "conversation_id": str(event.get("conversation_id", ""))[:200],
                    "event_type": event.get("event_type", ""),
                },
            )
            emitted = True
        except Exception as e:
            logger.debug(f"[copilot] hitl_pause emit failed: {e}")

    tool_name = event.get("tool_name") or event.get("tool")
    if tool_name and event.get("event_type") in ("tool_invoked", "action_executed", "skill_invoked"):
        try:
            emit_tool_audit(
                guard,
                tool_name=f"copilot.{tool_name}",
                args=event.get("tool_input") or event.get("input"),
                result=event.get("tool_output") or event.get("output"),
                success=bool(event.get("success", True)),
                error=event.get("error"),
                duration_ms=int(event.get("latency_ms", 0) or 0),
                framework="copilot_studio",
                extra_metadata={"conversation_id": str(event.get("conversation_id", ""))[:200]},
            )
            emitted = True
        except Exception as e:
            logger.debug(f"[copilot] tool audit emit failed: {e}")

    return emitted
