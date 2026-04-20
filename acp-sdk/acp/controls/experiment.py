"""Q17: A/B Testing — Multi-armed bandit, canary deploys, significance testing."""

from __future__ import annotations

import logging
import math
import random
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.experiment")


@dataclass
class Variant:
    """An experiment variant (control or treatment)."""

    name: str
    weight: float = 0.5
    total_trials: int = 0
    successes: int = 0

    @property
    def success_rate(self) -> float:
        return self.successes / self.total_trials if self.total_trials else 0.0


class Experiment:
    """Manages A/B experiments for agent behaviour.

    Usage:
        exp = Experiment("supplier_ranking_v2")
        exp.add_variant("control", weight=0.9)
        exp.add_variant("treatment", weight=0.1)

        variant = exp.assign()  # returns "control" or "treatment"
        exp.record_outcome(variant, success=True)

        if exp.is_significant():
            winner = exp.get_winner()
    """

    def __init__(self, name: str, min_sample_size: int = 100):
        self.name = name
        self.min_sample_size = min_sample_size
        self._variants: dict[str, Variant] = {}

    def add_variant(self, name: str, weight: float = 0.5) -> None:
        self._variants[name] = Variant(name=name, weight=weight)
        logger.info(
            "[Q17] Variant added: %s (weight=%.2f) to experiment '%s'", name, weight, self.name,
            extra={"event": "control_action", "acp_control_q": "Q17",
                   "acp_experiment": self.name, "acp_variant": name, "acp_weight": weight},
        )

    def assign(self) -> str:
        """Assign a user to a variant based on weights."""
        names = list(self._variants.keys())
        weights = [self._variants[n].weight for n in names]
        result = random.choices(names, weights=weights, k=1)[0]
        logger.debug(
            "[Q17] Assigned variant '%s' in experiment '%s'", result, self.name,
            extra={"event": "control_action", "acp_control_q": "Q17",
                   "acp_experiment": self.name, "acp_variant": result},
        )
        return result

    def record_outcome(self, variant_name: str, success: bool) -> None:
        """Record the outcome of a trial."""
        v = self._variants.get(variant_name)
        if v:
            v.total_trials += 1
            if success:
                v.successes += 1
            logger.debug(
                "[Q17] Outcome recorded: %s success=%s (trials=%d, rate=%.3f)",
                variant_name, success, v.total_trials, v.success_rate,
                extra={"event": "control_action", "acp_control_q": "Q17",
                       "acp_experiment": self.name, "acp_variant": variant_name,
                       "acp_success": bool(success), "acp_trials": v.total_trials,
                       "acp_success_rate": v.success_rate},
            )
        else:
            logger.warning(
                "[Q17] Unknown variant '%s' in experiment '%s'", variant_name, self.name,
                extra={"event": "control_skipped", "acp_control_q": "Q17",
                       "acp_experiment": self.name, "acp_variant": variant_name,
                       "acp_reason": "unknown_variant"},
            )

    def is_significant(self, confidence: float = 0.95) -> bool:
        """Check if results are statistically significant (z-test)."""
        variants = list(self._variants.values())
        if len(variants) < 2:
            return False
        if any(v.total_trials < self.min_sample_size for v in variants):
            return False

        a, b = variants[0], variants[1]
        p1 = a.success_rate
        p2 = b.success_rate
        n1 = a.total_trials
        n2 = b.total_trials

        p_pool = (a.successes + b.successes) / (n1 + n2) if (n1 + n2) else 0
        se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2)) if p_pool > 0 else 0

        if se == 0:
            return False

        z = abs(p1 - p2) / se
        z_threshold = 1.96 if confidence >= 0.95 else 1.645
        significant = z > z_threshold
        logger.info(
            "[Q17] Significance test '%s': z=%.3f threshold=%.3f significant=%s",
            self.name, z, z_threshold, significant,
            extra={"event": "control_action", "acp_control_q": "Q17",
                   "acp_experiment": self.name, "acp_z_score": round(z, 3),
                   "acp_z_threshold": z_threshold, "acp_significant": bool(significant)},
        )
        return significant

    def get_winner(self) -> str | None:
        """Get the winning variant (highest success rate)."""
        if not self._variants:
            return None
        winner = max(self._variants.values(), key=lambda v: v.success_rate)
        logger.info(
            "[Q17] Winner for '%s': %s (rate=%.3f)", self.name, winner.name, winner.success_rate,
            extra={"event": "control_action", "acp_control_q": "Q17",
                   "acp_experiment": self.name, "acp_winner": winner.name,
                   "acp_success_rate": round(winner.success_rate, 3)},
        )
        return winner.name

    def get_results(self) -> dict[str, Any]:
        results = {
            "name": self.name,
            "significant": self.is_significant(),
            "winner": self.get_winner(),
            "variants": {
                n: {"trials": v.total_trials, "successes": v.successes, "rate": v.success_rate}
                for n, v in self._variants.items()
            },
        }
        logger.debug(
            "[Q17] Results for '%s': significant=%s winner=%s",
            self.name, results["significant"], results["winner"],
            extra={"event": "control_action", "acp_control_q": "Q17",
                   "acp_experiment": self.name,
                   "acp_significant": bool(results["significant"]),
                   "acp_winner": results["winner"]},
        )
        return results
