"""Q14: Bias Detection — Fairness metrics, protected attributes, continuous monitoring."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..config import FairnessConfig

logger = logging.getLogger("acp.fairness")


@dataclass
class FairnessResult:
    """Result of a fairness evaluation."""

    metric_name: str
    group_a: str
    group_b: str
    value_a: float
    value_b: float
    disparity: float
    threshold: float
    passed: bool


class FairnessChecker:
    """Checks agent decisions for bias across protected attributes.

    Usage:
        checker = FairnessChecker(config)
        checker.record_outcome("supplier_selection", group="region_north", positive=True)
        checker.record_outcome("supplier_selection", group="region_south", positive=False)

        results = checker.evaluate()
    """

    def __init__(self, config: FairnessConfig):
        self.config = config
        self._outcomes: list[dict[str, Any]] = []

    def record_outcome(
        self,
        decision_type: str,
        group: str,
        positive: bool,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Record a decision outcome for fairness tracking."""
        self._outcomes.append({
            "decision_type": decision_type,
            "group": group,
            "positive": positive,
            **(metadata or {}),
        })

    def evaluate(self, decision_type: str | None = None) -> list[FairnessResult]:
        """Evaluate fairness across groups."""
        outcomes = self._outcomes
        if decision_type:
            outcomes = [o for o in outcomes if o["decision_type"] == decision_type]

        groups: dict[str, dict[str, int]] = {}
        for o in outcomes:
            g = o["group"]
            if g not in groups:
                groups[g] = {"positive": 0, "total": 0}
            groups[g]["total"] += 1
            if o["positive"]:
                groups[g]["positive"] += 1

        results = []
        group_names = sorted(groups.keys())
        for i in range(len(group_names)):
            for j in range(i + 1, len(group_names)):
                ga, gb = group_names[i], group_names[j]
                rate_a = groups[ga]["positive"] / groups[ga]["total"] if groups[ga]["total"] else 0
                rate_b = groups[gb]["positive"] / groups[gb]["total"] if groups[gb]["total"] else 0
                disparity = abs(rate_a - rate_b)

                result = FairnessResult(
                    metric_name="statistical_parity",
                    group_a=ga,
                    group_b=gb,
                    value_a=rate_a,
                    value_b=rate_b,
                    disparity=disparity,
                    threshold=self.config.bias_threshold,
                    passed=disparity <= self.config.bias_threshold,
                )
                results.append(result)

                if not result.passed:
                    logger.warning(
                        f"[Q14] Bias detected: {ga} vs {gb}, disparity={disparity:.3f} "
                        f"> threshold={self.config.bias_threshold}"
                    )

        return results

    def get_summary(self) -> dict[str, Any]:
        """Get fairness summary."""
        results = self.evaluate()
        return {
            "total_outcomes": len(self._outcomes),
            "groups": len({o["group"] for o in self._outcomes}),
            "checks": len(results),
            "passed": sum(1 for r in results if r.passed),
            "failed": sum(1 for r in results if not r.passed),
            "max_disparity": max((r.disparity for r in results), default=0),
        }
