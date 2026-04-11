"""CrewAI Adapter — Wraps CrewAI agents/tasks with ACP governance.

Translates ACP controls into CrewAI-native mechanisms:
  Q1  → max_iter per agent + task timeout config
  Q2  → GuardrailsAI integration as tool decorator
  Q6  → human_input=True for supervised tasks; role-based crew config
  Q9  → output_pydantic on tasks requiring structured determinism
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, TypeVar

from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.adapters.crewai")
F = TypeVar("F", bound=Callable[..., Any])


class CrewAIAdapter:
    """Adapts ACP controls to CrewAI's execution model.

    Usage:
        adapter = CrewAIAdapter(guard)
        agent_config = adapter.get_agent_config()
        task_config = adapter.get_task_config(supervised=True)
    """

    def __init__(self, guard: ACPGuard):
        self.guard = guard

    def get_agent_config(self) -> dict[str, Any]:
        """Get CrewAI agent config with ACP settings."""
        from ..config import AutonomyTier

        return {
            "max_iter": self.guard.config.loop_guard.max_iterations,
            "verbose": self.guard.config.tracing.trace_decisions,
            "allow_delegation": (
                self.guard.config.autonomy.default_tier != AutonomyTier.TIER_1
            ),
            "memory": True,
            "max_retry_limit": self.guard.config.loop_guard.max_tool_retries,
        }

    def get_task_config(self, supervised: bool = False) -> dict[str, Any]:
        """Get CrewAI task config with ACP settings."""
        from ..config import AutonomyTier

        tier = self.guard.config.autonomy.default_tier
        needs_human = supervised or tier == AutonomyTier.TIER_2

        config: dict[str, Any] = {
            "human_input": needs_human,
        }

        if self.guard.config.determinism.enforce_json_schema:
            config["output_json"] = True

        return config

    def guarded_tool(self, func: F) -> F:
        """Decorator for CrewAI tools with ACP governance."""

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            tool_name = func.__name__

            try:
                self.guard.pre_tool_call(tool_name=tool_name, args=kwargs)
            except ACPViolation:
                raise

            try:
                result = func(*args, **kwargs)
                self.guard.post_tool_call(tool_name=tool_name, result=result, success=True)
                return result
            except ACPViolation:
                raise
            except Exception as e:
                self.guard.post_tool_call(tool_name=tool_name, success=False, error=str(e))
                raise

        return wrapper  # type: ignore[return-value]

    def task_callback(self, output: Any) -> None:
        """Callback for CrewAI task completion — logs to ACP."""
        logger.info(f"[CrewAI] Task completed")
        self.guard.post_tool_call(
            tool_name="crewai_task",
            result=str(output)[:200],
            success=True,
        )
