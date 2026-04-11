"""Q5: Saga Pattern — Partial failure handling, compensating transactions, DLQ.

ABG Risk: 6-agent pipeline where Agent 3 fails silently but Agent 4 continues
produces confident wrong recommendations. Partial data → wrong dispatch.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger("acp.saga")


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    COMPENSATED = "compensated"
    SKIPPED = "skipped"


@dataclass
class SagaStep:
    """A single step in a saga with its compensating action."""

    name: str
    execute: Callable[..., Any]
    compensate: Callable[..., Any] | None = None
    status: StepStatus = StepStatus.PENDING
    result: Any = None
    error: str | None = None
    started_at: float | None = None
    completed_at: float | None = None

    @property
    def duration_ms(self) -> float | None:
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at) * 1000
        return None


@dataclass
class SagaResult:
    """Result of a saga execution."""

    status: str  # SUCCESS, PARTIAL, FAILED, COMPENSATED
    steps: list[dict[str, Any]] = field(default_factory=list)
    dead_letter: list[dict[str, Any]] = field(default_factory=list)


class Saga:
    """Orchestrates multi-step workflows with compensation on failure.

    Usage:
        saga = Saga("procurement-pipeline")
        saga.add_step("fetch_pr", fetch_pr_fn, compensate=cancel_pr_fn)
        saga.add_step("validate", validate_fn)
        saga.add_step("create_po", create_po_fn, compensate=delete_po_fn)

        result = saga.execute(context={"pr_id": "PR-1234"})
        if result.status == "FAILED":
            print("Failed steps:", [s for s in result.steps if s["status"] == "FAILED"])
    """

    def __init__(
        self,
        name: str,
        escalate_on_partial: bool = True,
        max_retries: int = 1,
    ):
        self.name = name
        self.escalate_on_partial = escalate_on_partial
        self.max_retries = max_retries
        self._steps: list[SagaStep] = []
        self._dead_letter: list[dict[str, Any]] = []

    def add_step(
        self,
        name: str,
        execute: Callable[..., Any],
        compensate: Callable[..., Any] | None = None,
    ) -> None:
        """Add a step to the saga."""
        self._steps.append(SagaStep(name=name, execute=execute, compensate=compensate))

    def execute(self, context: dict[str, Any] | None = None) -> SagaResult:
        """Execute all steps in order. Compensate on failure."""
        ctx = context or {}
        completed_steps: list[SagaStep] = []
        failed = False

        for step in self._steps:
            if failed:
                step.status = StepStatus.SKIPPED
                continue

            step.status = StepStatus.RUNNING
            step.started_at = time.time()

            retries = 0
            while retries <= self.max_retries:
                try:
                    step.result = step.execute(ctx)
                    step.status = StepStatus.SUCCESS
                    step.completed_at = time.time()
                    completed_steps.append(step)
                    logger.info(f"[Q5] Step '{step.name}' succeeded ({step.duration_ms:.0f}ms)")

                    if isinstance(step.result, dict):
                        ctx.update(step.result)
                    break

                except Exception as e:
                    retries += 1
                    if retries > self.max_retries:
                        step.status = StepStatus.FAILED
                        step.error = str(e)
                        step.completed_at = time.time()
                        failed = True

                        self._dead_letter.append({
                            "step": step.name,
                            "error": str(e),
                            "context": ctx,
                            "timestamp": time.time(),
                        })
                        logger.error(f"[Q5] Step '{step.name}' FAILED: {e}")
                    else:
                        logger.warning(f"[Q5] Step '{step.name}' retry {retries}/{self.max_retries}")

        if failed:
            self._compensate(completed_steps, ctx)

        status = self._determine_status()
        result = SagaResult(
            status=status,
            steps=[
                {
                    "name": s.name,
                    "status": s.status.value,
                    "duration_ms": s.duration_ms,
                    "error": s.error,
                }
                for s in self._steps
            ],
            dead_letter=list(self._dead_letter),
        )

        if status == "PARTIAL" and self.escalate_on_partial:
            logger.warning(f"[Q5] Saga '{self.name}' PARTIAL — escalating to human")

        return result

    def _compensate(self, completed: list[SagaStep], ctx: dict[str, Any]) -> None:
        """Run compensating transactions in reverse order."""
        for step in reversed(completed):
            if step.compensate:
                try:
                    step.compensate(ctx)
                    step.status = StepStatus.COMPENSATED
                    logger.info(f"[Q5] Compensated step '{step.name}'")
                except Exception as e:
                    logger.error(f"[Q5] Compensation FAILED for '{step.name}': {e}")
                    self._dead_letter.append({
                        "step": f"{step.name}_compensation",
                        "error": str(e),
                        "timestamp": time.time(),
                    })

    def _determine_status(self) -> str:
        statuses = {s.status for s in self._steps}
        if all(s.status == StepStatus.SUCCESS for s in self._steps):
            return "SUCCESS"
        if StepStatus.COMPENSATED in statuses:
            return "COMPENSATED"
        if StepStatus.FAILED in statuses and StepStatus.SUCCESS in statuses:
            return "PARTIAL"
        return "FAILED"

    def get_dead_letter(self) -> list[dict[str, Any]]:
        """Return dead letter queue entries."""
        return list(self._dead_letter)
