"""Q22: Performance SLAs — Error budgets, SLO monitoring, degradation."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import SLAConfig

logger = logging.getLogger("acp.sla")


@dataclass
class SLAMetrics:
    """Tracks SLA metrics."""

    total_requests: int = 0
    successful_requests: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    errors: int = 0
    started_at: float = field(default_factory=time.time)

    @property
    def availability(self) -> float:
        return self.successful_requests / self.total_requests if self.total_requests else 1.0

    @property
    def error_rate(self) -> float:
        return self.errors / self.total_requests if self.total_requests else 0.0

    @property
    def latency_p95(self) -> float:
        if not self.latencies_ms:
            return 0.0
        sorted_lat = sorted(self.latencies_ms)
        idx = int(len(sorted_lat) * 0.95)
        return sorted_lat[min(idx, len(sorted_lat) - 1)]


class SLAMonitor:
    """Monitors performance against SLA targets.

    Usage:
        monitor = SLAMonitor(config)
        monitor.record_request(latency_ms=1200, success=True)

        violations = monitor.check_violations()
        budget = monitor.get_error_budget_remaining()
    """

    def __init__(self, config: SLAConfig):
        self.config = config
        self.metrics = SLAMetrics()

    def record_request(self, latency_ms: float, success: bool = True, span_type: str = "tool_call") -> None:
        """Record a request outcome.

        HITL pauses (span_type="hitl_pause") are counted as successful requests
        but their latency is excluded from P95 — those durations reflect human
        thinking time, not system performance, so rolling them into the SLA
        metric makes the agent look DEGRADED when it's actually fine.
        """
        self.metrics.total_requests += 1
        if span_type != "hitl_pause":
            self.metrics.latencies_ms.append(latency_ms)
        if success:
            self.metrics.successful_requests += 1
        else:
            self.metrics.errors += 1
        logger.debug(
            "[Q22] Request recorded: latency=%.0fms success=%s span_type=%s (total=%d)",
            latency_ms, success, span_type, self.metrics.total_requests,
            extra={"event": "control_action", "acp_control_q": "Q22",
                   "acp_latency_ms": latency_ms, "acp_success": bool(success),
                   "acp_span_type": span_type,
                   "acp_total_requests": self.metrics.total_requests},
        )

    def check_violations(self) -> list[str]:
        """Check for SLA violations."""
        violations = []

        if self.metrics.availability < self.config.availability_target:
            violations.append(
                f"Availability {self.metrics.availability:.3%} < "
                f"target {self.config.availability_target:.3%}"
            )

        p95 = self.metrics.latency_p95
        if p95 > self.config.latency_target_sec * 1000:
            violations.append(
                f"P95 latency {p95:.0f}ms > target {self.config.latency_target_sec * 1000:.0f}ms"
            )

        if violations:
            for v in violations:
                logger.warning(
                    "[Q22] SLA VIOLATION: %s", v,
                    extra={"event": "control_fired", "acp_control_q": "Q22",
                           "acp_violation": v,
                           "acp_availability": self.metrics.availability,
                           "acp_latency_p95_ms": self.metrics.latency_p95},
                )
        else:
            logger.debug(
                "[Q22] No SLA violations (availability=%.3f%% p95=%.0fms)",
                self.metrics.availability * 100, self.metrics.latency_p95,
                extra={"event": "control_action", "acp_control_q": "Q22",
                       "acp_availability": self.metrics.availability,
                       "acp_latency_p95_ms": self.metrics.latency_p95},
            )
        return violations

    def get_error_budget_remaining(self) -> float:
        """Get remaining error budget (0.0 = exhausted, 1.0 = full)."""
        if self.metrics.total_requests == 0:
            return 1.0
        allowed_errors = self.metrics.total_requests * self.config.error_budget_monthly
        if allowed_errors == 0:
            return 0.0
        remaining = max(0.0, 1.0 - (self.metrics.errors / allowed_errors))
        if remaining <= 0:
            logger.warning(
                "[Q22] Error budget EXHAUSTED (%d errors / %.0f allowed)",
                self.metrics.errors, allowed_errors,
                extra={"event": "control_fired", "acp_control_q": "Q22",
                       "acp_budget_state": "exhausted",
                       "acp_errors": self.metrics.errors,
                       "acp_allowed_errors": allowed_errors},
            )
        else:
            logger.info(
                "[Q22] Error budget: %.1f%% remaining (%d errors / %.0f allowed)",
                remaining * 100, self.metrics.errors, allowed_errors,
                extra={"event": "control_action", "acp_control_q": "Q22",
                       "acp_budget_remaining_pct": round(remaining * 100, 2),
                       "acp_errors": self.metrics.errors,
                       "acp_allowed_errors": allowed_errors},
            )
        return remaining

    def get_report(self) -> dict[str, Any]:
        report = {
            "total_requests": self.metrics.total_requests,
            "availability": self.metrics.availability,
            "latency_p95_ms": self.metrics.latency_p95,
            "error_rate": self.metrics.error_rate,
            "error_budget_remaining": self.get_error_budget_remaining(),
            "violations": self.check_violations(),
        }
        logger.info(
            "[Q22] SLA Report: availability=%.3f%% p95=%.0fms errors=%.3f%% budget=%.1f%%",
            self.metrics.availability * 100, self.metrics.latency_p95,
            self.metrics.error_rate * 100, report["error_budget_remaining"] * 100,
            extra={"event": "control_action", "acp_control_q": "Q22",
                   "acp_availability": self.metrics.availability,
                   "acp_latency_p95_ms": self.metrics.latency_p95,
                   "acp_error_rate": self.metrics.error_rate,
                   "acp_budget_remaining_pct": round(report["error_budget_remaining"] * 100, 2)},
        )
        return report
