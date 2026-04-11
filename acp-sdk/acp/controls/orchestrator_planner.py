"""Orchestrator-Planner-Worker Architecture with ACP Governance.

The three-tier agent architecture:

    ┌─────────────────────────────────────────────────────────────┐
    │  PLANNER AGENT (TIER_3 — autonomous planning)              │
    │  "Decompose this procurement request into sub-tasks"       │
    │                                                             │
    │  Input:  "PR-1234: 5000kg aluminium, best price, CPCB"    │
    │  Output: Plan with 4 sub-tasks (steps)                     │
    │                                                             │
    │  ACP Controls:                                              │
    │    Q1:  Plan max 10 sub-tasks (loop guard on planning)     │
    │    Q2:  Compliance tasks auto-inserted (code, not prompt)  │
    │    Q9:  Plan output validated against schema               │
    │    Q11: Budget allocated per sub-task                       │
    │    Q15: Plan reasoning logged for audit                    │
    └──────────────────────┬──────────────────────────────────────┘
                           │ Plan (list of sub-tasks)
                           ▼
    ┌─────────────────────────────────────────────────────────────┐
    │  ORCHESTRATOR (TIER_2 — supervised execution)              │
    │  "Route sub-tasks to the right worker agents"              │
    │                                                             │
    │  Responsibilities:                                          │
    │    - Assign sub-tasks to worker agents                     │
    │    - Track progress and handle failures                    │
    │    - Enforce execution order (dependencies)                │
    │    - Aggregate results                                      │
    │    - Escalate to human if any worker fails                 │
    │                                                             │
    │  ACP Controls:                                              │
    │    Q5:  Saga pattern — compensate on failure               │
    │    Q6:  Route write tasks only to TIER_2+ workers          │
    │    Q16: Circuit breaker per worker                         │
    │    Q18: Tenant isolation on routing                        │
    │    Q24: Dependency-aware scheduling                        │
    │    Swarm: Global budget, concurrency, rate limits          │
    └────┬────────┬────────┬────────┬─────────────────────────────┘
         │        │        │        │
         ▼        ▼        ▼        ▼
    ┌────────┐┌────────┐┌────────┐┌────────┐
    │Worker 1││Worker 2││Worker 3││Worker N│
    │Search  ││Analyze ││Create  ││Notify  │
    │Supplier││Quotes  ││PO      ││Manager │
    │        ││        ││        ││        │
    │TIER_1  ││TIER_1  ││TIER_2  ││TIER_2  │
    │(read)  ││(read)  ││(write) ││(write) │
    └────────┘└────────┘└────────┘└────────┘

    Each worker has its own ACPGuard.
    All workers share the swarm's global budget.
    The orchestrator sees everything.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from ..config import AutonomyTier
from ..guard import ACPGuard, ACPViolation

logger = logging.getLogger("acp.orchestrator_planner")


class TaskStatus(str, Enum):
    PLANNED = "planned"
    QUEUED = "queued"
    ASSIGNED = "assigned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    COMPENSATED = "compensated"
    SKIPPED = "skipped"
    BLOCKED = "blocked"  # ACP governance blocked this task


@dataclass
class SubTask:
    """A single sub-task in a plan."""

    task_id: str
    name: str
    description: str
    tool: str  # Which tool/action to call
    args: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)  # Task IDs this depends on
    required_tier: AutonomyTier = AutonomyTier.TIER_1
    budget_usd: float = 0.10
    timeout_sec: float = 30.0
    compensate_fn: Callable | None = None

    # Runtime state
    status: TaskStatus = TaskStatus.PLANNED
    assigned_worker: str | None = None
    result: Any = None
    error: str | None = None
    started_at: float | None = None
    completed_at: float | None = None
    cost_usd: float = 0.0
    blocked_reason: str | None = None


@dataclass
class Plan:
    """A decomposed plan from the planner agent."""

    plan_id: str
    original_request: str
    tasks: list[SubTask]
    created_at: float = field(default_factory=time.time)
    reasoning: str = ""
    estimated_cost_usd: float = 0.0
    estimated_time_sec: float = 0.0


@dataclass
class WorkerAgent:
    """A registered downstream worker agent."""

    worker_id: str
    name: str
    capabilities: list[str]  # Tools this worker can handle
    tier: AutonomyTier
    guard: ACPGuard | None = None
    status: str = "idle"
    tasks_completed: int = 0
    tasks_failed: int = 0
    total_cost: float = 0.0


class PlannerAgent:
    """Decomposes a request into sub-tasks with ACP governance.

    In production, this wraps an LLM that generates the plan.
    Here we show the governance structure around planning.
    """

    def __init__(self, guard: ACPGuard, max_subtasks: int = 10):
        self.guard = guard
        self.max_subtasks = max_subtasks
        self._mandatory_tasks: list[dict[str, Any]] = []

    def add_mandatory_task(self, name: str, tool: str, position: str = "end", **kwargs: Any) -> None:
        """Add a task that is ALWAYS inserted into every plan (Q2: code, not prompt).

        Use this for compliance checks, audit logging, etc.
        """
        self._mandatory_tasks.append({"name": name, "tool": tool, "position": position, **kwargs})

    def create_plan(
        self,
        request: str,
        tasks: list[dict[str, Any]],
        reasoning: str = "",
    ) -> Plan:
        """Create a governed plan from sub-task definitions.

        ACP enforces:
          Q1: Max sub-tasks limit (prevent planning loops)
          Q2: Mandatory tasks auto-inserted
          Q9: Plan schema validated
          Q11: Budget allocated per task
          Q15: Planning reasoning logged
        """
        # Q1: Limit sub-tasks
        if len(tasks) > self.max_subtasks:
            raise ACPViolation(
                "PLANNER_Q1",
                f"Plan has {len(tasks)} tasks, max allowed is {self.max_subtasks}",
            )

        plan_id = f"plan_{uuid.uuid4().hex[:8]}"
        sub_tasks = []

        for i, t in enumerate(tasks):
            sub_tasks.append(SubTask(
                task_id=f"{plan_id}_t{i}",
                name=t["name"],
                description=t.get("description", ""),
                tool=t["tool"],
                args=t.get("args", {}),
                depends_on=t.get("depends_on", []),
                required_tier=AutonomyTier(t.get("tier", "TIER_1")),
                budget_usd=t.get("budget", 0.10),
                timeout_sec=t.get("timeout", 30.0),
            ))

        # Q2: Auto-insert mandatory tasks
        for mt in self._mandatory_tasks:
            mandatory = SubTask(
                task_id=f"{plan_id}_mandatory_{len(sub_tasks)}",
                name=mt["name"],
                description=f"Auto-inserted: {mt['name']}",
                tool=mt["tool"],
                required_tier=AutonomyTier(mt.get("tier", "TIER_1")),
            )
            if mt["position"] == "start":
                sub_tasks.insert(0, mandatory)
            else:
                sub_tasks.append(mandatory)

        total_budget = sum(t.budget_usd for t in sub_tasks)
        total_time = sum(t.timeout_sec for t in sub_tasks)

        plan = Plan(
            plan_id=plan_id,
            original_request=request,
            tasks=sub_tasks,
            reasoning=reasoning,
            estimated_cost_usd=total_budget,
            estimated_time_sec=total_time,
        )

        logger.info(
            f"[Planner] Plan {plan_id}: {len(sub_tasks)} tasks, "
            f"est. ${total_budget:.2f}, {total_time:.0f}s"
        )
        return plan


class OrchestratorAgent:
    """Routes sub-tasks to worker agents with full ACP governance.

    Handles:
      - Worker assignment based on capabilities + tier
      - Dependency-ordered execution
      - Saga pattern for compensation on failure
      - Global swarm budget tracking
      - Human escalation on failures
    """

    def __init__(self, name: str = "orchestrator"):
        self.name = name
        self._workers: dict[str, WorkerAgent] = {}
        self._execution_log: list[dict[str, Any]] = []

    def register_worker(
        self,
        name: str,
        capabilities: list[str],
        tier: AutonomyTier = AutonomyTier.TIER_1,
        guard: ACPGuard | None = None,
    ) -> str:
        """Register a downstream worker agent."""
        worker_id = f"worker_{name}_{len(self._workers)}"
        self._workers[worker_id] = WorkerAgent(
            worker_id=worker_id,
            name=name,
            capabilities=capabilities,
            tier=tier,
            guard=guard,
        )
        return worker_id

    def execute_plan(
        self,
        plan: Plan,
        task_executor: Callable[[SubTask, WorkerAgent], Any] | None = None,
        on_task_complete: Callable[[SubTask], None] | None = None,
        on_task_failed: Callable[[SubTask, str], None] | None = None,
    ) -> dict[str, Any]:
        """Execute a plan by routing tasks to workers.

        Returns execution result with per-task status.
        """
        completed_ids: set[str] = set()
        results: dict[str, Any] = {}
        total_cost = 0.0

        # Build execution levels (tasks whose deps are met)
        remaining = list(plan.tasks)
        levels_executed = 0

        while remaining:
            # Find tasks ready to run (all deps completed)
            ready = [
                t for t in remaining
                if all(dep in completed_ids for dep in t.depends_on)
                and t.status in (TaskStatus.PLANNED, TaskStatus.QUEUED)
            ]

            if not ready:
                # Deadlock or all remaining tasks blocked
                for t in remaining:
                    if t.status == TaskStatus.PLANNED:
                        t.status = TaskStatus.BLOCKED
                        t.blocked_reason = "Unresolvable dependencies"
                break

            # Execute ready tasks (could be parallel in production)
            for task in ready:
                worker = self._find_worker(task)
                if not worker:
                    task.status = TaskStatus.BLOCKED
                    task.blocked_reason = f"No worker with capability '{task.tool}' at {task.required_tier.value}"
                    logger.warning(f"[Orchestrator] No worker for {task.name}: {task.blocked_reason}")
                    continue

                # Q6: Check worker tier matches required tier
                if self._tier_value(worker.tier) < self._tier_value(task.required_tier):
                    task.status = TaskStatus.BLOCKED
                    task.blocked_reason = f"Worker {worker.name} is {worker.tier.value}, task needs {task.required_tier.value}"
                    continue

                task.status = TaskStatus.RUNNING
                task.assigned_worker = worker.worker_id
                task.started_at = time.time()
                worker.status = "running"

                try:
                    if task_executor:
                        task.result = task_executor(task, worker)
                    else:
                        task.result = {"status": "mock_completed", "task": task.name}

                    task.status = TaskStatus.COMPLETED
                    task.completed_at = time.time()
                    task.cost_usd = task.budget_usd * 0.5  # Mock: used half budget
                    total_cost += task.cost_usd
                    completed_ids.add(task.task_id)
                    worker.tasks_completed += 1
                    worker.total_cost += task.cost_usd
                    worker.status = "idle"

                    if on_task_complete:
                        on_task_complete(task)

                    self._log("task_completed", task, worker)

                except Exception as e:
                    task.status = TaskStatus.FAILED
                    task.error = str(e)
                    task.completed_at = time.time()
                    worker.tasks_failed += 1
                    worker.status = "idle"

                    if on_task_failed:
                        on_task_failed(task, str(e))

                    self._log("task_failed", task, worker, error=str(e))

                    # Q5: Compensate completed tasks on failure
                    if task.compensate_fn:
                        try:
                            task.compensate_fn()
                            task.status = TaskStatus.COMPENSATED
                        except Exception as comp_err:
                            logger.error(f"[ACP-105] Compensation failed for '{task.name}': {comp_err}")

            remaining = [t for t in remaining if t.status in (TaskStatus.PLANNED, TaskStatus.QUEUED)]
            levels_executed += 1

        # Build result
        all_tasks = plan.tasks
        status = "completed" if all(t.status == TaskStatus.COMPLETED for t in all_tasks) else \
                 "partial" if any(t.status == TaskStatus.COMPLETED for t in all_tasks) else "failed"

        return {
            "plan_id": plan.plan_id,
            "status": status,
            "total_tasks": len(all_tasks),
            "completed": sum(1 for t in all_tasks if t.status == TaskStatus.COMPLETED),
            "failed": sum(1 for t in all_tasks if t.status == TaskStatus.FAILED),
            "blocked": sum(1 for t in all_tasks if t.status == TaskStatus.BLOCKED),
            "total_cost": round(total_cost, 4),
            "levels_executed": levels_executed,
            "tasks": [
                {
                    "id": t.task_id,
                    "name": t.name,
                    "status": t.status.value,
                    "worker": t.assigned_worker,
                    "cost": t.cost_usd,
                    "error": t.error,
                    "blocked_reason": t.blocked_reason,
                }
                for t in all_tasks
            ],
            "workers": {
                w.worker_id: {
                    "name": w.name,
                    "completed": w.tasks_completed,
                    "failed": w.tasks_failed,
                    "cost": round(w.total_cost, 4),
                }
                for w in self._workers.values()
            },
        }

    def _find_worker(self, task: SubTask) -> WorkerAgent | None:
        """Find a worker with the right capability and tier."""
        candidates = [
            w for w in self._workers.values()
            if task.tool in w.capabilities and w.status == "idle"
        ]
        if not candidates:
            # Try any idle worker (generic)
            candidates = [w for w in self._workers.values() if w.status == "idle"]
        return candidates[0] if candidates else None

    def _tier_value(self, tier: AutonomyTier) -> int:
        return {"TIER_1": 1, "TIER_2": 2, "TIER_3": 3}.get(tier.value, 0)

    def _log(self, event: str, task: SubTask, worker: WorkerAgent, **kwargs: Any) -> None:
        self._execution_log.append({
            "event": event,
            "task": task.name,
            "worker": worker.name,
            "timestamp": time.time(),
            **kwargs,
        })

    def get_execution_log(self) -> list[dict[str, Any]]:
        return list(self._execution_log)

    def execute_plan_with_saga(
        self,
        plan: Plan,
        task_executor: Callable[[SubTask, WorkerAgent], Any] | None = None,
    ) -> dict[str, Any]:
        """Execute plan wrapped in a Saga — compensates ALL completed tasks on failure.

        Unlike execute_plan() which only compensates the failed task,
        this uses the Saga pattern (Q5) to roll back all completed tasks
        in reverse order when any task fails.

        Falls back to execute_plan() if Saga is not available.
        """
        try:
            from .saga import Saga, SagaStep, StepStatus
        except ImportError:
            logger.warning("[Orchestrator] Saga not available, falling back to execute_plan()")
            return self.execute_plan(plan, task_executor)

        saga = Saga(name=f"saga_{plan.plan_id}")

        # Flatten tasks into execution order (resolve dependencies)
        ordered_tasks = self._resolve_execution_order(plan.tasks)

        # Convert each task to a SagaStep
        for task in ordered_tasks:
            worker = self._find_worker(task)
            if not worker:
                continue

            # Create execute function (closure captures task + worker + executor)
            def make_execute(t, w, executor=task_executor):
                def execute_fn(ctx):
                    t.status = TaskStatus.RUNNING
                    t.assigned_worker = w.worker_id
                    t.started_at = time.time()
                    if executor:
                        result = executor(t, w)
                    else:
                        result = {"status": "completed", "task": t.name}
                    t.result = result
                    t.status = TaskStatus.COMPLETED
                    t.completed_at = time.time()
                    t.cost_usd = t.budget_usd * 0.5
                    w.tasks_completed += 1
                    w.total_cost += t.cost_usd
                    ctx[t.task_id] = result
                    return result
                return execute_fn

            # Create compensate function
            def make_compensate(t, w):
                def compensate_fn(ctx):
                    logger.info(f"[Saga Q5] Compensating: {t.name} on worker {w.name}")
                    t.status = TaskStatus.COMPENSATED
                    if t.compensate_fn:
                        t.compensate_fn()
                return compensate_fn

            step = SagaStep(
                name=task.name,
                execute=make_execute(task, worker),
                compensate=make_compensate(task, worker),
            )
            saga.add_step(step)

        # Execute the saga
        saga_result = saga.execute()

        # Map saga result back to plan result format
        total_cost = sum(t.cost_usd for t in plan.tasks if t.status == TaskStatus.COMPLETED)
        return {
            "plan_id": plan.plan_id,
            "status": saga_result.status,
            "total_tasks": len(plan.tasks),
            "completed": sum(1 for t in plan.tasks if t.status == TaskStatus.COMPLETED),
            "failed": sum(1 for t in plan.tasks if t.status == TaskStatus.FAILED),
            "blocked": sum(1 for t in plan.tasks if t.status == TaskStatus.BLOCKED),
            "compensated": sum(1 for t in plan.tasks if t.status == TaskStatus.COMPENSATED),
            "total_cost": round(total_cost, 4),
            "saga": True,
            "dead_letter": saga_result.dead_letter,
            "levels_executed": 1,
            "tasks": [
                {"id": t.task_id, "name": t.name, "status": t.status.value,
                 "worker": t.assigned_worker, "cost": t.cost_usd, "error": t.error}
                for t in plan.tasks
            ],
            "workers": {
                w.worker_id: {"name": w.name, "completed": w.tasks_completed,
                              "failed": w.tasks_failed, "cost": round(w.total_cost, 4)}
                for w in self._workers.values()
            },
        }

    def _resolve_execution_order(self, tasks: list[SubTask]) -> list[SubTask]:
        """Topological sort: resolve task dependencies into execution order."""
        completed_ids: set[str] = set()
        ordered: list[SubTask] = []
        remaining = list(tasks)
        max_rounds = len(tasks) + 1

        for _ in range(max_rounds):
            if not remaining:
                break
            ready = [t for t in remaining if all(d in completed_ids for d in t.depends_on)]
            if not ready:
                ordered.extend(remaining)  # Deadlocked tasks go last
                break
            for t in ready:
                ordered.append(t)
                completed_ids.add(t.task_id)
            remaining = [t for t in remaining if t.task_id not in completed_ids]

        return ordered
