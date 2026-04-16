"""ACP-Aware Fitness Functions — Combine quality, compliance, and cost."""

from __future__ import annotations

from typing import Any, Callable


def acp_fitness(
    quality_score: float = 0.0,
    compliance_score: float = 1.0,
    cost_efficiency: float = 1.0,
    weights: dict[str, float] | None = None,
) -> float:
    """Calculate ACP-aware fitness combining quality, compliance, and cost.

    Args:
        quality_score: Agent decision quality (0-1)
        compliance_score: Regulatory compliance (0-1, must be 1.0 for regulated tasks)
        cost_efficiency: Cost efficiency (0-1, higher = cheaper)
        weights: Custom weights for each component

    Returns:
        Weighted fitness score (0-1)
    """
    w = weights or {"quality": 0.5, "compliance": 0.3, "cost": 0.2}

    # Compliance is a hard gate — 0 fitness if non-compliant
    if compliance_score < 1.0 and w.get("compliance", 0) > 0:
        return compliance_score * 0.1  # Heavy penalty

    return (
        quality_score * w.get("quality", 0.5)
        + compliance_score * w.get("compliance", 0.3)
        + cost_efficiency * w.get("cost", 0.2)
    )


def create_evaluator(
    agent_fn: Callable[[dict[str, Any], Any], Any],
    test_cases: list[dict[str, Any]],
    score_fn: Callable[[Any, Any], float],
) -> Callable[[dict[str, Any]], float]:
    """Create a fitness evaluator from test cases.

    Usage:
        evaluator = create_evaluator(
            agent_fn=run_agent,
            test_cases=[{"input": ..., "expected": ...}],
            score_fn=lambda output, expected: 1.0 if output == expected else 0.0,
        )
        fitness = evaluator(config)
    """

    def evaluate(config: dict[str, Any]) -> float:
        scores = []
        for tc in test_cases:
            try:
                output = agent_fn(config, tc["input"])
                score = score_fn(output, tc.get("expected"))
                scores.append(score)
            except Exception:
                scores.append(0.0)
        return sum(scores) / len(scores) if scores else 0.0

    return evaluate
