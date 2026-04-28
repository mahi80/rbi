"""Microsoft Agent Framework Adapter — wraps MSAF agents with ACP governance.

MSAF (https://github.com/microsoft/agent-framework, package
``agent-framework`` on PyPI) ships first-class middleware classes
(``AgentMiddleware``, ``FunctionMiddleware``) that intercept agent
runs and tool invocations respectively. This adapter wires the ACP
guard into both layers:

  Q1  → AgentMiddleware increments iteration_count per ``agent.run``
  Q6  → AutonomyGate via the per-tool FunctionMiddleware (pre_tool_call)
  Q11 → cost meter populated from FunctionInvocationContext.result
  Q4  → Tracing metadata injected via context.metadata

Middleware is the canonical MSAF integration point — it's what
Microsoft's own samples use for caching, retries, validation, and
logging. Wrapping there means we don't fight MSAF's internal pipeline
or have to monkey-patch private attributes.

Usage::

    from acp import ACPGuard, ACPConfig
    from acp.adapters.microsoft_agent_framework import MicrosoftAgentFrameworkAdapter
    from agent_framework import Agent

    guard = ACPGuard(ACPConfig(agent_name="msaf-demo"))
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    agent = Agent(client=my_client, name="demo", tools=[...])
    agent = adapter.wrap_agent(agent)
    response = await agent.run("hello")  # governed end-to-end

The 1-line equivalent is ``govern(agent, "demo", bu="...", budget=...)``
which auto-detects the MSAF framework via the ``agent_framework``
module path on the agent's class and routes through this adapter.
"""

from __future__ import annotations

import functools
import inspect
import logging
import time
from typing import Any, Callable, TypeVar

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.microsoft_agent_framework")
F = TypeVar("F", bound=Callable[..., Any])


class MicrosoftAgentFrameworkAdapter:
    """Adapts ACP controls to Microsoft Agent Framework's middleware pipeline.

    Public surface:

      * :meth:`get_workflow_config` — Q1/Q11/Q6 settings the
        dashboard preset emits and the customer's MSAF Workflow
        respects.
      * :meth:`guarded_tool` — decorator for users who want per-tool
        governance without registering middleware (mirrors
        ``LangGraphAdapter.guarded_tool``). Sync + async aware.
      * :meth:`acp_function_middleware` — returns an MSAF-shaped
        ``@function_middleware`` async callable. Append to
        ``agent.middleware`` to govern every tool invocation.
      * :meth:`acp_agent_middleware` — returns an MSAF-shaped
        ``@agent_middleware`` async callable. Append to
        ``agent.middleware`` to govern every agent.run() invocation
        (Q1 counter + heartbeat anchor).
      * :meth:`wrap_agent` — main entrypoint for ``govern()``.
        Appends both middlewares to ``agent.middleware`` (creating
        the list if absent), idempotent.
      * :meth:`should_continue_predicate` — Q1/Q6 flow control hook
        callers can use inside Workflow executor edges.
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    # ── 1. Config exposure (mirrors EvoAgentXAdapter.get_workflow_config) ──

    def get_workflow_config(self) -> dict[str, Any]:
        """Surface Q1/Q11/Q6 settings to MSAF Workflow callers.

        Returns the same shape EvoAgentX uses so the dashboard preset
        importer doesn't need framework-specific code paths. ``tier``
        is the canonical string form (``TIER_1`` etc.) — never the
        enum object — so JSON serialisation works without special
        casing.
        """
        cfg = self.guard.config
        tier = cfg.autonomy.default_tier
        return {
            "max_iterations": cfg.loop_guard.max_iterations,
            "budget_usd": cfg.cost.budget_per_task_usd,
            "tier": tier.value if hasattr(tier, "value") else str(tier),
            "timeout_seconds": cfg.loop_guard.timeout_per_node_sec,
        }

    # ── 2. Per-tool decorator (LangGraph-style) ───────────────────────

    def guarded_tool(self, func: F) -> F:
        """Wrap an MSAF tool function with ACP governance.

        MSAF tools are plain Python callables (decorated with
        ``@tool`` from ``agent_framework`` or passed bare). This
        decorator handles both sync and async — picks the right
        wrapper via :func:`inspect.iscoroutinefunction`. Use this
        when you'd rather decorate tools individually than register
        the FunctionMiddleware.
        """
        guard = self.guard
        tool_name = getattr(func, "name", None) or getattr(func, "__name__", "msaf_tool")

        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                start = time.time()
                try:
                    guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
                except ACPViolation:
                    raise
                try:
                    result = await func(*args, **kwargs)
                    tokens, cost = _extract_tokens_cost(result, kwargs)
                    guard.post_tool_call(
                        tool_name=tool_name, result=result,
                        tokens_used=tokens, cost_usd=cost, success=True,
                    )
                    return result
                except Exception as e:
                    guard.post_tool_call(
                        tool_name=tool_name, success=False,
                        error=str(e), exception=e,
                    )
                    raise

            async_wrapper._acp_wrapped = True  # type: ignore[attr-defined]
            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.time()
            try:
                guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
            except ACPViolation:
                raise
            try:
                result = func(*args, **kwargs)
                tokens, cost = _extract_tokens_cost(result, kwargs)
                guard.post_tool_call(
                    tool_name=tool_name, result=result,
                    tokens_used=tokens, cost_usd=cost, success=True,
                )
                return result
            except Exception as e:
                guard.post_tool_call(
                    tool_name=tool_name, success=False,
                    error=str(e), exception=e,
                )
                raise

        sync_wrapper._acp_wrapped = True  # type: ignore[attr-defined]
        return sync_wrapper  # type: ignore[return-value]

    # ── 3. MSAF-shaped middleware factories ───────────────────────────

    def acp_function_middleware(self) -> Callable:
        """Return a ``@function_middleware``-decorated async callable.

        MSAF's pipeline calls ``await mw(context, call_next)`` for
        each tool invocation. We translate that into ACP's
        pre_tool_call → tool runs → post_tool_call audit shape.
        """
        guard = self.guard

        async def acp_function_mw(context: Any, call_next: Callable[[], Any]) -> None:
            tool_name = _get_function_name(context)
            args = _get_arguments(context)
            try:
                guard.pre_tool_call(tool_name=tool_name, args=args or {})
            except ACPViolation:
                raise
            try:
                await call_next()
                # ``context.result`` is set by the executor downstream.
                result = getattr(context, "result", None)
                tokens, cost = _extract_tokens_cost(result, args)
                guard.post_tool_call(
                    tool_name=tool_name, result=result,
                    tokens_used=tokens, cost_usd=cost, success=True,
                )
            except Exception as e:
                guard.post_tool_call(
                    tool_name=tool_name, success=False,
                    error=str(e), exception=e,
                )
                raise

        # Attach the marker MSAF uses to skip the autodetect-by-typehints
        # path. Falls back gracefully if the attribute set fails.
        try:
            from agent_framework._middleware import MiddlewareType  # type: ignore
            acp_function_mw._middleware_type = MiddlewareType.FUNCTION  # type: ignore[attr-defined]
        except Exception:
            pass  # MSAF will autodetect via the FunctionInvocationContext type hint
        acp_function_mw._acp_wrapped = True  # type: ignore[attr-defined]
        return acp_function_mw

    def acp_agent_middleware(self) -> Callable:
        """Return an ``@agent_middleware``-decorated async callable.

        Fires once per ``agent.run()`` call. Used here as the
        Q1 LoopGuard increment + heartbeat anchor — a single tool
        invocation already increments via FunctionMiddleware, but the
        AGENT-level metric (one counter per run) is what the dashboard
        graphs as "active runs". Without this, a customer who only
        registers FunctionMiddleware would see tool counts but no
        run-level activity in the monitor.
        """
        guard = self.guard
        adapter = self

        async def acp_agent_mw(context: Any, call_next: Callable[[], Any]) -> None:
            agent_name = _get_agent_name(context, fallback=guard.config.agent_name)
            start = time.time()
            try:
                # Use a synthetic tool_name so the audit row is
                # distinguishable from individual tool calls.
                guard.pre_tool_call(
                    tool_name=f"msaf.run.{agent_name}",
                    args={"streaming": bool(getattr(context, "stream", False))},
                )
            except ACPViolation:
                raise
            try:
                await call_next()
                result = getattr(context, "result", None)
                duration_ms = int((time.time() - start) * 1000)
                guard.post_tool_call(
                    tool_name=f"msaf.run.{agent_name}",
                    result=adapter._summarize_result(result),
                    tokens_used=0,  # Per-tool middleware accumulates tokens already
                    cost_usd=0.0,   # Per-tool middleware accumulates cost already
                    success=True,
                )
                logger.debug(
                    f"[ACP MSAF] {agent_name}.run completed in {duration_ms}ms",
                    extra={"event": "msaf_run_complete", "acp_agent": agent_name},
                )
            except Exception as e:
                guard.post_tool_call(
                    tool_name=f"msaf.run.{agent_name}",
                    success=False, error=str(e), exception=e,
                )
                raise

        try:
            from agent_framework._middleware import MiddlewareType  # type: ignore
            acp_agent_mw._middleware_type = MiddlewareType.AGENT  # type: ignore[attr-defined]
        except Exception:
            pass
        acp_agent_mw._acp_wrapped = True  # type: ignore[attr-defined]
        return acp_agent_mw

    @staticmethod
    def _summarize_result(result: Any) -> str:
        """Short string preview of an AgentResponse for the audit row."""
        if result is None:
            return ""
        text = getattr(result, "text", None)
        if isinstance(text, str):
            return text[:500]
        return str(result)[:500]

    # ── 4. Main entrypoint for govern() ───────────────────────────────

    def wrap_agent(self, agent: Any) -> Any:
        """Append ACP governance middlewares to an MSAF Agent.

        Idempotent — checks for ``_acp_wrapped`` markers on existing
        middleware before adding. Returns the same agent so the
        govern() contract holds.

        Defensive paths:

          * If ``agent.middleware`` is missing (older MSAF? a
            non-Agent object?), warn and return unchanged. Mirrors
            EvoAgentX's "no execute() method" contract.
        """
        existing = getattr(agent, "middleware", None)
        if existing is None and not hasattr(agent, "agent_middleware"):
            logger.warning(
                "MSAF wrap_agent: object %r has no .middleware attribute — "
                "skipping governance wrap", type(agent).__name__,
            )
            return agent

        # Build new middlewares (idempotent — only add if not already there)
        if existing is None:
            existing = []
        if any(getattr(mw, "_acp_wrapped", False) for mw in existing):
            logger.debug("[ACP MSAF] middleware already present; skipping re-wrap")
            return agent

        new_middlewares = list(existing) + [
            self.acp_function_middleware(),
            self.acp_agent_middleware(),
        ]
        try:
            agent.middleware = new_middlewares
        except (AttributeError, TypeError):
            # Pydantic-frozen attrs: fall back to object.__setattr__
            try:
                object.__setattr__(agent, "middleware", new_middlewares)
            except Exception as e:
                logger.warning(f"[ACP MSAF] could not set agent.middleware: {e}")
                return agent

        # If MSAF caches a pre-built pipeline, force rebuild on next run.
        if hasattr(agent, "_cached_agent_middleware_pipeline"):
            try:
                object.__setattr__(agent, "_cached_agent_middleware_pipeline", None)
            except Exception:
                pass
        if hasattr(agent, "_cached_function_middleware_pipeline"):
            try:
                object.__setattr__(agent, "_cached_function_middleware_pipeline", None)
            except Exception:
                pass

        logger.info(
            "[ACP] MSAF agent wrapped with %d ACP middlewares (function + agent)",
            2,
            extra={"event": "auto_wrap", "acp_framework": "microsoft_agent_framework",
                   "acp_wrapped_count": 2,
                   "acp_agent": getattr(self.guard.config, "agent_name", "")},
        )
        return agent

    # ── 5. Workflow flow-control predicate (Q1/Q6) ────────────────────

    def should_continue_predicate(self, _state: Any = None) -> str:
        """Return ``continue`` | ``end`` | ``escalate`` for Workflow edges.

        Mirrors the LangGraph adapter's ``should_continue_edge``. Used
        by callers building MSAF Workflow conditional edges who want
        ACP to drive the routing decision instead of (or alongside)
        the LLM.
        """
        try:
            if not self.guard.should_continue():
                status = getattr(self.guard.state, "status", "")
                if status == "escalated":
                    return "escalate"
                return "end"
        except Exception:
            pass
        return "continue"


# ── Helpers (module-private) ──────────────────────────────────────────


def _get_function_name(context: Any) -> str:
    """Pull a stable tool-name out of a FunctionInvocationContext."""
    fn = getattr(context, "function", None)
    if fn is None:
        return "msaf_function"
    return (
        getattr(fn, "name", None)
        or getattr(fn, "__name__", None)
        or "msaf_function"
    )


def _get_arguments(context: Any) -> dict[str, Any]:
    """Pull validated arguments out of a FunctionInvocationContext.

    MSAF normalises arguments into a dict (the Pydantic-validated
    form). Defensive: if it's a string or unknown shape, wrap in a
    single-key dict so downstream pre_tool_call doesn't blow up on
    serialisation.
    """
    args = getattr(context, "arguments", None)
    if args is None:
        return {}
    if isinstance(args, dict):
        return args
    return {"_raw": str(args)[:1000]}


def _get_agent_name(context: Any, *, fallback: str = "") -> str:
    """Pull agent name out of an AgentContext."""
    agent = getattr(context, "agent", None)
    if agent is None:
        return fallback or "msaf_agent"
    return (
        getattr(agent, "name", None)
        or getattr(agent, "id", None)
        or fallback
        or "msaf_agent"
    )


def _extract_tokens_cost(result: Any, kwargs: dict[str, Any]) -> tuple[int, float]:
    """Pull (tokens_used, cost_usd) out of a tool result.

    Three sources tried in priority order:
      1. ``result["_acp_tokens"]`` / ``result["_acp_cost"]`` — the
         convention LangGraph-style adapters use.
      2. ``kwargs["_tokens_used"]`` / ``kwargs["_cost_usd"]`` —
         EvoAgentX-style explicit kwargs.
      3. ``result.usage.total_tokens`` — MSAF/OpenAI-style usage block.
    """
    tokens, cost = 0, 0.0
    if isinstance(result, dict):
        tokens = int(result.pop("_acp_tokens", 0) or 0)
        cost = float(result.pop("_acp_cost", 0.0) or 0.0)
    if not tokens and not cost and isinstance(kwargs, dict):
        tokens = int(kwargs.get("_tokens_used", 0) or 0)
        cost = float(kwargs.get("_cost_usd", 0.0) or 0.0)
    if not tokens:
        usage = getattr(result, "usage", None)
        if usage is not None:
            tokens = int(getattr(usage, "total_tokens", 0) or 0)
    return tokens, cost
