"""Instrument OpenAI Agents SDK (`openai-agents` package).

The Agents SDK's `Runner.run` / `Runner.run_sync` orchestrates tool calls
through Agent objects. Each Agent has `on_tool_start` / `on_tool_end`
lifecycle hooks. This module patches `Runner.run` to wrap tool execution
with audit emission, even for agents the user defines without hooks.

LLM calls inside the Runner are already captured by `openai_patcher.py`
(since Agents SDK uses `openai` client under the hood). This module
handles the tool-execution side only — Gap 2.
"""
from __future__ import annotations

import functools
import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit

logger = logging.getLogger("acp.openai_agents_wrapper")


def _wrap_async_run(original):
    @functools.wraps(original)
    async def wrapper(agent, *args, **kwargs):
        t0 = time.time()
        agent_name = getattr(agent, "name", "") or type(agent).__name__
        guard = getattr(agent, "_acp_guard", None)
        try:
            result = await original(agent, *args, **kwargs)
        except Exception as e:
            emit_tool_audit(
                guard,
                tool_name=f"openai_agents.run[{agent_name}]",
                args=None,
                result=None,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.time() - t0) * 1000),
                framework="openai_agents",
            )
            raise

        # The Runner result exposes `new_items` — each is a tool-call or
        # message item. Emit one audit row per tool-call item.
        rows = 0
        try:
            items = getattr(result, "new_items", None) or []
            for item in items:
                item_type = getattr(item, "type", "") or ""
                if "tool" in item_type.lower():
                    tool = getattr(item, "tool_name", "") or getattr(item, "name", "") or item_type
                    emit_tool_audit(
                        guard,
                        tool_name=f"openai_agents.tool.{tool}",
                        args=getattr(item, "input", None) or getattr(item, "arguments", None),
                        result=getattr(item, "output", None) or getattr(item, "result", None),
                        success=True,
                        framework="openai_agents",
                        extra_metadata={"agent_name": agent_name, "item_type": item_type},
                    )
                    rows += 1
        except Exception:
            logger.debug("[openai_agents_wrapper] result walk failed", exc_info=True)

        if rows == 0:
            # Fallback: emit a single summary row for the Runner call itself.
            emit_tool_audit(
                guard,
                tool_name=f"openai_agents.run[{agent_name}]",
                args=None,
                result=str(getattr(result, "final_output", ""))[:500],
                success=True,
                duration_ms=int((time.time() - t0) * 1000),
                framework="openai_agents",
            )
        return result
    return wrapper


def _wrap_sync_run(original):
    @functools.wraps(original)
    def wrapper(agent, *args, **kwargs):
        t0 = time.time()
        agent_name = getattr(agent, "name", "") or type(agent).__name__
        guard = getattr(agent, "_acp_guard", None)
        try:
            result = original(agent, *args, **kwargs)
        except Exception as e:
            emit_tool_audit(
                guard,
                tool_name=f"openai_agents.run_sync[{agent_name}]",
                args=None,
                result=None,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.time() - t0) * 1000),
                framework="openai_agents",
            )
            raise
        try:
            emit_tool_audit(
                guard,
                tool_name=f"openai_agents.run_sync[{agent_name}]",
                args=None,
                result=str(getattr(result, "final_output", ""))[:500],
                success=True,
                duration_ms=int((time.time() - t0) * 1000),
                framework="openai_agents",
            )
        except Exception:
            logger.debug("[openai_agents_wrapper] emit failed", exc_info=True)
        return result
    return wrapper


def patch() -> bool:
    try:
        from agents import Runner  # type: ignore
    except ImportError:
        logger.debug("[openai_agents_wrapper] openai-agents SDK not installed; skipping")
        return False

    patched = False
    if hasattr(Runner, "run") and not getattr(Runner.run, "_acp_patched", False):
        Runner.run = _wrap_async_run(Runner.run)
        Runner.run._acp_patched = True
        patched = True
    if hasattr(Runner, "run_sync") and not getattr(Runner.run_sync, "_acp_patched", False):
        Runner.run_sync = _wrap_sync_run(Runner.run_sync)
        Runner.run_sync._acp_patched = True
        patched = True
    if patched:
        logger.info("[openai_agents_wrapper] OpenAI Agents Runner patched for audit telemetry")
    return patched


def bind_guard(agent: Any, guard: Any) -> None:
    try:
        setattr(agent, "_acp_guard", guard)
    except Exception as e:
        logger.debug(f"[openai_agents_wrapper] bind_guard failed: {e}")
