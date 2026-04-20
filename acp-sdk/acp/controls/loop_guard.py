"""Q1: Loop Prevention — Iteration caps, token budgets, circuit breakers, dead-man switch.

ABG Risk: An agent looping SAP BAPI calls can auto-generate thousands of erroneous
purchase orders. A cement kiln maintenance agent stuck in a loop could trigger false
shutdown sequences.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import LoopGuardConfig

logger = logging.getLogger("acp.loop_guard")


@dataclass
class LoopMetrics:
    """Tracks loop-related metrics for a single session."""

    iteration_count: int = 0
    tokens_used: int = 0
    tool_retries: dict[str, int] = field(default_factory=dict)
    node_start_times: dict[str, float] = field(default_factory=dict)
    circuit_breaker_open_tools: set[str] = field(default_factory=set)
    violations: list[str] = field(default_factory=list)


class LoopGuard:
    """Enforces iteration caps, token budgets, circuit breakers, and dead-man switch.

    Usage:
        guard = LoopGuard(LoopGuardConfig(max_iterations=15, token_budget=50000))

        for step in agent_loop:
            guard.check_iteration()
            guard.start_node("tool_call")

            result = call_tool(...)

            guard.end_node("tool_call")
            guard.add_tokens(result.tokens)

            if result.failed:
                guard.record_retry("tool_call")
    """

    def __init__(self, config: LoopGuardConfig):
        self.config = config
        self.metrics = LoopMetrics()

    def check_iteration(self) -> None:
        """Check iteration count. Call at the start of each agent loop step."""
        self.metrics.iteration_count += 1

        if self.metrics.iteration_count > self.config.max_iterations:
            msg = (
                f"Iteration limit exceeded: {self.metrics.iteration_count} > "
                f"{self.config.max_iterations}"
            )
            self.metrics.violations.append(msg)
            logger.error(
                f"[Q1] {msg}",
                extra={"event": "control_fired", "acp_control_q": "Q1",
                       "acp_violation_type": "iteration_limit",
                       "acp_iterations": self.metrics.iteration_count,
                       "acp_max_iterations": self.config.max_iterations},
            )
            raise LoopViolation(msg)

        if self.metrics.iteration_count >= self.config.deadman_switch_steps:
            msg = f"Dead-man switch at step {self.metrics.iteration_count}. Escalating to human."
            self.metrics.violations.append(msg)
            logger.warning(
                f"[Q1] {msg}",
                extra={"event": "control_fired", "acp_control_q": "Q1",
                       "acp_violation_type": "deadman_switch",
                       "acp_iterations": self.metrics.iteration_count},
            )
            raise DeadManSwitchTriggered(msg)

    def check_tokens(self, additional: int = 0) -> None:
        """Check token budget. Call after each LLM/tool call."""
        self.metrics.tokens_used += additional
        if self.metrics.tokens_used > self.config.token_budget:
            msg = (
                f"Token budget exceeded: {self.metrics.tokens_used} > "
                f"{self.config.token_budget}"
            )
            self.metrics.violations.append(msg)
            logger.error(
                f"[Q1] {msg}",
                extra={"event": "control_fired", "acp_control_q": "Q1",
                       "acp_violation_type": "token_budget",
                       "acp_tokens_used": self.metrics.tokens_used,
                       "acp_token_budget": self.config.token_budget},
            )
            raise LoopViolation(msg)

    def add_tokens(self, count: int) -> None:
        """Add tokens and check budget."""
        self.check_tokens(count)

    def start_node(self, node_name: str) -> None:
        """Start timing a node execution."""
        self.metrics.node_start_times[node_name] = time.time()

    def end_node(self, node_name: str) -> None:
        """End timing a node. Raises if timeout exceeded."""
        start = self.metrics.node_start_times.pop(node_name, None)
        if start is None:
            return
        elapsed = time.time() - start
        if elapsed > self.config.timeout_per_node_sec:
            msg = f"Node '{node_name}' timed out: {elapsed:.1f}s > {self.config.timeout_per_node_sec}s"
            self.metrics.violations.append(msg)
            logger.error(
                f"[Q1] {msg}",
                extra={"event": "control_fired", "acp_control_q": "Q1",
                       "acp_violation_type": "node_timeout",
                       "acp_node": node_name,
                       "acp_elapsed_sec": round(elapsed, 2),
                       "acp_timeout_sec": self.config.timeout_per_node_sec},
            )
            raise NodeTimeout(msg)

    def record_retry(self, tool_name: str) -> None:
        """Record a tool retry. Opens circuit breaker if threshold exceeded."""
        retries = self.metrics.tool_retries.get(tool_name, 0) + 1
        self.metrics.tool_retries[tool_name] = retries

        if retries >= self.config.max_tool_retries and self.config.circuit_breaker_enabled:
            self.metrics.circuit_breaker_open_tools.add(tool_name)
            msg = f"Circuit breaker opened for '{tool_name}' after {retries} retries"
            self.metrics.violations.append(msg)
            logger.warning(
                f"[Q1] {msg}",
                extra={"event": "control_fired", "acp_control_q": "Q1",
                       "acp_violation_type": "circuit_breaker_open",
                       "acp_tool": tool_name, "acp_retries": retries},
            )
            raise CircuitBreakerOpen(msg)

    def is_tool_available(self, tool_name: str) -> bool:
        """Check if a tool's circuit breaker is closed (available)."""
        return tool_name not in self.metrics.circuit_breaker_open_tools

    def can_continue(self) -> bool:
        """Check if the agent should keep running."""
        if self.metrics.iteration_count >= self.config.max_iterations:
            return False
        if self.metrics.tokens_used >= self.config.token_budget:
            return False
        return True

    def get_metrics(self) -> dict[str, Any]:
        """Return current loop metrics for observability."""
        return {
            "iterations": self.metrics.iteration_count,
            "max_iterations": self.config.max_iterations,
            "tokens_used": self.metrics.tokens_used,
            "token_budget": self.config.token_budget,
            "utilization_pct": (
                self.metrics.iteration_count / self.config.max_iterations * 100
                if self.config.max_iterations > 0
                else 0
            ),
            "circuit_breakers_open": list(self.metrics.circuit_breaker_open_tools),
            "tool_retries": dict(self.metrics.tool_retries),
            "violations": self.metrics.violations,
        }


class LoopViolation(Exception):
    """Raised when a loop guard limit is exceeded."""


class DeadManSwitchTriggered(Exception):
    """Raised when the dead-man switch triggers (escalate to human)."""


class NodeTimeout(Exception):
    """Raised when a node exceeds its timeout."""


class CircuitBreakerOpen(Exception):
    """Raised when a tool's circuit breaker is open."""
