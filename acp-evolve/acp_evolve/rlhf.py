"""RLHF — Reinforcement Learning from Human Feedback.

Closes the loop:
  Human Override → Feedback Captured → Reward Model Updated → Fitness Adjusted
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.evolve.rlhf")


@dataclass
class RewardSignal:
    """A reward signal derived from human feedback."""

    decision_id: str
    original_output: Any
    human_correction: Any
    reward: float  # -1 to 1 (negative = override, positive = approved)
    feedback_type: str = ""  # override, rating, flag


class RewardModel:
    """Simple reward model trained on human feedback.

    In production, this would be a trained ML model.
    Here we use a pattern-matching heuristic as a starting point.

    Usage:
        model = RewardModel()
        model.add_signal(RewardSignal(decision_id="d1", ..., reward=-1.0))
        adjusted_fitness = model.adjust_fitness(base_fitness=0.8, config=agent_config)
    """

    def __init__(self):
        self._signals: list[RewardSignal] = []
        self._pattern_rewards: dict[str, float] = {}

    def add_signal(self, signal: RewardSignal) -> None:
        """Add a reward signal from human feedback."""
        self._signals.append(signal)
        logger.info(f"[RLHF] Reward signal: {signal.decision_id} = {signal.reward:+.2f}")

    def add_signals_from_feedback(self, feedback_entries: list[dict[str, Any]]) -> None:
        """Convert feedback collector entries to reward signals."""
        for entry in feedback_entries:
            reward = -1.0 if entry.get("feedback_type") == "override" else 0.0
            if entry.get("feedback_type") == "rating":
                value = entry.get("value", 3)
                reward = (value - 3) / 2  # Normalize 1-5 to -1..1

            self.add_signal(RewardSignal(
                decision_id=entry.get("decision_id", ""),
                original_output=None,
                human_correction=entry.get("value"),
                reward=reward,
                feedback_type=entry.get("feedback_type", ""),
            ))

    def get_average_reward(self) -> float:
        """Get the average reward across all signals."""
        if not self._signals:
            return 0.0
        return sum(s.reward for s in self._signals) / len(self._signals)

    def adjust_fitness(self, base_fitness: float, config: dict[str, Any] | None = None) -> float:
        """Adjust fitness score based on accumulated reward signals.

        Positive average reward boosts fitness, negative penalizes.
        """
        avg_reward = self.get_average_reward()
        adjustment = avg_reward * 0.2  # 20% influence from human feedback
        return max(0.0, min(1.0, base_fitness + adjustment))

    def get_override_rate(self) -> float:
        """Get the rate of negative (override) signals."""
        if not self._signals:
            return 0.0
        overrides = sum(1 for s in self._signals if s.reward < 0)
        return overrides / len(self._signals)

    def get_stats(self) -> dict[str, Any]:
        return {
            "total_signals": len(self._signals),
            "average_reward": self.get_average_reward(),
            "override_rate": self.get_override_rate(),
            "positive_signals": sum(1 for s in self._signals if s.reward > 0),
            "negative_signals": sum(1 for s in self._signals if s.reward < 0),
        }
