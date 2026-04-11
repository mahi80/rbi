"""Q11: Cost Optimization — Per-agent/task/BU spending caps, budget alerts, model routing.

ABG Risk: 73% of teams report being one prompt away from budget disaster.
Uncontrolled token spending can cause multi-crore financial impact.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import CostConfig

logger = logging.getLogger("acp.cost")


@dataclass
class CostMetrics:
    """Tracks cost metrics for a session."""

    total_cost_usd: float = 0.0
    cost_per_tool: dict[str, float] = field(default_factory=dict)
    cost_per_model: dict[str, float] = field(default_factory=dict)
    call_count: int = 0
    alerts_fired: set[float] = field(default_factory=set)
    started_at: float = field(default_factory=time.time)


class CostGate:
    """Enforces spending limits and provides cost-aware model routing.

    Usage:
        gate = CostGate(CostConfig(budget_per_task_usd=1.0))

        # Before each call
        model = gate.select_model(task_complexity="simple")

        # After each call
        gate.record_cost(tool_name="sap_query", cost_usd=0.05, model="claude-haiku")

        # Check if we can continue
        if not gate.can_continue():
            break
    """

    def __init__(self, config: CostConfig):
        self.config = config
        self.metrics = CostMetrics()

    def record_cost(
        self,
        cost_usd: float,
        tool_name: str | None = None,
        model: str | None = None,
    ) -> None:
        """Record a cost event. Raises if budget exceeded."""
        self.metrics.total_cost_usd += cost_usd
        self.metrics.call_count += 1

        if tool_name:
            self.metrics.cost_per_tool[tool_name] = (
                self.metrics.cost_per_tool.get(tool_name, 0) + cost_usd
            )
        if model:
            self.metrics.cost_per_model[model] = (
                self.metrics.cost_per_model.get(model, 0) + cost_usd
            )

        self._check_alerts()
        self._check_budget()

    def _check_alerts(self) -> None:
        """Fire alerts at configured thresholds."""
        budget = self.config.budget_per_task_usd
        if not budget:
            return

        utilization = self.metrics.total_cost_usd / budget
        for threshold in self.config.alert_thresholds:
            if utilization >= threshold and threshold not in self.metrics.alerts_fired:
                self.metrics.alerts_fired.add(threshold)
                logger.warning(
                    f"[Q11] Cost alert: ${self.metrics.total_cost_usd:.4f} "
                    f"({utilization:.0%} of ${budget:.4f} budget)"
                )

    def _check_budget(self) -> None:
        """3-tier budget enforcement: soft limit → approval → hard block."""
        budget = self.config.budget_per_task_usd
        if not budget:
            return

        utilization = self.metrics.total_cost_usd / budget

        # Tier 3: Hard block
        if utilization >= self.config.hard_block_pct:
            raise BudgetExceeded(
                f"HARD BLOCK: ${self.metrics.total_cost_usd:.4f} is "
                f"{utilization:.0%} of ${budget:.4f} budget (limit: {self.config.hard_block_pct:.0%})"
            )

        # Tier 2: Approval required
        if utilization >= self.config.approval_trigger_pct:
            if self.config.budget_mode == "approval_required":
                raise BudgetApprovalRequired(
                    f"Budget approval required: ${self.metrics.total_cost_usd:.4f} is "
                    f"{utilization:.0%} of ${budget:.4f} budget"
                )
            elif self.config.budget_mode == "hard_limit":
                raise BudgetExceeded(
                    f"Budget exceeded: ${self.metrics.total_cost_usd:.4f} > ${budget:.4f}"
                )

        # Tier 1: Soft limit warning
        if utilization >= self.config.soft_limit_pct:
            import warnings
            warnings.warn(
                BudgetSoftLimit(
                    f"Soft limit: ${self.metrics.total_cost_usd:.4f} is "
                    f"{utilization:.0%} of ${budget:.4f} budget"
                )
            )

    def select_model(self, task_complexity: str = "standard") -> str | None:
        """Select model based on cost-awareness and task complexity.

        Returns fallback_model for simple tasks when model routing is enabled
        and budget is running low, otherwise returns None (use default model).
        """
        if not self.config.enable_model_routing:
            return None

        budget = self.config.budget_per_task_usd
        if not budget:
            return None

        utilization = self.metrics.total_cost_usd / budget
        if utilization > 0.75 and task_complexity in ("simple", "low"):
            return self.config.fallback_model

        return None

    def can_continue(self) -> bool:
        """Check if budget allows more calls (respects 3-tier thresholds)."""
        budget = self.config.budget_per_task_usd
        if not budget:
            return True
        utilization = self.metrics.total_cost_usd / budget
        if utilization >= self.config.hard_block_pct:
            return False
        if utilization >= self.config.approval_trigger_pct and self.config.budget_mode != "unlimited":
            return False
        return True

    def get_metrics(self) -> dict[str, Any]:
        """Return cost metrics for dashboard / Langfuse."""
        budget = self.config.budget_per_task_usd
        return {
            "total_cost_usd": self.metrics.total_cost_usd,
            "budget_usd": budget,
            "utilization_pct": (
                self.metrics.total_cost_usd / budget * 100 if budget else 0
            ),
            "call_count": self.metrics.call_count,
            "cost_per_tool": dict(self.metrics.cost_per_tool),
            "cost_per_model": dict(self.metrics.cost_per_model),
            "avg_cost_per_call": (
                self.metrics.total_cost_usd / self.metrics.call_count
                if self.metrics.call_count > 0
                else 0
            ),
            "alerts_fired": sorted(self.metrics.alerts_fired),
        }


class BudgetSoftLimit(UserWarning):
    """Warning issued when soft budget limit (default 80%) is reached. Agent continues."""


class BudgetApprovalRequired(Exception):
    """Raised when budget approval trigger (default 100%) is reached. Agent should pause."""


class BudgetExceeded(Exception):
    """Raised when hard budget block (default 200%) is reached. Agent must stop."""
