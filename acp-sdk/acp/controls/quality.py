"""Q7: Decision Quality — Business-impact scoring, escalation rate, override rate.

ABG Risk: 90% accuracy with wrong 10% on highest-value decisions is worse than
80% uniform accuracy. ABG needs business-impact-weighted quality metrics.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import QualityConfig

logger = logging.getLogger("acp.quality")


@dataclass
class QualityMetrics:
    """Tracks quality metrics for agent decisions."""

    total_decisions: int = 0
    correct_decisions: int = 0
    escalated_decisions: int = 0
    overridden_decisions: int = 0
    total_business_impact: float = 0.0
    correct_business_impact: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return self.correct_decisions / self.total_decisions if self.total_decisions else 0.0

    @property
    def escalation_rate(self) -> float:
        return self.escalated_decisions / self.total_decisions if self.total_decisions else 0.0

    @property
    def override_rate(self) -> float:
        return self.overridden_decisions / self.total_decisions if self.total_decisions else 0.0

    @property
    def weighted_accuracy(self) -> float:
        return (
            self.correct_business_impact / self.total_business_impact
            if self.total_business_impact else 0.0
        )

    @property
    def latency_p95(self) -> float:
        if not self.latencies_ms:
            return 0.0
        sorted_lat = sorted(self.latencies_ms)
        idx = int(len(sorted_lat) * 0.95)
        return sorted_lat[min(idx, len(sorted_lat) - 1)]


class QualityTracker:
    """Tracks and evaluates agent decision quality.

    Usage:
        tracker = QualityTracker(config)
        tracker.record_decision("d1", correct=True, business_impact=50000, latency_ms=1200)
        tracker.record_override("d2", reason="Manager preferred different supplier")

        report = tracker.get_report()
    """

    def __init__(self, config: QualityConfig):
        self.config = config
        self.metrics = QualityMetrics()
        self._decisions: list[dict[str, Any]] = []

    def record_decision(
        self,
        decision_id: str,
        correct: bool = True,
        business_impact: float = 0.0,
        latency_ms: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Record a decision outcome."""
        self.metrics.total_decisions += 1
        self.metrics.total_business_impact += business_impact
        self.metrics.latencies_ms.append(latency_ms)

        if correct:
            self.metrics.correct_decisions += 1
            self.metrics.correct_business_impact += business_impact

        self._decisions.append({
            "decision_id": decision_id,
            "correct": correct,
            "business_impact": business_impact,
            "latency_ms": latency_ms,
            "timestamp": time.time(),
            **(metadata or {}),
        })

    def record_escalation(self, decision_id: str, reason: str = "") -> None:
        """Record a decision escalated to human."""
        self.metrics.escalated_decisions += 1
        logger.info(
            f"[Q7] Escalated: {decision_id} — {reason}",
            extra={"event": "control_action", "acp_control_q": "Q7",
                   "acp_decision_id": decision_id, "acp_action": "escalated",
                   "acp_reason": str(reason)[:200]},
        )

    def record_override(self, decision_id: str, reason: str = "") -> None:
        """Record a human override of agent decision."""
        self.metrics.overridden_decisions += 1
        logger.info(
            f"[Q7] Overridden: {decision_id} — {reason}",
            extra={"event": "control_action", "acp_control_q": "Q7",
                   "acp_decision_id": decision_id, "acp_action": "overridden",
                   "acp_reason": str(reason)[:200]},
        )

    def check_thresholds(self) -> list[str]:
        """Check if quality metrics are within targets. Returns violations."""
        violations = []

        if self.metrics.escalation_rate > self.config.escalation_rate_target:
            violations.append(
                f"Escalation rate {self.metrics.escalation_rate:.1%} > "
                f"target {self.config.escalation_rate_target:.1%}"
            )

        if self.metrics.override_rate > self.config.override_rate_target:
            violations.append(
                f"Override rate {self.metrics.override_rate:.1%} > "
                f"target {self.config.override_rate_target:.1%}"
            )

        if self.metrics.latency_p95 > self.config.latency_p95_sec * 1000:
            violations.append(
                f"P95 latency {self.metrics.latency_p95:.0f}ms > "
                f"target {self.config.latency_p95_sec * 1000:.0f}ms"
            )

        return violations

    def get_report(self) -> dict[str, Any]:
        """Generate quality report."""
        return {
            "total_decisions": self.metrics.total_decisions,
            "accuracy": self.metrics.accuracy,
            "weighted_accuracy": self.metrics.weighted_accuracy,
            "escalation_rate": self.metrics.escalation_rate,
            "override_rate": self.metrics.override_rate,
            "latency_p95_ms": self.metrics.latency_p95,
            "total_business_impact": self.metrics.total_business_impact,
            "threshold_violations": self.check_thresholds(),
        }
