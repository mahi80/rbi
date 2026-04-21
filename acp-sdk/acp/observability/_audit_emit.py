"""Shared audit-event emitter used by every framework adapter.

The SDK reporter already listens for `tool_call_start` / `tool_call_end`
events on the guard's event bus and flushes them to the dashboard's
`/api/audit/batch` endpoint. Every framework adapter just needs to push
one of those events into the bus per framework-native action.

This module centralizes that call so the payload shape is identical
across adapters — if the dashboard schema changes later, we edit one
place instead of nine.

Usage from an adapter:

    from acp.observability._audit_emit import emit_tool_audit

    emit_tool_audit(
        guard,
        tool_name="compliance_check",
        args={"application_id": "..."},
        result={"approved": True},
        success=True,
        duration_ms=842,
        framework="crewai",
        extra_metadata={"crew_agent": "senior_underwriter"},
    )

If `guard` is None (e.g., a dashboard-side webhook receiver emitting on
behalf of an external system), the helper falls back to a direct HTTP
POST to `/api/audit/batch` using env-driven identifiers.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

logger = logging.getLogger("acp.audit_emit")


def _build_event_data(
    *,
    tool_name: str,
    args: Any,
    result: Any,
    success: bool,
    duration_ms: int,
    cost_usd: float,
    tokens: int,
    span_type: str,
    framework: str,
    error: str | None,
    user_role: str,
    iteration: int,
    extra_metadata: dict | None,
) -> dict:
    """Shape the ACPEvent.data payload consumed by reporter._on_acp_event."""
    data: dict[str, Any] = {
        "tool": tool_name,
        "args": args if args is not None else {},
        "result": result if result is not None else "",
        "success": bool(success),
        "allowed": bool(success),
        "duration_ms": int(duration_ms or 0),
        "cost_usd": float(cost_usd or 0),
        "tokens": int(tokens or 0),
        "span_type": span_type or "tool_call",
        "framework": framework or "",
        "user_role": user_role or "default",
        "iteration": int(iteration or 0),
    }
    if error:
        data["error"] = str(error)[:500]
    if extra_metadata:
        data["metadata"] = extra_metadata
    return data


def emit_tool_audit(
    guard: Any | None,
    tool_name: str,
    *,
    args: Any = None,
    result: Any = None,
    success: bool = True,
    duration_ms: int = 0,
    cost_usd: float = 0.0,
    tokens: int = 0,
    span_type: str = "tool_call",
    framework: str = "",
    error: str | None = None,
    user_role: str = "default",
    iteration: int = 0,
    extra_metadata: dict | None = None,
) -> bool:
    """Emit a tool_call_end audit event. Returns True if delivered to the bus
    (in-process) or POSTed (HTTP fallback), False on error."""
    data = _build_event_data(
        tool_name=tool_name,
        args=args,
        result=result,
        success=success,
        duration_ms=duration_ms,
        cost_usd=cost_usd,
        tokens=tokens,
        span_type=span_type,
        framework=framework,
        error=error,
        user_role=user_role,
        iteration=iteration,
        extra_metadata=extra_metadata,
    )

    # Preferred path: emit through the guard's event bus so the reporter
    # batches and flushes it along with everything else.
    if guard is not None:
        try:
            from acp.guard import ACPEvent  # type: ignore
            event = ACPEvent(
                event_type="tool_call_end",
                agent_name=getattr(getattr(guard, "config", None), "agent_name", "") or "",
                business_unit=getattr(getattr(getattr(guard, "config", None), "tenant", None), "business_unit", "") or "",
                data=data,
            )
            guard._emit(event)
            return True
        except Exception as e:
            logger.debug(f"[audit_emit] guard emit failed, falling through to HTTP: {e}")

    # Fallback: direct HTTP POST to /api/audit/batch. Used when the caller
    # doesn't have a guard handle (e.g., dashboard-side webhook forwarding
    # external framework events).
    return _http_post_audit(tool_name, data)


def _http_post_audit(tool_name: str, data: dict) -> bool:
    dashboard_url = (os.environ.get("ACP_DASHBOARD_URL", "") or "").rstrip("/")
    api_key = os.environ.get("ACP_API_KEY", "") or ""
    agent_code = os.environ.get("ACP_AGENT_CODE", "") or ""
    agent_bu = os.environ.get("ACP_BU", "") or ""
    if not dashboard_url:
        return False

    entry = {
        "agent_id": agent_code,
        "tool_name": tool_name,
        "bu": agent_bu,
        "user_role": data.get("user_role", "default"),
        "allowed": data.get("allowed", True),
        "reason": data.get("error", "") or f"span_type={data.get('span_type', 'tool_call')}",
        "args": data.get("args", {}),
        "result_summary": str(data.get("result", ""))[:500],
        "cost_usd": data.get("cost_usd", 0),
        "tokens": data.get("tokens", 0),
        "duration_ms": data.get("duration_ms", 0),
        "span_type": data.get("span_type", "tool_call"),
        "framework": data.get("framework", ""),
        "timestamp": time.time(),
    }

    try:
        import httpx
        with httpx.Client(timeout=3, headers={"X-API-Key": api_key}) as client:
            client.post(f"{dashboard_url}/api/audit/batch", json=[entry])
        return True
    except Exception as e:
        logger.debug(f"[audit_emit] HTTP POST failed: {e}")
        return False
