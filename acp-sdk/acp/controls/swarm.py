"""Swarm Governance — Managing 200+ agents running in parallel/async/sync.

Handles what single-agent ACPGuard CANNOT:
  - Global cost budget across all agents
  - Cross-agent loop detection (A→B→C→A cycles)
  - Swarm-level rate limiting
  - Agent registration and discovery
  - Shared state across concurrent agents
  - Swarm-level drift and quality metrics
  - Graceful degradation under load

Usage:
    swarm = ACPSwarm(
        name="hindalco-procurement-swarm",
        business_unit="hindalco",
        global_budget_usd=100.0,
        max_concurrent_agents=50,
        global_iteration_limit=10000,
    )

    # Register agents — each gets its own ACPGuard but shares swarm limits
    guard1 = swarm.register_agent("procurement-agent-1", tier=AutonomyTier.TIER_2)
    guard2 = swarm.register_agent("maintenance-agent-1", tier=AutonomyTier.TIER_2)

    # Agents run in parallel — swarm tracks global state
    guard1.pre_tool_call("sap_query", args={...})
    guard2.pre_tool_call("mes_read", args={...})  # concurrent

    # Swarm detects cross-agent loops, budget exhaustion, rate limits
    metrics = swarm.get_swarm_metrics()
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..config import ACPConfig, AutonomyTier, LoopGuardConfig, CostConfig, TenantConfig
from ..guard import ACPGuard, ACPEvent, ACPViolation

logger = logging.getLogger("acp.swarm")


class SwarmMode(str, Enum):
    PARALLEL = "parallel"      # Agents run independently, swarm tracks global state
    PIPELINE = "pipeline"      # Sequential: A → B → C
    FAN_OUT = "fan_out"        # One triggers many: A → [B, C, D]
    FAN_IN = "fan_in"          # Many feed one: [B, C, D] → E
    MESH = "mesh"              # Any agent can call any other


@dataclass
class AgentRegistration:
    """A registered agent in the swarm."""

    agent_id: str
    agent_name: str
    guard: ACPGuard
    tier: AutonomyTier
    status: str = "idle"  # idle, running, completed, failed, throttled
    started_at: float | None = None
    calls_made: int = 0
    cost_usd: float = 0.0
    last_tool: str = ""
    called_by: str | None = None  # Which agent triggered this one


class SwarmBudgetExceeded(Exception):
    """Raised when the global swarm budget is exhausted."""


class SwarmRateLimited(Exception):
    """Raised when swarm concurrency or rate limit is hit."""


class CrossAgentLoop(Exception):
    """Raised when a cross-agent circular dependency is detected."""


class ACPSwarm:
    """Governs a swarm of 200+ agents with shared global controls.

    Each agent gets its own ACPGuard (per-agent limits still apply).
    The swarm adds GLOBAL governance on top:
      - Shared cost budget
      - Cross-agent loop detection
      - Concurrency limits
      - Global iteration cap
      - Swarm-level metrics
    """

    def __init__(
        self,
        name: str,
        business_unit: str = "default",
        global_budget_usd: float = 100.0,
        max_concurrent_agents: int = 50,
        global_iteration_limit: int = 10000,
        rate_limit_per_second: int = 100,
        mode: SwarmMode = SwarmMode.PARALLEL,
    ):
        self.name = name
        self.business_unit = business_unit
        self.global_budget_usd = global_budget_usd
        self.max_concurrent_agents = max_concurrent_agents
        self.global_iteration_limit = global_iteration_limit
        self.rate_limit_per_second = rate_limit_per_second
        self.mode = mode

        self._agents: dict[str, AgentRegistration] = {}
        self._lock = threading.Lock()
        self._global_cost: float = 0.0
        self._global_iterations: int = 0
        self._call_timestamps: list[float] = []
        self._call_graph: dict[str, set[str]] = {}  # agent_id -> set of agents it called
        self._events: list[dict[str, Any]] = []
        self._started_at = time.time()

    def register_agent(
        self,
        agent_name: str,
        tier: AutonomyTier = AutonomyTier.TIER_2,
        per_agent_budget: float | None = None,
        per_agent_iterations: int = 15,
        config_overrides: dict[str, Any] | None = None,
    ) -> ACPGuard:
        """Register an agent in the swarm. Returns its ACPGuard.

        The guard has per-agent limits AND is connected to swarm global limits.
        """
        agent_id = f"{agent_name}_{len(self._agents)}"

        config = ACPConfig(
            agent_name=agent_name,
            loop_guard=LoopGuardConfig(max_iterations=per_agent_iterations),
            cost=CostConfig(budget_per_task_usd=per_agent_budget),
            tenant=TenantConfig(business_unit=self.business_unit),
            **(config_overrides or {}),
        )

        guard = ACPGuard(config)

        # Connect guard events to swarm tracking
        guard.on_event(lambda event: self._on_agent_event(agent_id, event))

        reg = AgentRegistration(
            agent_id=agent_id,
            agent_name=agent_name,
            guard=guard,
            tier=tier,
        )
        self._agents[agent_id] = reg

        logger.info(f"[Swarm] Registered: {agent_name} ({agent_id}), tier={tier.value}")
        return guard

    def pre_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        target_agent_id: str | None = None,
    ) -> None:
        """Swarm-level pre-check before any agent tool call.

        Checks:
          1. Global budget not exhausted
          2. Global iteration limit not hit
          3. Concurrency limit not exceeded
          4. Rate limit not exceeded
          5. No cross-agent circular dependency
        """
        with self._lock:
            # 1. Global budget
            if self._global_cost >= self.global_budget_usd:
                raise SwarmBudgetExceeded(
                    f"Swarm budget exhausted: ${self._global_cost:.2f} >= ${self.global_budget_usd:.2f}"
                )

            # 2. Global iterations
            self._global_iterations += 1
            if self._global_iterations > self.global_iteration_limit:
                raise ACPViolation(
                    "SWARM_LOOP",
                    f"Global iteration limit: {self._global_iterations} > {self.global_iteration_limit}",
                )

            # 3. Concurrency
            running = sum(1 for a in self._agents.values() if a.status == "running")
            if running >= self.max_concurrent_agents:
                raise SwarmRateLimited(
                    f"Concurrency limit: {running} >= {self.max_concurrent_agents}"
                )

            # 4. Rate limit
            now = time.time()
            self._call_timestamps = [t for t in self._call_timestamps if now - t < 1.0]
            if len(self._call_timestamps) >= self.rate_limit_per_second:
                raise SwarmRateLimited(
                    f"Rate limit: {len(self._call_timestamps)} >= {self.rate_limit_per_second}/s"
                )
            self._call_timestamps.append(now)

            # 5. Cross-agent loop detection
            if target_agent_id:
                self._record_call(agent_id, target_agent_id)
                cycle = self._detect_cycle(agent_id)
                if cycle:
                    raise CrossAgentLoop(
                        f"Cross-agent loop detected: {' -> '.join(cycle)}"
                    )

            # Update agent status
            agent = self._agents.get(agent_id)
            if agent:
                agent.status = "running"
                agent.calls_made += 1
                agent.last_tool = tool_name
                if not agent.started_at:
                    agent.started_at = now

    def post_tool_call(
        self,
        agent_id: str,
        cost_usd: float = 0.0,
        success: bool = True,
    ) -> None:
        """Record a completed tool call at swarm level. Resets agent to idle."""
        with self._lock:
            self._global_cost += cost_usd
            agent = self._agents.get(agent_id)
            if agent:
                agent.status = "idle"  # Free up concurrency slot
                agent.cost_usd += cost_usd

    def complete_agent(self, agent_id: str, status: str = "completed") -> None:
        """Mark an agent as completed in the swarm."""
        agent = self._agents.get(agent_id)
        if agent:
            agent.status = status
            logger.info(f"[Swarm] {agent.agent_name} ({agent_id}) -> {status}")

    def _on_agent_event(self, agent_id: str, event: ACPEvent) -> None:
        """Handle events from individual agent guards."""
        self._events.append({
            "agent_id": agent_id,
            "event_type": event.event_type,
            "timestamp": event.timestamp,
            "data": event.data,
        })

        # Track cost from tool_call_end events
        if event.event_type == "tool_call_end":
            cost = event.data.get("cost_usd", 0)
            if cost:
                with self._lock:
                    self._global_cost += cost

    def _record_call(self, from_agent: str, to_agent: str) -> None:
        """Record an agent-to-agent call for cycle detection."""
        if from_agent not in self._call_graph:
            self._call_graph[from_agent] = set()
        self._call_graph[from_agent].add(to_agent)

    def _detect_cycle(self, start: str) -> list[str] | None:
        """Detect circular dependency in the agent call graph."""
        visited: set[str] = set()
        path: list[str] = []

        def dfs(node: str) -> bool:
            if node in visited:
                cycle_start = path.index(node) if node in path else 0
                return True
            visited.add(node)
            path.append(node)
            for neighbor in self._call_graph.get(node, set()):
                if neighbor in path:
                    path.append(neighbor)
                    return True
                if neighbor not in visited and dfs(neighbor):
                    return True
            path.pop()
            return False

        if dfs(start):
            return path
        return None

    def get_swarm_metrics(self) -> dict[str, Any]:
        """Get comprehensive swarm-level metrics."""
        agents = list(self._agents.values())
        running = [a for a in agents if a.status == "running"]
        completed = [a for a in agents if a.status == "completed"]
        failed = [a for a in agents if a.status == "failed"]

        return {
            "swarm_name": self.name,
            "business_unit": self.business_unit,
            "mode": self.mode.value,
            "total_agents": len(agents),
            "running": len(running),
            "completed": len(completed),
            "failed": len(failed),
            "idle": len([a for a in agents if a.status == "idle"]),
            "global_cost_usd": round(self._global_cost, 4),
            "global_budget_usd": self.global_budget_usd,
            "budget_utilization": round(self._global_cost / self.global_budget_usd * 100, 1) if self.global_budget_usd else 0,
            "global_iterations": self._global_iterations,
            "iteration_limit": self.global_iteration_limit,
            "events_total": len(self._events),
            "elapsed_sec": round(time.time() - self._started_at, 1),
            "agents": {
                a.agent_id: {
                    "name": a.agent_name,
                    "status": a.status,
                    "calls": a.calls_made,
                    "cost": round(a.cost_usd, 4),
                    "tier": a.tier.value,
                    "last_tool": a.last_tool,
                }
                for a in agents
            },
        }

    def get_agent_ids(self) -> list[str]:
        """Get all registered agent IDs."""
        return list(self._agents.keys())

    def get_call_graph(self) -> dict[str, list[str]]:
        """Get the agent-to-agent call graph."""
        return {k: list(v) for k, v in self._call_graph.items()}

    # ── Cascade operations: pause/stop/kill all agents ──

    def pause_all(self, reason: str = "Swarm paused by dashboard") -> int:
        """Cascade PAUSE to all running agents. Returns count of agents paused."""
        count = 0
        with self._lock:
            for reg in self._agents.values():
                if reg.status in ("running", "idle"):
                    reg.guard._paused = True
                    reg.status = "paused"
                    count += 1
        logger.warning(f"[Swarm] PAUSE ALL: {count}/{len(self._agents)} agents paused — {reason}")
        self._events.append({"event_type": "swarm_pause", "agents_affected": count, "reason": reason})
        return count

    def resume_all(self) -> int:
        """Resume all paused agents. Returns count resumed."""
        count = 0
        with self._lock:
            for reg in self._agents.values():
                if reg.status == "paused" or getattr(reg.guard, '_paused', False):
                    reg.guard._paused = False
                    reg.status = "idle"
                    count += 1
        logger.info(f"[Swarm] RESUME ALL: {count} agents resumed")
        self._events.append({"event_type": "swarm_resume", "agents_affected": count})
        return count

    def stop_all(self, reason: str = "Swarm stopped by dashboard") -> int:
        """Cascade graceful STOP to all agents. Sets status and pauses guards."""
        count = 0
        with self._lock:
            for reg in self._agents.values():
                if reg.status not in ("completed", "failed", "stopped", "killed"):
                    reg.guard._paused = True
                    reg.guard.state.status = "stopped"
                    reg.status = "stopped"
                    count += 1
        logger.warning(f"[Swarm] STOP ALL: {count}/{len(self._agents)} agents stopped — {reason}")
        self._events.append({"event_type": "swarm_stop", "agents_affected": count, "reason": reason})
        return count

    def kill_all(self, reason: str = "Swarm killed by dashboard") -> int:
        """Cascade KILL to all agents. Immediate block — no cleanup."""
        count = 0
        with self._lock:
            for reg in self._agents.values():
                if reg.status not in ("completed", "failed", "killed"):
                    reg.guard._paused = True
                    reg.guard.state.status = "killed"
                    reg.status = "killed"
                    count += 1
        logger.critical(f"[Swarm] KILL ALL: {count}/{len(self._agents)} agents killed — {reason}")
        self._events.append({"event_type": "swarm_kill", "agents_affected": count, "reason": reason})
        return count

    def pause_agent(self, agent_id: str) -> bool:
        """Pause a single agent by ID."""
        reg = self._agents.get(agent_id)
        if not reg:
            return False
        reg.guard._paused = True
        reg.status = "paused"
        logger.warning(f"[Swarm] PAUSE: {reg.agent_name} ({agent_id})")
        return True

    def resume_agent(self, agent_id: str) -> bool:
        """Resume a single agent by ID."""
        reg = self._agents.get(agent_id)
        if not reg:
            return False
        reg.guard._paused = False
        reg.status = "idle"
        logger.info(f"[Swarm] RESUME: {reg.agent_name} ({agent_id})")
        return True

    def kill_agent(self, agent_id: str) -> bool:
        """Kill a single agent by ID."""
        reg = self._agents.get(agent_id)
        if not reg:
            return False
        reg.guard._paused = True
        reg.guard.state.status = "killed"
        reg.status = "killed"
        logger.critical(f"[Swarm] KILL: {reg.agent_name} ({agent_id})")
        return True

    def shutdown(self) -> dict[str, Any]:
        """Shutdown the swarm and return final metrics."""
        self.stop_all(reason="Swarm shutdown")
        metrics = self.get_swarm_metrics()
        logger.info(f"[Swarm] {self.name} shutdown: {metrics['total_agents']} agents, ${metrics['global_cost_usd']:.2f} total cost")
        return metrics
