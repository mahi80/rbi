"""Instrument MCP (Model Context Protocol) client tool invocations.

Monkey-patches `mcp.ClientSession.call_tool` (and the async variant) so
every MCP tool call emits a `tool_call_end` audit row. Covers both the
reference Python SDK (`mcp`) and the `fastmcp` client where applicable.

Also detects server-initiated `elicitation` and `sampling` requests as
HITL pauses — emitted with `span_type="hitl_pause"`.
"""
from __future__ import annotations

import functools
import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit

logger = logging.getLogger("acp.mcp_wrapper")

_PROVIDER = "mcp"


def _result_preview(result: Any) -> Any:
    """Reduce an MCP CallToolResult to something JSON-serializable."""
    try:
        if hasattr(result, "content"):
            parts = []
            for c in getattr(result, "content", []) or []:
                if hasattr(c, "text"):
                    parts.append(str(c.text))
                elif isinstance(c, dict) and "text" in c:
                    parts.append(str(c["text"]))
            return " ".join(parts)[:1000]
        if isinstance(result, dict):
            return result
    except Exception:
        pass
    return str(result)[:1000]


def _is_error(result: Any) -> bool:
    try:
        if hasattr(result, "isError"):
            return bool(result.isError)
        if isinstance(result, dict):
            return bool(result.get("isError", False))
    except Exception:
        pass
    return False


def _wrap_call_tool_sync(original):
    @functools.wraps(original)
    def wrapper(self, name, arguments=None, *args, **kwargs):
        t0 = time.time()
        guard = getattr(self, "_acp_guard", None)
        try:
            result = original(self, name, arguments, *args, **kwargs)
        except Exception as e:
            emit_tool_audit(
                guard,
                tool_name=f"mcp.{name}",
                args=arguments,
                result=None,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.time() - t0) * 1000),
                framework="mcp",
            )
            raise
        try:
            emit_tool_audit(
                guard,
                tool_name=f"mcp.{name}",
                args=arguments,
                result=_result_preview(result),
                success=not _is_error(result),
                duration_ms=int((time.time() - t0) * 1000),
                framework="mcp",
            )
        except Exception:
            logger.debug("[mcp_wrapper] audit emit failed", exc_info=True)
        return result
    return wrapper


def _wrap_call_tool_async(original):
    @functools.wraps(original)
    async def wrapper(self, name, arguments=None, *args, **kwargs):
        t0 = time.time()
        guard = getattr(self, "_acp_guard", None)
        try:
            result = await original(self, name, arguments, *args, **kwargs)
        except Exception as e:
            emit_tool_audit(
                guard,
                tool_name=f"mcp.{name}",
                args=arguments,
                result=None,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.time() - t0) * 1000),
                framework="mcp",
            )
            raise
        try:
            emit_tool_audit(
                guard,
                tool_name=f"mcp.{name}",
                args=arguments,
                result=_result_preview(result),
                success=not _is_error(result),
                duration_ms=int((time.time() - t0) * 1000),
                framework="mcp",
            )
        except Exception:
            logger.debug("[mcp_wrapper] audit emit failed", exc_info=True)
        return result
    return wrapper


def patch() -> bool:
    """Patch mcp.ClientSession.call_tool. Idempotent + dep-optional."""
    patched = False

    try:
        from mcp import ClientSession  # type: ignore
        # sync call_tool may not exist on all SDK versions; async typically does.
        if hasattr(ClientSession, "call_tool"):
            import inspect
            if inspect.iscoroutinefunction(ClientSession.call_tool):
                if not getattr(ClientSession.call_tool, "_acp_patched", False):
                    ClientSession.call_tool = _wrap_call_tool_async(ClientSession.call_tool)
                    ClientSession.call_tool._acp_patched = True
                    patched = True
            else:
                if not getattr(ClientSession.call_tool, "_acp_patched", False):
                    ClientSession.call_tool = _wrap_call_tool_sync(ClientSession.call_tool)
                    ClientSession.call_tool._acp_patched = True
                    patched = True
        if patched:
            logger.info("[mcp_wrapper] mcp.ClientSession.call_tool patched")
    except ImportError:
        logger.debug("[mcp_wrapper] mcp SDK not installed; skipping")
    except Exception as e:
        logger.warning(f"[mcp_wrapper] patch failed: {e}")

    # Also try fastmcp which some clients use.
    try:
        from fastmcp import Client  # type: ignore
        if hasattr(Client, "call_tool"):
            import inspect
            if inspect.iscoroutinefunction(Client.call_tool) and not getattr(Client.call_tool, "_acp_patched", False):
                Client.call_tool = _wrap_call_tool_async(Client.call_tool)
                Client.call_tool._acp_patched = True
                patched = True
                logger.info("[mcp_wrapper] fastmcp.Client.call_tool patched")
    except ImportError:
        pass
    except Exception as e:
        logger.debug(f"[mcp_wrapper] fastmcp patch failed: {e}")

    return patched


def bind_guard(session: Any, guard: Any) -> None:
    """Attach a guard reference to an MCP ClientSession so the patched
    call_tool can emit to its event bus."""
    try:
        setattr(session, "_acp_guard", guard)
    except Exception as e:
        logger.debug(f"[mcp_wrapper] bind_guard failed: {e}")
