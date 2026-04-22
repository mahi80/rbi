"""Q14: Bias Detection + Enforcement — Fairness metrics, protected attributes,
4/5ths-rule blocking, continuous monitoring.

v2 (2026-04-22): adds enforce_decision() that blocks outcomes violating the
4/5ths rule (EEOC disparate-impact threshold of 0.8) and emits an audit row
per decision so regulators have a paper trail for every allow/block call.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..config import FairnessConfig

logger = logging.getLogger("acp.fairness")


@dataclass
class FairnessResult:
    """Result of a fairness evaluation across two groups."""

    metric_name: str
    group_a: str
    group_b: str
    value_a: float
    value_b: float
    disparity: float
    threshold: float
    passed: bool


@dataclass
class FairnessDecision:
    """Result of an individual decision check via enforce_decision()."""

    decision_type: str
    group: str
    allowed: bool
    reason: str
    disparate_impact_ratio: float  # 0..1, lower = worse disparity
    threshold: float               # configured 4/5ths floor (default 0.8)
    outcomes_in_window: int


class FairnessViolation(Exception):
    """Raised when enforce_decision() rejects an outcome because allowing it
    would push the group's positive rate below the 4/5ths threshold."""

    def __init__(self, message: str, decision: FairnessDecision):
        super().__init__(message)
        self.decision = decision


class FairnessChecker:
    """Checks agent decisions for bias across protected attributes.

    Three usage modes:

    1. Observational (legacy)::

           checker.record_outcome('supplier', 'north', True)
           results = checker.evaluate()

    2. Enforcing (new in v2) — call before granting a positive outcome. If
       the group's positive rate would fall below 4/5ths of the best group's
       rate, raises FairnessViolation::

           decision = checker.enforce_decision('supplier', 'north', positive=True, guard=guard)
           # ^ emits audit row; raises on violation

    3. Read-only summary::

           summary = checker.get_summary()

    The 4/5ths rule (0.8 threshold) is the EEOC-recognised disparate-impact
    standard used across US employment law + EU AI Act Article 10.
    """

    def __init__(self, config: FairnessConfig):
        self.config = config
        self._outcomes: list[dict[str, Any]] = []
        # 4/5ths rule: min acceptable ratio of a group's positive rate to
        # the best-performing group's rate. Default 0.8 but operators can
        # override via config.disparate_impact_threshold if present.
        self.disparate_impact_threshold = float(
            getattr(config, "disparate_impact_threshold", 0.8) or 0.8
        )

    # ── Observational API (unchanged) ──────────────────────────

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
        """Evaluate statistical-parity fairness across every pair of groups."""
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

    # ── Enforcement API (new in v2) ────────────────────────────

    def _disparate_impact_ratio(self, decision_type: str, group: str, positive: bool) -> tuple[float, int]:
        """Compute disparate-impact ratio this decision would produce.

        Returns (ratio, total_outcomes_considered). Ratio is
        ``group_positive_rate / best_group_positive_rate`` after this
        hypothetical outcome is counted in. 1.0 = parity, 0.8 = 4/5ths
        threshold, 0 = perfect disparity.
        """
        hypothetical = self._outcomes + [
            {"decision_type": decision_type, "group": group, "positive": positive}
        ]
        relevant = [o for o in hypothetical if o["decision_type"] == decision_type]

        groups: dict[str, dict[str, int]] = {}
        for o in relevant:
            g = o["group"]
            groups.setdefault(g, {"positive": 0, "total": 0})
            groups[g]["total"] += 1
            if o["positive"]:
                groups[g]["positive"] += 1

        rates = {
            g: (s["positive"] / s["total"]) if s["total"] else 0.0
            for g, s in groups.items()
        }
        if not rates or max(rates.values()) == 0:
            return 1.0, len(relevant)  # no data yet / no positives yet → can't judge
        best = max(rates.values())
        our_rate = rates.get(group, 0.0)
        return (our_rate / best) if best else 1.0, len(relevant)

    def enforce_decision(
        self,
        decision_type: str,
        group: str,
        positive: bool,
        *,
        guard: Any | None = None,
        min_outcomes_before_enforcing: int = 30,
        raise_on_violation: bool = True,
    ) -> FairnessDecision:
        """Gate a decision on the 4/5ths disparate-impact rule.

        Call this BEFORE granting/denying a positive outcome. Records the
        outcome if allowed, skips recording if blocked.

        ``min_outcomes_before_enforcing``: the first N decisions per
        decision_type are always allowed — you can't compute meaningful
        disparate impact on 2 data points. Default 30 matches EEOC
        small-sample guidance.

        Emits an audit row via the guard's event bus so every allow/block
        decision is surfaced in the dashboard's Audit view.
        """
        ratio, total = self._disparate_impact_ratio(decision_type, group, positive)

        # Rule: if we would grant a positive to a group whose post-grant
        # positive rate is below 4/5ths of the best group's rate AND we
        # have enough data to measure, block. Blocks on negative outcomes
        # only if the denial would push the ratio further down (rare —
        # handled by same rule since `positive` affects the numerator).
        should_enforce = total >= min_outcomes_before_enforcing
        allowed = not should_enforce or ratio >= self.disparate_impact_threshold

        reason = (
            f"disparate_impact_ratio={ratio:.3f} >= threshold={self.disparate_impact_threshold}"
            if allowed
            else f"4/5ths rule violated: ratio={ratio:.3f} < threshold={self.disparate_impact_threshold}"
        )

        decision = FairnessDecision(
            decision_type=decision_type,
            group=group,
            allowed=allowed,
            reason=reason,
            disparate_impact_ratio=ratio,
            threshold=self.disparate_impact_threshold,
            outcomes_in_window=total,
        )

        if allowed:
            # Record the outcome so the running ratio reflects it next call
            self.record_outcome(decision_type, group, positive)

        # Always emit — regulator needs audit of both allows AND blocks.
        try:
            from ..observability._audit_emit import emit_tool_audit
            emit_tool_audit(
                guard,
                tool_name=f"q14_fairness.{decision_type}",
                args={"group": group, "positive": positive, "ratio": round(ratio, 4)},
                result={"allowed": allowed, "reason": reason, "outcomes": total},
                success=allowed,
                span_type="control_decision",
                framework="",
                error=None if allowed else reason,
                extra_metadata={"acp_control_q": "Q14", "threshold": self.disparate_impact_threshold},
            )
        except Exception as e:
            logger.debug(f"[Q14] emit failed: {e}")

        if not allowed:
            logger.warning(
                f"[Q14] Blocked: {decision_type}/{group} positive={positive} — {reason}",
                extra={"event": "control_fired", "acp_control_q": "Q14",
                       "acp_violation_type": "disparate_impact",
                       "acp_disparate_impact_ratio": round(ratio, 4)},
            )
            # Q27 auto-wire: raise a P3 BIAS_DETECTED incident so the
            # dashboard Incidents page + Slack/Teams notify operators
            # without the customer having to plumb it manually.
            try:
                if guard is not None and getattr(guard, "_incident_manager", None):
                    viol = FairnessViolation(
                        f"Q14 4/5ths violation on {decision_type}/{group}: {reason}",
                        decision=decision,
                    )
                    guard._incident_manager.report_from_exception(
                        viol,
                        agent_id=getattr(getattr(guard, "config", None), "agent_name", "") or "",
                        bu=getattr(getattr(getattr(guard, "config", None), "tenant", None), "business_unit", "") or "",
                    )
            except Exception:
                pass  # telemetry-best-effort; never block the enforcement path
            if raise_on_violation:
                raise FairnessViolation(
                    f"[ACP-Q14] FAIRNESS: decision {decision_type} for group '{group}' "
                    f"would violate 4/5ths rule ({reason})",
                    decision=decision,
                )

        return decision
