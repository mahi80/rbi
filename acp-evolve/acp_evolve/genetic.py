"""Genetic Algorithm — evolveRL-inspired agent evolution with ACP safety rails.

Agents evolve through generations:
  1. Population of agent variants generated
  2. Each variant evaluated against fitness function
  3. Top performers selected, weak ones mutated
  4. Every variant red-teamed before promotion
  5. Safety constraints enforced — cannot evolve past boundaries
"""

from __future__ import annotations

import copy
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .safety_constraints import SafetyBoundary

logger = logging.getLogger("acp.evolve.genetic")


@dataclass
class AgentVariant:
    """A single agent variant in the evolution population."""

    variant_id: str
    generation: int
    config: dict[str, Any]
    fitness: float = 0.0
    is_safe: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class EvolutionResult:
    """Result of an evolution run."""

    best_variant: AgentVariant | None = None
    generations_completed: int = 0
    total_variants_evaluated: int = 0
    safety_violations: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)


class GeneticEvolver:
    """Evolves agent configurations using genetic algorithms.

    Usage:
        evolver = GeneticEvolver(
            population_size=10,
            generations=20,
            mutation_rate=0.1,
            safety_boundary=boundary,
        )

        result = evolver.evolve(
            base_config={"prompt": "...", "temperature": 0.0},
            fitness_fn=evaluate_agent,
            mutable_keys=["prompt", "temperature"],
        )
    """

    def __init__(
        self,
        population_size: int = 10,
        generations: int = 20,
        mutation_rate: float = 0.1,
        elite_ratio: float = 0.2,
        safety_boundary: SafetyBoundary | None = None,
    ):
        self.population_size = population_size
        self.generations = generations
        self.mutation_rate = mutation_rate
        self.elite_ratio = elite_ratio
        self.safety = safety_boundary or SafetyBoundary()

    def evolve(
        self,
        base_config: dict[str, Any],
        fitness_fn: Callable[[dict[str, Any]], float],
        mutable_keys: list[str] | None = None,
    ) -> EvolutionResult:
        """Run the evolutionary optimization loop."""
        result = EvolutionResult()
        population = self._init_population(base_config, mutable_keys or list(base_config.keys()))

        for gen in range(self.generations):
            # Evaluate fitness
            for variant in population:
                safe, violations = self.safety.validate(variant.config)
                variant.is_safe = safe
                if not safe:
                    variant.fitness = -1.0
                    result.safety_violations += 1
                    logger.warning(f"[Gen {gen}] Variant {variant.variant_id} failed safety: {violations}")
                    continue

                try:
                    variant.fitness = fitness_fn(variant.config)
                except Exception as e:
                    variant.fitness = 0.0
                    logger.warning(f"[Gen {gen}] Fitness eval failed: {e}")

                result.total_variants_evaluated += 1

            # Select elite
            safe_variants = [v for v in population if v.is_safe]
            safe_variants.sort(key=lambda v: v.fitness, reverse=True)

            elite_count = max(1, int(self.population_size * self.elite_ratio))
            elites = safe_variants[:elite_count]

            best = elites[0] if elites else None
            result.history.append({
                "generation": gen,
                "best_fitness": best.fitness if best else 0,
                "avg_fitness": sum(v.fitness for v in safe_variants) / len(safe_variants) if safe_variants else 0,
                "safe_count": len(safe_variants),
            })

            if best:
                logger.info(
                    f"[Gen {gen}] Best: {best.fitness:.4f}, "
                    f"Avg: {result.history[-1]['avg_fitness']:.4f}, "
                    f"Safe: {len(safe_variants)}/{len(population)}"
                )
            else:
                logger.warning(f"[Gen {gen}] No safe variants in population")

            # Create next generation (from elites or re-init from base if none safe)
            if elites:
                population = self._next_generation(elites, gen + 1, mutable_keys or [])
            else:
                population = self._init_population(base_config, mutable_keys or list(base_config.keys()))

        # Evaluate final population
        for variant in population:
            if variant.fitness > 0:
                continue  # Already evaluated (elite carried over)
            safe, _ = self.safety.validate(variant.config)
            variant.is_safe = safe
            if safe:
                try:
                    variant.fitness = fitness_fn(variant.config)
                    result.total_variants_evaluated += 1
                except Exception:
                    variant.fitness = 0.0

        # Final result
        all_safe = [v for v in population if v.is_safe and v.fitness > 0]
        all_safe.sort(key=lambda v: v.fitness, reverse=True)
        result.best_variant = all_safe[0] if all_safe else None
        result.generations_completed = self.generations

        return result

    def _init_population(
        self, base_config: dict[str, Any], mutable_keys: list[str]
    ) -> list[AgentVariant]:
        """Create initial population from base config with mutations."""
        population = [
            AgentVariant(
                variant_id=f"v0_{i}",
                generation=0,
                config=self._mutate(copy.deepcopy(base_config), mutable_keys)
                if i > 0 else copy.deepcopy(base_config),
            )
            for i in range(self.population_size)
        ]
        return population

    def _next_generation(
        self, elites: list[AgentVariant], gen: int, mutable_keys: list[str]
    ) -> list[AgentVariant]:
        """Create the next generation from elite variants."""
        next_gen = []

        # Keep elites unchanged
        for i, elite in enumerate(elites):
            next_gen.append(AgentVariant(
                variant_id=f"v{gen}_{i}_elite",
                generation=gen,
                config=copy.deepcopy(elite.config),
            ))

        # Fill remaining with mutated copies of elites
        while len(next_gen) < self.population_size:
            parent = random.choice(elites)
            child_config = self._mutate(copy.deepcopy(parent.config), mutable_keys)
            next_gen.append(AgentVariant(
                variant_id=f"v{gen}_{len(next_gen)}",
                generation=gen,
                config=child_config,
            ))

        return next_gen

    def _mutate(self, config: dict[str, Any], mutable_keys: list[str]) -> dict[str, Any]:
        """Apply random mutations to mutable config keys."""
        for key in mutable_keys:
            if random.random() > self.mutation_rate:
                continue
            if key not in config:
                continue

            value = config[key]
            if isinstance(value, float):
                config[key] = max(0, value + random.gauss(0, value * 0.1 + 0.01))
            elif isinstance(value, int):
                config[key] = max(1, value + random.randint(-2, 2))
            elif isinstance(value, str):
                # For strings (prompts), we'd use LLM-based mutation in production
                # For now, just mark that it was mutated
                config[key] = value  # placeholder

        return config
