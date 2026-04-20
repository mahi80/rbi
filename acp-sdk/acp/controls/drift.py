"""Q10: Drift Detection — Baseline comparison, statistical divergence, retraining triggers.

ABG Risk: An agent calibrated on 2024 patterns may perform poorly on 2025 patterns
post-acquisition. Without monitoring, degradation is invisible.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import DriftConfig

logger = logging.getLogger("acp.drift")


@dataclass
class DriftSnapshot:
    """A snapshot of agent metrics at a point in time."""

    timestamp: float = field(default_factory=time.time)
    accuracy: float = 0.0
    override_rate: float = 0.0
    avg_latency_ms: float = 0.0
    input_distribution: dict[str, float] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


class DriftDetector:
    """Detects model/agent drift by comparing current metrics to baseline.

    Usage:
        detector = DriftDetector(config)
        detector.set_baseline(DriftSnapshot(accuracy=0.92, override_rate=0.12))
        detector.record_current(DriftSnapshot(accuracy=0.85, override_rate=0.22))

        alerts = detector.check_drift()
        # ["Accuracy dropped 7.0pp (threshold: 10.0pp)", "Override rate 22.0% > 25.0% trigger"]
    """

    def __init__(self, config: DriftConfig):
        self.config = config
        self.baseline: DriftSnapshot | None = None
        self.current: DriftSnapshot | None = None
        self._history: list[DriftSnapshot] = []
        self._alerts: list[dict[str, Any]] = []

    def set_baseline(self, snapshot: DriftSnapshot) -> None:
        """Set the go-live baseline snapshot."""
        self.baseline = snapshot
        logger.info(
            f"[Q10] Baseline set: accuracy={snapshot.accuracy:.2%}",
            extra={"event": "control_action", "acp_control_q": "Q10",
                   "acp_action": "baseline_set",
                   "acp_baseline_accuracy": snapshot.accuracy},
        )

    def record_current(self, snapshot: DriftSnapshot) -> None:
        """Record current metrics for comparison."""
        self.current = snapshot
        self._history.append(snapshot)

    def check_drift(self) -> list[str]:
        """Compare current metrics against baseline. Returns list of drift alerts."""
        if not self.baseline or not self.current:
            return []

        alerts = []

        accuracy_drop = self.baseline.accuracy - self.current.accuracy
        if accuracy_drop > self.config.retrain_trigger_accuracy_drop:
            alert = (
                f"Accuracy dropped {accuracy_drop:.1%} "
                f"(threshold: {self.config.retrain_trigger_accuracy_drop:.1%})"
            )
            alerts.append(alert)
            logger.warning(
                f"[Q10] DRIFT: {alert}",
                extra={"event": "control_fired", "acp_control_q": "Q10",
                       "acp_drift_type": "accuracy_drop",
                       "acp_accuracy_drop": accuracy_drop},
            )

        if self.current.override_rate > self.config.retrain_trigger_override_rate:
            alert = (
                f"Override rate {self.current.override_rate:.1%} > "
                f"{self.config.retrain_trigger_override_rate:.1%} trigger"
            )
            alerts.append(alert)
            logger.warning(
                f"[Q10] DRIFT: {alert}",
                extra={"event": "control_fired", "acp_control_q": "Q10",
                       "acp_drift_type": "override_rate",
                       "acp_override_rate": self.current.override_rate},
            )

        if (self.baseline.input_distribution and self.current.input_distribution):
            js_div = self._jensen_shannon_divergence(
                self.baseline.input_distribution,
                self.current.input_distribution,
            )
            if js_div > self.config.js_divergence_threshold:
                alert = (
                    f"Input distribution drift: JS divergence {js_div:.4f} > "
                    f"{self.config.js_divergence_threshold}"
                )
                alerts.append(alert)
                logger.warning(
                    f"[Q10] DRIFT: {alert}",
                    extra={"event": "control_fired", "acp_control_q": "Q10",
                           "acp_drift_type": "input_distribution",
                           "acp_js_divergence": round(js_div, 4)},
                )

        if alerts:
            self._alerts.append({
                "timestamp": time.time(),
                "alerts": alerts,
                "baseline_accuracy": self.baseline.accuracy,
                "current_accuracy": self.current.accuracy,
            })

        return alerts

    def needs_retraining(self) -> bool:
        """Check if retraining is needed based on drift alerts."""
        return len(self.check_drift()) > 0

    def _jensen_shannon_divergence(
        self, p: dict[str, float], q: dict[str, float]
    ) -> float:
        """Calculate Jensen-Shannon divergence between two distributions."""
        all_keys = set(p.keys()) | set(q.keys())
        epsilon = 1e-10

        p_vals = [p.get(k, epsilon) for k in all_keys]
        q_vals = [q.get(k, epsilon) for k in all_keys]

        p_sum = sum(p_vals)
        q_sum = sum(q_vals)
        p_norm = [v / p_sum for v in p_vals]
        q_norm = [v / q_sum for v in q_vals]

        m = [(a + b) / 2 for a, b in zip(p_norm, q_norm)]

        def kl(dist: list[float], ref: list[float]) -> float:
            return sum(
                d * math.log(d / r) for d, r in zip(dist, ref)
                if d > 0 and r > 0
            )

        return (kl(p_norm, m) + kl(q_norm, m)) / 2

    def get_history(self) -> list[dict[str, Any]]:
        """Return drift check history."""
        return [
            {
                "timestamp": s.timestamp,
                "accuracy": s.accuracy,
                "override_rate": s.override_rate,
            }
            for s in self._history
        ]

    def get_alerts(self) -> list[dict[str, Any]]:
        """Return all drift alerts."""
        return list(self._alerts)
