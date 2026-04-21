"""Instrument A2A (Agent-to-Agent) inter-agent calls.

A2A is the open protocol for agents to hand off tasks to each other —
same JSON-RPC pattern as MCP but the `message` surface is different
(agent-to-agent messages, not client-to-server tool calls).

This patcher hooks the common A2A client methods:
  - `a2a.client.Client.send_message`
  - `a2a.client.Client.tasks_send` / `tasks_get`

Every inter-agent message becomes a `tool_call_end` audit row with
framework=a2a, so hand-offs between agents show up in the Audit Log
next to tool calls and LLM calls.
"""
from __future__ import annotations

import functools
import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit

logger = logging.getLogger("acp.a2a_wrapper")


def _preview(obj: Any) -> Any:
    try:
        if hasattr(obj, "model_dump"):
            d = obj.model_dump()
        elif hasattr(obj, "__dict__"):
            d = obj.__dict__
        else:
            d = obj
        if isinstance(d, dict):
            return {k: d[k] for k in list(d.keys())[:10]}
        return str(d)[:500]
    except Exception:
        return str(obj)[:500]


def _wrap_method(original, method_name: str):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        t0 = time.time()
        guard = getattr(self, "_acp_guard", None)
        target_agent = getattr(self, "agent_card_url", "") or getattr(self, "base_url", "")
        payload_preview = _preview(args[0] if args else kwargs)
        try:
            result = original(self, *args, **kwargs)
        except Exception as e:
            emit_tool_audit(
                guard,
                tool_name=f"a2a.{method_name}",
                args=payload_preview,
                result=None,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.time() - t0) * 1000),
                framework="a2a",
                extra_metadata={"target_agent": str(target_agent)[:200]},
            )
            raise
        try:
            emit_tool_audit(
                guard,
                tool_name=f"a2a.{method_name}",
                args=payload_preview,
                result=_preview(result),
                success=True,
                duration_ms=int((time.time() - t0) * 1000),
                framework="a2a",
                extra_metadata={"target_agent": str(target_agent)[:200]},
            )
        except Exception:
            logger.debug("[a2a_wrapper] emit failed", exc_info=True)
        return result
    return wrapper


def _wrap_method_async(original, method_name: str):
    @functools.wraps(original)
    async def wrapper(self, *args, **kwargs):
        t0 = time.time()
        guard = getattr(self, "_acp_guard", None)
        target_agent = getattr(self, "agent_card_url", "") or getattr(self, "base_url", "")
        payload_preview = _preview(args[0] if args else kwargs)
        try:
            result = await original(self, *args, **kwargs)
        except Exception as e:
            emit_tool_audit(
                guard,
                tool_name=f"a2a.{method_name}",
                args=payload_preview,
                result=None,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.time() - t0) * 1000),
                framework="a2a",
                extra_metadata={"target_agent": str(target_agent)[:200]},
            )
            raise
        try:
            emit_tool_audit(
                guard,
                tool_name=f"a2a.{method_name}",
                args=payload_preview,
                result=_preview(result),
                success=True,
                duration_ms=int((time.time() - t0) * 1000),
                framework="a2a",
                extra_metadata={"target_agent": str(target_agent)[:200]},
            )
        except Exception:
            logger.debug("[a2a_wrapper] emit failed", exc_info=True)
        return result
    return wrapper


_TARGET_METHODS = ("send_message", "tasks_send", "tasks_get", "message_send")


def patch() -> bool:
    """Patch a2a.client.Client (or a2a.Client). Tolerant across SDK versions."""
    import inspect

    client_cls = None
    for modname in ("a2a.client", "a2a"):
        try:
            mod = __import__(modname, fromlist=["Client"])
            client_cls = getattr(mod, "Client", None)
            if client_cls is not None:
                break
        except ImportError:
            continue
        except Exception:
            continue

    if client_cls is None:
        logger.debug("[a2a_wrapper] a2a SDK not installed; skipping")
        return False

    patched_any = False
    for method_name in _TARGET_METHODS:
        original = getattr(client_cls, method_name, None)
        if original is None or getattr(original, "_acp_patched", False):
            continue
        try:
            if inspect.iscoroutinefunction(original):
                setattr(client_cls, method_name, _wrap_method_async(original, method_name))
            else:
                setattr(client_cls, method_name, _wrap_method(original, method_name))
            getattr(client_cls, method_name)._acp_patched = True
            patched_any = True
        except Exception as e:
            logger.debug(f"[a2a_wrapper] method {method_name} patch failed: {e}")

    if patched_any:
        logger.info("[a2a_wrapper] a2a.Client patched for audit telemetry")
    return patched_any


def bind_guard(client: Any, guard: Any) -> None:
    try:
        setattr(client, "_acp_guard", guard)
    except Exception as e:
        logger.debug(f"[a2a_wrapper] bind_guard failed: {e}")
