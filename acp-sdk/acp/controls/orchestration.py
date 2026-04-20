"""Q24: Multi-Agent Orchestration — Coordination patterns, deadlock detection."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger("acp.orchestration")


class AgentStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class AgentNode:
    """An agent in the orchestration graph."""

    name: str
    status: AgentStatus = AgentStatus.IDLE
    depends_on: list[str] = field(default_factory=list)
    result: Any = None
    error: str | None = None
    started_at: float | None = None
    completed_at: float | None = None


class Orchestrator:
    """Orchestrates multi-agent workflows.

    Supports: orchestrator-worker, pipeline, and fan-out/fan-in patterns.

    Usage:
        orch = Orchestrator("procurement-pipeline")
        orch.add_agent("data_agent", fn=fetch_data)
        orch.add_agent("analysis_agent", fn=analyze, depends_on=["data_agent"])
        orch.add_agent("recommendation_agent", fn=recommend, depends_on=["analysis_agent"])

        results = orch.execute(context={"pr_id": "PR-1234"})
    """

    def __init__(self, name: str, max_concurrent: int = 10, timeout_sec: float = 300):
        self.name = name
        self.max_concurrent = max_concurrent
        self.timeout_sec = timeout_sec
        self._agents: dict[str, AgentNode] = {}
        self._functions: dict[str, Callable] = {}

    def add_agent(
        self,
        name: str,
        fn: Callable[..., Any] | None = None,
        depends_on: list[str] | None = None,
    ) -> None:
        """Add an agent to the orchestration graph."""
        self._agents[name] = AgentNode(name=name, depends_on=depends_on or [])
        if fn:
            self._functions[name] = fn

    def check_deadlocks(self) -> list[str]:
        """Detect circular dependencies (deadlocks)."""
        visited: set[str] = set()
        path: set[str] = set()
        cycles: list[str] = []

        def dfs(node: str) -> bool:
            visited.add(node)
            path.add(node)
            agent = self._agents.get(node)
            if agent:
                for dep in agent.depends_on:
                    if dep in path:
                        cycles.append(f"{node} → {dep} (cycle)")
                        return True
                    if dep not in visited:
                        if dfs(dep):
                            return True
            path.discard(node)
            return False

        for name in self._agents:
            if name not in visited:
                dfs(name)

        if cycles:
            logger.error(
                f"[Q24] DEADLOCK detected: {cycles}",
                extra={"event": "control_fired", "acp_control_q": "Q24",
                       "acp_violation_type": "deadlock",
                       "acp_cycles_count": len(cycles)},
            )
        return cycles

    def get_execution_order(self) -> list[list[str]]:
        """Get agents grouped by execution level (parallel within each level)."""
        remaining = set(self._agents.keys())
        completed: set[str] = set()
        levels: list[list[str]] = []

        while remaining:
            ready = [
                name for name in remaining
                if all(dep in completed for dep in self._agents[name].depends_on)
            ]
            if not ready:
                logger.error(
                    f"[Q24] Unresolvable dependencies: {remaining}",
                    extra={"event": "control_fired", "acp_control_q": "Q24",
                           "acp_violation_type": "unresolvable_deps",
                           "acp_remaining_count": len(remaining)},
                )
                break
            levels.append(ready)
            completed.update(ready)
            remaining -= set(ready)

        return levels

    def execute(self, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute all agents in dependency order."""
        ctx = dict(context or {})
        deadlocks = self.check_deadlocks()
        if deadlocks:
            raise OrchestrationError(f"Deadlock detected: {deadlocks}")

        levels = self.get_execution_order()
        start = time.time()

        for level in levels:
            for agent_name in level:
                if time.time() - start > self.timeout_sec:
                    raise OrchestrationError(f"Timeout after {self.timeout_sec}s")

                agent = self._agents[agent_name]
                fn = self._functions.get(agent_name)
                if not fn:
                    agent.status = AgentStatus.COMPLETED
                    continue

                agent.status = AgentStatus.RUNNING
                agent.started_at = time.time()

                try:
                    result = fn(ctx)
                    agent.result = result
                    agent.status = AgentStatus.COMPLETED
                    agent.completed_at = time.time()

                    if isinstance(result, dict):
                        ctx.update(result)

                    logger.info(
                        f"[Q24] Agent '{agent_name}' completed",
                        extra={"event": "control_action", "acp_control_q": "Q24",
                               "acp_sub_agent": agent_name, "acp_state": "completed"},
                    )
                except Exception as e:
                    agent.status = AgentStatus.FAILED
                    agent.error = str(e)
                    agent.completed_at = time.time()
                    logger.error(
                        f"[Q24] Agent '{agent_name}' failed: {e}",
                        extra={"event": "control_fired", "acp_control_q": "Q24",
                               "acp_sub_agent": agent_name, "acp_state": "failed",
                               "acp_error": str(e)[:200]},
                    )

        return {
            "status": "completed" if all(
                a.status == AgentStatus.COMPLETED for a in self._agents.values()
            ) else "partial",
            "agents": {
                name: {
                    "status": a.status.value,
                    "result": a.result,
                    "error": a.error,
                }
                for name, a in self._agents.items()
            },
            "context": ctx,
        }

    def get_status(self) -> dict[str, str]:
        return {name: a.status.value for name, a in self._agents.items()}


class OrchestrationError(Exception):
    """Raised on orchestration failures (deadlock, timeout)."""
