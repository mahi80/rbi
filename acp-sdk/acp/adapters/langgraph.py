"""LangGraph Adapter — Wraps LangGraph graphs with ACP governance controls.

Translates ACP controls into LangGraph-native mechanisms:
  Q1  → recursion_limit, interrupt_after, custom NodeInterruptError
  Q2  → ToolNode wrapper with pre/post validators
  Q4  → LangSmith/Langfuse full trace with node-level replay
  Q6  → interrupt_before=['tool_node'] for TIER_2; conditional on user_role
  Q9  → StructuredOutputParser + Pydantic models for deterministic nodes
  Q11 → Token/cost tracking per node via state

Usage:
    from acp import ACPConfig, ACPGuard
    from acp.adapters.langgraph import LangGraphAdapter

    config = ACPConfig(agent_name="procurement", ...)
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    # Wrap your existing graph
    safe_graph = adapter.wrap(my_graph)

    # Or use decorators on individual nodes
    @adapter.guarded_node
    def my_tool_node(state):
        return call_tool(state)
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, TypeVar

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.langgraph")

F = TypeVar("F", bound=Callable[..., Any])


class LangGraphAdapter:
    """Adapts ACP controls to LangGraph's execution model.

    Provides:
    - Graph wrapping with recursion_limit from ACP config
    - Node decorators for pre/post governance checks
    - Tool call interception with policy enforcement
    - State injection for cost/token tracking
    - Autonomy-aware interrupt points
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard
        self._node_timings: dict[str, float] = {}

    @property
    def recursion_limit(self) -> int:
        """Map ACP max_iterations to LangGraph recursion_limit."""
        return self.guard.config.loop_guard.max_iterations + 5  # small buffer

    @property
    def interrupt_before(self) -> list[str] | None:
        """Return nodes that need human approval (TIER_2)."""
        if self.guard.config.autonomy.default_tier == AutonomyTier.TIER_2:
            return ["tool_node", "action_node", "execute_node"]
        return None

    @property
    def interrupt_after(self) -> list[str] | None:
        """Return nodes to interrupt after (for review)."""
        if self.guard.config.autonomy.default_tier == AutonomyTier.TIER_1:
            return ["tool_node", "action_node"]
        return None

    def get_graph_config(self) -> dict[str, Any]:
        """Get LangGraph-compatible config dict with ACP settings.

        Usage:
            graph = builder.compile()
            result = graph.invoke(input, config=adapter.get_graph_config())
        """
        config: dict[str, Any] = {
            "recursion_limit": self.recursion_limit,
            "metadata": {
                "acp_agent": self.guard.config.agent_name,
                "acp_version": self.guard.config.agent_version,
                "acp_bu": self.guard.config.tenant.business_unit,
                "acp_autonomy": self.guard.config.autonomy.default_tier.value,
            },
        }

        if self.interrupt_before:
            config["interrupt_before"] = self.interrupt_before
        if self.interrupt_after:
            config["interrupt_after"] = self.interrupt_after

        return config

    def guarded_node(self, func: F) -> F:
        """Decorator that wraps a LangGraph node with ACP governance.

        Runs pre_tool_call before and post_tool_call after the node.
        Tracks timing, tokens, and cost.

        Usage:
            @adapter.guarded_node
            def my_tool_node(state: AgentState) -> AgentState:
                result = call_tool(state["query"])
                return {"result": result}
        """

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            node_name = func.__name__
            start_time = time.time()

            try:
                self.guard.pre_tool_call(
                    tool_name=node_name,
                    args={"node": node_name},
                )
            except ACPViolation:
                raise

            try:
                result = func(*args, **kwargs)
                elapsed_ms = (time.time() - start_time) * 1000

                tokens = 0
                cost = 0.0
                if isinstance(result, dict):
                    tokens = result.get("_acp_tokens", 0)
                    cost = result.get("_acp_cost", 0.0)

                self.guard.post_tool_call(
                    tool_name=node_name,
                    result=result,
                    tokens_used=tokens,
                    cost_usd=cost,
                    success=True,
                )

                logger.debug(f"[LangGraph] Node '{node_name}' completed in {elapsed_ms:.0f}ms")
                return result

            except ACPViolation:
                raise
            except Exception as e:
                elapsed_ms = (time.time() - start_time) * 1000
                self.guard.post_tool_call(
                    tool_name=node_name,
                    success=False,
                    error=str(e),
                )
                logger.error(f"[LangGraph] Node '{node_name}' failed after {elapsed_ms:.0f}ms: {e}")
                raise

        return wrapper  # type: ignore[return-value]

    def guarded_tool(
        self,
        func: F | None = None,
        *,
        require_approval: bool = False,
        max_cost_usd: float | None = None,
        sensitive: bool = False,
        description: str = "",
    ) -> F:
        """Decorator for individual tool functions with policy enforcement.

        Can be used with or without arguments:
            @adapter.guarded_tool
            def sap_query(query: str) -> dict: ...

            @adapter.guarded_tool(require_approval=True, max_cost_usd=0.50, sensitive=True)
            def sap_create_po(amount: int, supplier: str) -> dict: ...

        Args:
            require_approval: Force TIER_2 approval for this tool regardless of global config
            max_cost_usd: Per-tool cost limit (overrides global budget for this tool)
            sensitive: Redact tool output from audit logs
            description: Human-readable description for audit trail
        """
        def decorator(fn: F) -> F:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                tool_name = fn.__name__
                start = time.time()

                try:
                    self.guard.pre_tool_call(
                        tool_name=tool_name,
                        args=kwargs,
                        user_role="approval_required" if require_approval else None,
                    )
                except ACPViolation:
                    raise

                try:
                    result = fn(*args, **kwargs)
                    elapsed = (time.time() - start) * 1000

                    # Per-tool cost limit check
                    cost = 0.0
                    if isinstance(result, dict):
                        cost = result.get("_acp_cost", 0.0)
                    if max_cost_usd and cost > max_cost_usd:
                        from ..guard import ACPViolation as _V
                        raise _V("TOOL_COST", f"Tool {tool_name} cost ${cost:.4f} exceeds limit ${max_cost_usd:.4f}")

                    log_result = "[REDACTED]" if sensitive else result
                    self.guard.post_tool_call(tool_name=tool_name, result=log_result, success=True)
                    return result
                except ACPViolation:
                    raise
                except Exception as e:
                    self.guard.post_tool_call(tool_name=tool_name, success=False, error=str(e))
                    raise

            return wrapper  # type: ignore[return-value]

        # Support both @guarded_tool and @guarded_tool(params)
        if func is not None:
            return decorator(func)
        return decorator  # type: ignore[return-value]

    def should_continue_edge(self, state: Any) -> str:
        """Conditional edge function for LangGraph: checks if agent should continue.

        Usage in graph builder:
            builder.add_conditional_edges(
                "agent",
                adapter.should_continue_edge,
                {"continue": "tool_node", "end": END, "escalate": "human_node"}
            )
        """
        if not self.guard.should_continue():
            if self.guard.state.status == "escalated":
                return "escalate"
            return "end"
        return "continue"

    def inject_acp_state(self, state: dict[str, Any]) -> dict[str, Any]:
        """Inject ACP metrics into LangGraph state for visibility.

        Call this to add ACP metrics to the graph state:
            state = adapter.inject_acp_state(state)
        """
        state["_acp_metrics"] = self.guard.get_metrics()
        state["_acp_can_continue"] = self.guard.should_continue()
        return state
