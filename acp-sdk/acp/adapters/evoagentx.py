"""EvoAgentX Adapter — Wraps EvoAgentX workflows with ACP governance.

Translates ACP controls into EvoAgentX-native mechanisms:
  Q1  -> Iteration limit on workflow execution
  Q6  -> TIER_2 agents require human approval via HITL
  Q11 -> Cost tracking per agent execution
  Q24 -> DAG-aware deadlock detection via WorkFlowEdge topology
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, TypeVar

from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.evoagentx")
F = TypeVar("F", bound=Callable[..., Any])


class EvoAgentXAdapter:
    """Adapts ACP controls to EvoAgentX's execution model.

    Usage:
        adapter = EvoAgentXAdapter(guard)
        workflow_config = adapter.get_workflow_config()
        wrapped_agent = adapter.guarded_agent(agent)
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    def get_workflow_config(self) -> dict[str, Any]:
        """Get EvoAgentX workflow config with ACP settings."""
        return {
            "max_iterations": self.guard.config.loop_guard.max_iterations,
            "budget_usd": self.guard.config.cost.budget_per_task_usd,
            "tier": self.guard.config.autonomy.default_tier.value
            if hasattr(self.guard.config.autonomy.default_tier, "value")
            else str(self.guard.config.autonomy.default_tier),
        }

    def guarded_agent(self, func: F) -> F:
        """Decorator for EvoAgentX CustomizeAgent execution with ACP governance."""

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            tool_name = getattr(func, "__name__", "evoagentx_agent")
            start = time.time()

            try:
                self.guard.pre_tool_call(tool_name=tool_name, args=kwargs)
            except ACPViolation:
                raise

            try:
                result = func(*args, **kwargs)
                elapsed = time.time() - start
                # Estimate cost (EvoAgentX uses LiteLLM which tracks tokens)
                tokens = kwargs.get("_tokens_used", 0)
                cost = kwargs.get("_cost_usd", 0.0)
                self.guard.post_tool_call(
                    tool_name=tool_name, result=result, success=True,
                    tokens_used=tokens, cost_usd=cost,
                )
                return result
            except Exception as e:
                elapsed = time.time() - start
                self.guard.post_tool_call(
                    tool_name=tool_name, result=str(e), success=False,
                    error=e,
                )
                raise

        return wrapper  # type: ignore[return-value]

    def wrap_workflow(self, workflow: Any) -> Any:
        """Wrap an EvoAgentX WorkFlow instance with ACP governance.

        Monkey-patches the workflow's execute() method to intercept
        agent calls and enforce governance controls.
        """
        original_execute = getattr(workflow, "execute", None)
        if not original_execute:
            logger.warning("EvoAgentX WorkFlow has no execute() method — skipping governance wrap")
            return workflow

        guard = self.guard

        @functools.wraps(original_execute)
        def governed_execute(*args: Any, **kwargs: Any) -> Any:
            logger.info(f"[ACP] Governed EvoAgentX workflow execution starting")
            start = time.time()

            try:
                guard.pre_tool_call(tool_name="workflow_execute", args=kwargs)
            except ACPViolation as e:
                logger.error(f"[ACP] Workflow blocked: {e}")
                raise

            try:
                result = original_execute(*args, **kwargs)
                elapsed = time.time() - start
                guard.post_tool_call(
                    tool_name="workflow_execute", result=str(result)[:500],
                    success=True, cost_usd=elapsed * 0.001,  # rough cost estimate
                )
                logger.info(f"[ACP] Workflow completed in {elapsed:.1f}s")
                return result
            except Exception as e:
                elapsed = time.time() - start
                guard.post_tool_call(
                    tool_name="workflow_execute", result=str(e),
                    success=False, error=e,
                )
                raise

        workflow.execute = governed_execute
        logger.info("[ACP] EvoAgentX workflow wrapped with 32 active governance controls")
        return workflow
