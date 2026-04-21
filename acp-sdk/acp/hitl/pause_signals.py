"""Detect human-in-the-loop pause signals from every supported framework.

Most frameworks have a "pause for user input" mechanism that surfaces via
different channels — some as exceptions, some as return values with a
specific status. The ACP guard treats every exception in a tool call as a
failure by default; that's wrong when the "exception" is a normal pause.

This detector classifies a value (exception OR return payload) as either
a real failure or a HITL pause, so the guard can route it to the right
audit row (`allowed=True, span_type=hitl_pause`) instead of blowing up
the SLA error budget.

Supported frameworks:
  1. LangGraph     — NodeInterrupt / GraphInterrupt / Interrupt exceptions
  2. CrewAI        — human_input=True tool return (needs framework_hint)
  3. Bedrock Agents — ReturnControl in trace / returnControl event
  4. OpenAI Assistants / Azure AI Agents — run.status == "requires_action"
  5. MCP           — elicitation/create or sampling/createMessage request
  6. Copilot Studio — event_type == "user_input_requested" (webhook-side)

Usage:
    from acp.hitl import is_hitl_pause

    try:
        result = tool_func(args)
    except Exception as e:
        is_pause, reason = is_hitl_pause(e)
        if is_pause:
            # emit audit as allowed=True, span_type=hitl_pause, reason=...
        else:
            # existing failure path
        raise

    # Also check successful return values for frameworks that pause via
    # return payload rather than exception:
    is_pause, reason = is_hitl_pause(result, framework_hint="crewai")
"""
from __future__ import annotations

import enum
from typing import Any


class PauseKind(str, enum.Enum):
    NONE = "none"
    LANGGRAPH = "langgraph_interrupt"
    CREWAI = "crewai_human_input"
    BEDROCK_RETURN_CONTROL = "bedrock_return_control"
    OPENAI_ASSISTANT_REQUIRES_ACTION = "openai_assistant_requires_action"
    AZURE_AGENT_REQUIRES_ACTION = "azure_agent_requires_action"
    MCP_ELICITATION = "mcp_elicitation"
    MCP_SAMPLING = "mcp_sampling"
    COPILOT_INPUT_REQUESTED = "copilot_input_requested"


def _detect_langgraph(exc_or_result: Any) -> tuple[bool, str]:
    """LangGraph raises NodeInterrupt / GraphInterrupt / Interrupt."""
    if isinstance(exc_or_result, BaseException):
        cls = type(exc_or_result)
        # Primary: class name match
        cls_names = [c.__name__ for c in cls.__mro__]
        if any(n in ("Interrupt", "NodeInterrupt", "GraphInterrupt") for n in cls_names):
            # Pull a human label from exc.value if present
            label = ""
            try:
                val = getattr(exc_or_result, "value", None)
                if val is not None:
                    if isinstance(val, dict):
                        label = str(val.get("label") or val.get("progress", {}).get("label") or val.get("tool") or "")
                    else:
                        label = str(val)[:60]
            except Exception:
                pass
            suffix = f" ({label})" if label else ""
            return True, f"hitl_pause: langgraph_interrupt{suffix}"

        # Secondary: any class from a langgraph module with a name ending in "Interrupt"
        for c in cls.__mro__:
            mod = getattr(c, "__module__", "") or ""
            if mod.startswith("langgraph") and c.__name__.endswith("Interrupt"):
                return True, f"hitl_pause: langgraph_interrupt ({c.__name__})"
    return False, ""


def _detect_openai_assistants(exc_or_result: Any) -> tuple[bool, str]:
    """OpenAI Assistants / Azure AI Agents: Run object with status=requires_action."""
    # The Run object has a `status` attribute or is a dict with "status".
    status = None
    ra = None
    if isinstance(exc_or_result, dict):
        status = exc_or_result.get("status")
        ra = exc_or_result.get("required_action")
    else:
        status = getattr(exc_or_result, "status", None)
        ra = getattr(exc_or_result, "required_action", None)

    if str(status or "") == "requires_action":
        ra_type = ""
        if ra is not None:
            ra_type = str(getattr(ra, "type", None) or (ra.get("type") if isinstance(ra, dict) else "") or "")

        # Heuristic: Azure Agents objects usually live in azure.ai.agents.* modules.
        mod = (type(exc_or_result).__module__ or "").lower()
        if "azure" in mod or "azure" in str(exc_or_result)[:60].lower():
            return True, f"hitl_pause: azure_agent_requires_action ({ra_type})"
        return True, f"hitl_pause: openai_assistant_requires_action ({ra_type})"
    return False, ""


def _detect_bedrock_return_control(exc_or_result: Any) -> tuple[bool, str]:
    """Bedrock Agents: dict with `returnControl` key OR a trace-event with
    actionGroupInvocationInput.executionType == RETURN_CONTROL."""
    if not isinstance(exc_or_result, dict):
        return False, ""
    if "returnControl" in exc_or_result:
        return True, "hitl_pause: bedrock_return_control"
    # Drill into a trace event
    orch = exc_or_result.get("orchestrationTrace") or {}
    ag = ((orch.get("invocationInput") or {}).get("actionGroupInvocationInput") or {})
    if str(ag.get("executionType") or "") == "RETURN_CONTROL":
        return True, "hitl_pause: bedrock_return_control"
    return False, ""


def _detect_mcp(exc_or_result: Any) -> tuple[bool, str]:
    """MCP server → client elicitation / sampling requests."""
    method = None
    if isinstance(exc_or_result, dict):
        method = exc_or_result.get("method")
    else:
        method = getattr(exc_or_result, "method", None)

    if method == "elicitation/create":
        return True, "hitl_pause: mcp_elicitation"
    if method == "sampling/createMessage":
        return True, "hitl_pause: mcp_sampling"
    return False, ""


def _detect_crewai(exc_or_result: Any, framework_hint: str) -> tuple[bool, str]:
    """CrewAI pauses when human_input=True; the tool returns a string prompt.
    Only trust this path when framework_hint=="crewai" to avoid misclassifying
    ordinary string returns in other frameworks.
    """
    if framework_hint != "crewai":
        return False, ""
    if not isinstance(exc_or_result, str):
        return False, ""

    # Best-effort: only flag when the CrewAI contextvar says human_input is set.
    try:
        from acp.observability.providers.crewai_listener import get_current_crewai_context
        ctx = get_current_crewai_context()
        agent_role = ctx.get("agent_role", "") or ""
        # Read the agent's human_input flag via the ctx if the listener was
        # extended to carry it; otherwise rely on hint alone.
        human_input = ctx.get("human_input", False) or ctx.get("agent_human_input", False)
    except Exception:
        agent_role = ""
        human_input = False

    if human_input:
        suffix = f" ({agent_role})" if agent_role else ""
        return True, f"hitl_pause: crewai_human_input{suffix}"
    return False, ""


def _detect_copilot(exc_or_result: Any) -> tuple[bool, str]:
    """Copilot event (webhook path). Only detect if given a dict with event_type."""
    if not isinstance(exc_or_result, dict):
        return False, ""
    et = str(exc_or_result.get("event_type", "")).lower()
    if et in ("user_input_requested", "adaptive_card_shown", "input_choice_requested"):
        return True, f"hitl_pause: copilot_{et}"
    return False, ""


def is_hitl_pause(exc_or_result: Any, framework_hint: str = "") -> tuple[bool, str]:
    """Classify a value as HITL-pause or not.

    Args:
        exc_or_result: an exception instance, a Run/response object, or a dict.
        framework_hint: optional hint like 'crewai' or 'langgraph' — used to
            disambiguate cases where the raw value shape is ambiguous.

    Returns:
        (is_pause, reason_string). `reason_string` is empty if not a pause.
        Callers can prefix with the constants defined here if they want
        structured values instead of strings.
    """
    # Exception-path detectors first (cheapest check).
    if isinstance(exc_or_result, BaseException):
        for fn in (_detect_langgraph,):
            ok, reason = fn(exc_or_result)
            if ok:
                return True, reason

    # Dict / object detectors — any of these can fire for returns/responses.
    for fn in (
        _detect_openai_assistants,
        _detect_bedrock_return_control,
        _detect_mcp,
        _detect_copilot,
    ):
        ok, reason = fn(exc_or_result)
        if ok:
            return True, reason

    # Framework-hinted detectors last.
    ok, reason = _detect_crewai(exc_or_result, framework_hint)
    if ok:
        return True, reason

    return False, ""
