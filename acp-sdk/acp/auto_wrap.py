"""ACP Auto-Wrap — Protect any agent with 1 line of code.

Automatically discovers and wraps all tool calls with ACP governance.
Supports: LangGraph, CrewAI, OpenAI Agents SDK, and generic Python agents.

Usage:
    from acp import ACPConfig, ACPGuard, acp_protect

    guard = ACPGuard(ACPConfig(agent_name="my-agent", ...))
    agent = acp_protect(my_agent, guard)  # Done. All tools governed.

Integration Levels:
    Level 1: Gateway-only (zero code) — route calls through ACP Gateway proxy
    Level 2: acp_protect() (this module) — 1 line, auto-instruments all tools
    Level 3: @adapter.guarded_tool — explicit per-tool decorators for full control
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable

logger = logging.getLogger("acp.auto_wrap")


def acp_protect(agent: Any, guard: Any, framework: str | None = None) -> Any:
    """Protect an agent with ACP governance in 1 line.

    Auto-detects the framework, discovers all tools, and wraps them
    with guard.pre_tool_call() / guard.post_tool_call().

    Args:
        agent: The agent object (LangGraph graph, CrewAI agent, or any object with tools)
        guard: ACPGuard instance with your governance config
        framework: Optional framework hint ("langgraph", "crewai", "openai", "generic")

    Returns:
        The same agent, now governed by ACP.

    Example:
        guard = ACPGuard(ACPConfig(agent_name="procurement"))
        agent = acp_protect(my_langgraph_agent, guard)
    """
    fw = framework or _detect_framework(agent)
    logger.info(
        f"[ACP] Auto-protecting agent (framework: {fw})",
        extra={"event": "auto_wrap", "acp_framework": fw,
               "acp_agent": getattr(guard.config, "agent_name", "")},
    )

    if fw == "langgraph":
        return _wrap_langgraph(agent, guard)
    elif fw == "crewai":
        return _wrap_crewai(agent, guard)
    elif fw == "openai":
        return _wrap_openai_agents(agent, guard)
    elif fw == "mcp":
        from .adapters.mcp import MCPAdapter
        adapter = MCPAdapter(guard)
        return adapter.wrap_client(agent)
    elif fw == "a2a":
        from .adapters.a2a import A2AAdapter
        adapter = A2AAdapter(guard)
        return adapter.wrap_client(agent)
    elif fw == "evoagentx":
        from .adapters.evoagentx import EvoAgentXAdapter
        adapter = EvoAgentXAdapter(guard)
        return adapter.wrap_workflow(agent)
    elif fw == "microsoft_agent_framework":
        from .adapters.microsoft_agent_framework import MicrosoftAgentFrameworkAdapter
        adapter = MicrosoftAgentFrameworkAdapter(guard)
        wrapped = adapter.wrap_agent(agent)
        _auto_start_reporter(guard, framework="microsoft_agent_framework")
        return wrapped
    elif fw == "copilot_studio":
        from .adapters.copilot_studio import CopilotStudioAdapter
        adapter = CopilotStudioAdapter(guard)
        wrapped = adapter.wrap_webhook_app(agent)
        _auto_start_reporter(guard, framework="copilot_studio")
        return wrapped
    elif fw == "bedrock_agentcore":
        from .adapters.bedrock_agentcore import BedrockAgentCoreAdapter
        adapter = BedrockAgentCoreAdapter(guard)
        wrapped = adapter.wrap_agentcore_app(agent)
        _auto_start_reporter(guard, framework="bedrock_agentcore")
        return wrapped
    elif fw == "databricks_mosaic":
        from .adapters.databricks import DatabricksAdapter
        adapter = DatabricksAdapter(guard)
        wrapped = adapter.wrap_chat_agent(agent)
        _auto_start_reporter(guard, framework="databricks_mosaic")
        return wrapped
    else:
        return _wrap_generic(agent, guard)


def _detect_framework(agent: Any) -> str:
    """Auto-detect which framework the agent uses."""
    cls_name = type(agent).__name__
    module = type(agent).__module__ or ""

    # LangGraph: CompiledGraph, CompiledStateGraph, StateGraph
    if "langgraph" in module or cls_name in ("CompiledGraph", "CompiledStateGraph", "StateGraph"):
        return "langgraph"

    # Microsoft Agent Framework MUST be checked before CrewAI / OpenAI
    # Agents because all three expose a class named "Agent". MSAF's
    # module path is the disambiguator — only match when the agent's
    # class actually lives under ``agent_framework.*``.
    if module.startswith("agent_framework") or cls_name in (
        "BaseAgent", "AgentExecutor", "AgentMiddlewareLayer",
    ):
        return "microsoft_agent_framework"

    # Databricks Mosaic AI — ChatAgent / ResponsesAgent subclasses
    # constructed at module scope. Detection by module path
    # (databricks.* / mlflow.*) is the disambiguator vs CrewAI's
    # generic class-name match. NOT confused with the older "bedrock"
    # framework key (Strands `Agent`); Databricks classes are
    # distinct (ChatAgent / ResponsesAgent live in databricks.agents
    # or in mlflow.pyfunc).
    if module.startswith("databricks") or module.startswith("mlflow") or cls_name in (
        "ChatAgent", "ResponsesAgent",
    ):
        return "databricks_mosaic"

    # AWS Bedrock AgentCore (the new Oct-2025 runtime, distinct from
    # the older "bedrock" framework which is Strands-based). Detected
    # via the bedrock_agentcore module path or the BedrockAgentCoreApp
    # class name. Routed to its own _wrap_bedrock_agentcore branch
    # above — DO NOT confuse with cls_name=="Agent" which is Strands.
    if module.startswith("bedrock_agentcore") or cls_name in (
        "BedrockAgentCoreApp",
    ):
        return "bedrock_agentcore"

    # CrewAI: Agent, Crew
    if "crewai" in module or cls_name in ("Agent", "Crew"):
        return "crewai"

    # OpenAI Agents SDK
    if "agents" in module and "openai" in module:
        return "openai"

    # MCP: Client or Server objects
    if "mcp" in module or cls_name in ("ClientSession", "MCPClient", "Server", "FastMCP"):
        return "mcp"

    # A2A: Agent-to-Agent protocol
    if "a2a" in module or cls_name in ("A2AClient", "A2AServer"):
        return "a2a"

    # EvoAgentX: WorkFlow, WorkFlowGraph, CustomizeAgent
    if "evoagentx" in module or cls_name in ("WorkFlow", "WorkFlowGraph", "CustomizeAgent", "AgentManager"):
        return "evoagentx"

    # Copilot Studio: customer hosts a FastAPI receiver that processes
    # Power Automate POSTs (see acp.observability.providers.copilot_studio_webhook).
    # Detect: a FastAPI app object with at least one /api/copilot/* route.
    # Class-name check alone is too loose ("FastAPI" is generic) so we
    # also require a copilot route to avoid false positives on plain
    # FastAPI services.
    if cls_name == "FastAPI" or "fastapi" in module.lower():
        try:
            for route in (getattr(agent, "routes", None) or []):
                p = (getattr(route, "path", "") or "").lower()
                if "/api/copilot" in p or "copilot/telemetry" in p:
                    return "copilot_studio"
        except Exception:
            pass  # Best-effort; fall through to generic detection

    # Check for common tool patterns
    if hasattr(agent, "tools") and isinstance(getattr(agent, "tools"), (list, dict)):
        return "generic"

    if callable(agent):
        return "generic"

    return "generic"


# ── LangGraph Auto-Wrap ──

def _wrap_langgraph(graph: Any, guard: Any) -> Any:
    """Wrap a LangGraph compiled graph.

    Strategy: Intercept the ToolNode's invoke method so ALL tool calls
    go through ACP governance automatically.
    """
    wrapped_count = 0

    # Strategy 1: Wrap ToolNode if it exists in the graph
    if hasattr(graph, "nodes"):
        nodes = graph.nodes if isinstance(graph.nodes, dict) else {}
        for node_name, node in nodes.items():
            # ToolNode has a .tools list or .tools_by_name dict
            if hasattr(node, "tools_by_name"):
                for tool_name, tool in node.tools_by_name.items():
                    if hasattr(tool, "func") and not getattr(tool, "_acp_wrapped", False):
                        tool.func = _make_guarded(tool.func, tool_name, guard)
                        tool._acp_wrapped = True
                        wrapped_count += 1
            elif hasattr(node, "tools"):
                for tool in (node.tools if isinstance(node.tools, list) else []):
                    name = getattr(tool, "name", getattr(tool, "__name__", str(tool)))
                    if hasattr(tool, "func") and not getattr(tool, "_acp_wrapped", False):
                        tool.func = _make_guarded(tool.func, name, guard)
                        tool._acp_wrapped = True
                        wrapped_count += 1

    # Strategy 2: Wrap the graph entry points — inject the ACP recursion
    # limit and (v0.8.2) open a new ACP task per invocation so Q1 / Q11
    # count per request, not per process lifetime.
    if not getattr(graph, "_acp_invoke_wrapped", False):
        _wrap_graph_entry_points(graph, guard)
        graph._acp_invoke_wrapped = True

    # Strategy 3: If no tools found in nodes, try wrapping via the graph's tool list
    if wrapped_count == 0 and hasattr(graph, "tools"):
        for tool in graph.tools:
            name = getattr(tool, "name", getattr(tool, "__name__", str(tool)))
            if hasattr(tool, "func") and not getattr(tool, "_acp_wrapped", False):
                tool.func = _make_guarded(tool.func, name, guard)
                tool._acp_wrapped = True
                wrapped_count += 1

    # Strategy 4: Wrap PregelNode.bound.ainvoke directly
    # LangGraph's Pregel executor calls bound.ainvoke() for async paths
    # (ainvoke/astream_events). Patching bound.func or bound.afunc doesn't
    # reliably intercept because RunnableCallable may cache references.
    # Instead, we wrap the ainvoke method itself as middleware.
    if wrapped_count == 0 and hasattr(graph, "nodes"):
        nodes = graph.nodes if isinstance(graph.nodes, dict) else {}
        for node_name, node in list(nodes.items()):
            if node_name.startswith("__"):
                continue
            bound = getattr(node, "bound", None)
            if bound and hasattr(bound, "ainvoke") and not getattr(bound, "_acp_wrapped", False):
                _original_ainvoke = bound.ainvoke

                def _make_ainvoke_wrapper(_orig, _name, _guard):
                    async def _wrapped_ainvoke(*args, **kwargs):
                        import time as _t
                        _start = _t.time()
                        try:
                            _guard.pre_tool_call(tool_name=_name, args={})
                        except Exception:
                            raise
                        try:
                            from acp.cost_tracker import cost_tracker as _ct
                            _ct.flush()  # reset before node
                            result = await _orig(*args, **kwargs)
                            _elapsed = (_t.time() - _start) * 1000
                            # Read cost from tracker (populated by LLMService) or from result dict
                            _ct_tokens, _ct_cost = _ct.flush()
                            _tokens = _ct_tokens or (result.pop("_acp_tokens", 0) if isinstance(result, dict) else 0)
                            _cost = _ct_cost or (result.pop("_acp_cost", 0.0) if isinstance(result, dict) else 0.0)
                            _guard.post_tool_call(
                                tool_name=_name, result=result,
                                tokens_used=_tokens, cost_usd=_cost, success=True,
                            )
                            return result
                        except Exception as e:
                            _guard.post_tool_call(tool_name=_name, success=False, error=str(e), exception=e)
                            raise
                    return _wrapped_ainvoke

                bound.ainvoke = _make_ainvoke_wrapper(_original_ainvoke, node_name, guard)
                bound._acp_wrapped = True
                # Also wrap sync invoke for graph.invoke() callers
                if hasattr(bound, "invoke"):
                    _original_invoke = bound.invoke

                    def _make_invoke_wrapper(_orig, _name, _guard):
                        def _wrapped_invoke(*args, **kwargs):
                            import time as _t
                            _start = _t.time()
                            try:
                                _guard.pre_tool_call(tool_name=_name, args={})
                            except Exception:
                                raise
                            try:
                                from acp.cost_tracker import cost_tracker as _ct
                                _ct.flush()  # reset before node
                                result = _orig(*args, **kwargs)
                                _ct_tokens, _ct_cost = _ct.flush()
                                _tokens = _ct_tokens or (result.pop("_acp_tokens", 0) if isinstance(result, dict) else 0)
                                _cost = _ct_cost or (result.pop("_acp_cost", 0.0) if isinstance(result, dict) else 0.0)
                                _guard.post_tool_call(
                                    tool_name=_name, result=result,
                                    tokens_used=_tokens, cost_usd=_cost, success=True,
                                )
                                return result
                            except Exception as e:
                                _guard.post_tool_call(tool_name=_name, success=False, error=str(e), exception=e)
                                raise
                        return _wrapped_invoke

                    bound.invoke = _make_invoke_wrapper(_original_invoke, node_name, guard)
                wrapped_count += 1

    logger.info(
        f"[ACP] LangGraph: wrapped {wrapped_count} tools/nodes",
        extra={"event": "auto_wrap", "acp_framework": "langgraph",
               "acp_wrapped_count": wrapped_count,
               "acp_agent": getattr(guard.config, "agent_name", "")},
    )

    # Start reporter if dashboard URL is set
    _auto_start_reporter(guard, framework="langgraph")

    return graph


# ── CrewAI Auto-Wrap ──

def _wrap_crewai(agent: Any, guard: Any) -> Any:
    """Wrap a CrewAI agent or crew.

    CrewAI agents have a .tools list that we can iterate and wrap.
    """
    wrapped_count = 0

    # Wrap a single agent's tools
    if hasattr(agent, "tools") and isinstance(agent.tools, list):
        for i, tool in enumerate(agent.tools):
            if hasattr(tool, "func") and not getattr(tool, "_acp_wrapped", False):
                name = getattr(tool, "name", getattr(tool.func, "__name__", f"tool_{i}"))
                tool.func = _make_guarded(tool.func, name, guard)
                tool._acp_wrapped = True
                wrapped_count += 1
            elif callable(tool) and not getattr(tool, "_acp_wrapped", False):
                name = getattr(tool, "name", getattr(tool, "__name__", f"tool_{i}"))
                agent.tools[i] = _make_guarded(tool, name, guard)
                agent.tools[i]._acp_wrapped = True
                wrapped_count += 1

    # If it's a Crew, wrap all agents in the crew
    if hasattr(agent, "agents") and isinstance(agent.agents, list):
        for crew_agent in agent.agents:
            _wrap_crewai(crew_agent, guard)

    logger.info(
        f"[ACP] CrewAI: wrapped {wrapped_count} tools",
        extra={"event": "auto_wrap", "acp_framework": "crewai",
               "acp_wrapped_count": wrapped_count,
               "acp_agent": getattr(guard.config, "agent_name", "")},
    )
    _auto_start_reporter(guard, framework="crewai")
    return agent


# ── OpenAI Agents SDK Auto-Wrap ──

def _wrap_openai_agents(agent: Any, guard: Any) -> Any:
    """Wrap an OpenAI Agents SDK agent.

    These agents have tools as a list of function definitions.
    """
    wrapped_count = 0

    if hasattr(agent, "tools") and isinstance(agent.tools, list):
        for i, tool in enumerate(agent.tools):
            if hasattr(tool, "on_invoke_tool") and not getattr(tool, "_acp_wrapped", False):
                original = tool.on_invoke_tool
                tool_name = getattr(tool, "name", f"tool_{i}")
                tool.on_invoke_tool = _make_guarded_async(original, tool_name, guard)
                tool._acp_wrapped = True
                wrapped_count += 1

    logger.info(
        f"[ACP] OpenAI Agents: wrapped {wrapped_count} tools",
        extra={"event": "auto_wrap", "acp_framework": "openai",
               "acp_wrapped_count": wrapped_count,
               "acp_agent": getattr(guard.config, "agent_name", "")},
    )
    _auto_start_reporter(guard, framework="openai")
    return agent


# ── Generic Auto-Wrap ──

def _wrap_generic(agent: Any, guard: Any) -> Any:
    """Wrap a generic Python agent.

    Discovers callable attributes that look like tools and wraps them.
    """
    wrapped_count = 0

    # If agent has a .tools list
    if hasattr(agent, "tools") and isinstance(agent.tools, list):
        for i, tool in enumerate(agent.tools):
            if callable(tool) and not getattr(tool, "_acp_wrapped", False):
                name = getattr(tool, "name", getattr(tool, "__name__", f"tool_{i}"))
                agent.tools[i] = _make_guarded(tool, name, guard)
                agent.tools[i]._acp_wrapped = True
                wrapped_count += 1

    # If agent has a .tools dict
    elif hasattr(agent, "tools") and isinstance(agent.tools, dict):
        for name, tool in agent.tools.items():
            if callable(tool) and not getattr(tool, "_acp_wrapped", False):
                agent.tools[name] = _make_guarded(tool, name, guard)
                agent.tools[name]._acp_wrapped = True
                wrapped_count += 1

    # Wrap callable methods that look like tools (have "tool" in name or are decorated)
    if wrapped_count == 0:
        for attr_name in dir(agent):
            if attr_name.startswith("_"):
                continue
            attr = getattr(agent, attr_name, None)
            if callable(attr) and not getattr(attr, "_acp_wrapped", False):
                # Only wrap methods that look like tools
                if any(kw in attr_name.lower() for kw in ["tool", "query", "create", "search", "execute", "call", "invoke"]):
                    setattr(agent, attr_name, _make_guarded(attr, attr_name, guard))
                    getattr(agent, attr_name)._acp_wrapped = True
                    wrapped_count += 1

    logger.info(
        f"[ACP] Generic: wrapped {wrapped_count} tools/methods",
        extra={"event": "auto_wrap", "acp_framework": "generic",
               "acp_wrapped_count": wrapped_count,
               "acp_agent": getattr(guard.config, "agent_name", "")},
    )
    _auto_start_reporter(guard, framework="generic")
    return agent


# ── Graph entry points (LangGraph) ──

def _acp_cfg(guard: Any, config: dict | None) -> dict:
    cfg = dict(config or {})
    if "recursion_limit" not in cfg:
        cfg["recursion_limit"] = guard.config.loop_guard.max_iterations + 5
    return cfg


def _wrap_graph_entry_points(graph: Any, guard: Any) -> None:
    """Wrap invoke / ainvoke / stream / astream: one ACP task per call."""
    import inspect

    if hasattr(graph, "invoke"):
        _orig_invoke = graph.invoke

        @functools.wraps(_orig_invoke)
        def guarded_invoke(input_data: Any, config: dict | None = None, **kwargs: Any) -> Any:
            guard.begin_task()
            return _orig_invoke(input_data, config=_acp_cfg(guard, config), **kwargs)

        graph.invoke = guarded_invoke

    if hasattr(graph, "ainvoke") and inspect.iscoroutinefunction(graph.ainvoke):
        _orig_ainvoke = graph.ainvoke

        @functools.wraps(_orig_ainvoke)
        async def guarded_ainvoke(input_data: Any, config: dict | None = None, **kwargs: Any) -> Any:
            guard.begin_task()
            return await _orig_ainvoke(input_data, config=_acp_cfg(guard, config), **kwargs)

        graph.ainvoke = guarded_ainvoke

    if hasattr(graph, "stream") and callable(graph.stream):
        _orig_stream = graph.stream

        @functools.wraps(_orig_stream)
        def guarded_stream(input_data: Any, config: dict | None = None, **kwargs: Any) -> Any:
            guard.begin_task()
            return _orig_stream(input_data, config=_acp_cfg(guard, config), **kwargs)

        graph.stream = guarded_stream

    if hasattr(graph, "astream") and callable(graph.astream):
        _orig_astream = graph.astream

        @functools.wraps(_orig_astream)
        def guarded_astream(input_data: Any, config: dict | None = None, **kwargs: Any) -> Any:
            guard.begin_task()
            return _orig_astream(input_data, config=_acp_cfg(guard, config), **kwargs)

        graph.astream = guarded_astream


# ── Core Wrapper Factory ──

def _make_guarded(func: Callable, tool_name: str, guard: Any) -> Callable:
    """Wrap a sync function with ACP governance."""
    from .guard import ACPViolation

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.time()

        # Pre-check: policy, budget, autonomy, content scan
        try:
            guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
        except ACPViolation:
            raise

        # Execute tool
        try:
            result = func(*args, **kwargs)
            elapsed = (time.time() - start) * 1000

            # Post-check: cost tracking, output scanning
            tokens = 0
            cost = 0.0
            if isinstance(result, dict):
                tokens = result.pop("_acp_tokens", 0)
                cost = result.pop("_acp_cost", 0.0)

            guard.post_tool_call(
                tool_name=tool_name,
                result=result,
                tokens_used=tokens,
                cost_usd=cost,
                success=True,
            )
            return result
        except ACPViolation:
            raise
        except Exception as e:
            guard.post_tool_call(tool_name=tool_name, success=False, error=str(e), exception=e)
            raise

    wrapper._acp_wrapped = True
    return wrapper


def _make_guarded_async_node(guarded_sync_func: Callable, node_name: str, guard: Any) -> Callable:
    """Create an async wrapper that runs the already-guarded sync func in executor.

    LangGraph's RunnableCallable.afunc runs the sync function in a thread executor.
    We replace afunc with our own async function that calls the guarded sync wrapper,
    ensuring pre/post_tool_call fires even on ainvoke/astream paths.

    v0.4.2 (2026-04-28): bridge cost_tracker state across the
    async-task → executor-thread boundary. ``cost_tracker`` is backed by
    ``contextvars.ContextVar``, which gives each asyncio Task its own
    accumulator — but ``loop.run_in_executor`` does NOT propagate the
    parent task's context to the worker thread (it gets a fresh root
    context). So we explicitly capture the executor thread's
    add(tokens, cost) calls and re-apply them to the parent task's
    context after the work returns. Without this, every cost recorded
    inside a sync LangGraph node — running on the default executor —
    was silently dropped when the ainvoke wrapper later called flush().
    """
    import asyncio

    from .cost_tracker import cost_tracker as _ct

    async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
        loop = asyncio.get_event_loop()

        def _exec_with_cost_capture():
            # Inside the executor thread we run in a FRESH context (new
            # thread, no parent inheritance). Drain anything left by a
            # previous task on this thread, run the sync work, harvest
            # whatever the work added, return the result + the delta.
            _ct.flush()
            try:
                result = guarded_sync_func(*args, **kwargs)
            finally:
                tokens_added, cost_added = _ct.flush()
            return result, tokens_added, cost_added

        result, tokens_added, cost_added = await loop.run_in_executor(
            None, _exec_with_cost_capture,
        )
        # Bridge the executor's cost back to the parent task's
        # context so the post_tool_call flush() sees it.
        if tokens_added or cost_added:
            _ct.add(tokens=tokens_added, cost_usd=cost_added)
        return result

    async_wrapper._acp_wrapped = True
    return async_wrapper


def _make_guarded_async(func: Callable, tool_name: str, guard: Any) -> Callable:
    """Wrap an async function with ACP governance."""
    from .guard import ACPViolation
    import asyncio

    @functools.wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.time()

        try:
            guard.pre_tool_call(tool_name=tool_name, args=kwargs or {})
        except ACPViolation:
            raise

        try:
            result = await func(*args, **kwargs)
            tokens = 0
            cost = 0.0
            if isinstance(result, dict):
                tokens = result.pop("_acp_tokens", 0)
                cost = result.pop("_acp_cost", 0.0)

            guard.post_tool_call(
                tool_name=tool_name, result=result,
                tokens_used=tokens, cost_usd=cost, success=True,
            )
            return result
        except ACPViolation:
            raise
        except Exception as e:
            guard.post_tool_call(tool_name=tool_name, success=False, error=str(e), exception=e)
            raise

    wrapper._acp_wrapped = True
    return wrapper


# ── Auto-Reporter ──

def _auto_start_reporter(guard: Any, framework: str = "custom") -> None:
    """Start dashboard reporter automatically if ACP_DASHBOARD_URL is set."""
    import os
    dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "")
    if not dashboard_url:
        return
    if getattr(guard, "_reporter_started", False):
        return

    try:
        from .reporter import ACPDashboardReporter
        reporter = ACPDashboardReporter(guard, dashboard_url=dashboard_url, framework=framework)
        reporter.start()
        guard._reporter = reporter
        guard._reporter_started = True
        logger.info(
            f"[ACP] Auto-started dashboard reporter → {dashboard_url} (framework: {framework})",
            extra={"event": "reporter_started", "acp_framework": framework,
                   "acp_dashboard_url": dashboard_url,
                   "acp_agent": getattr(guard.config, "agent_name", "")},
        )
    except Exception as e:
        logger.debug(
            f"[ACP] Reporter auto-start failed: {e}",
            extra={"event": "reporter_unavailable",
                   "acp_dashboard_url": dashboard_url, "acp_error": str(e)[:200]},
        )
