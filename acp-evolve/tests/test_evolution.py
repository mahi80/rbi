"""Tests for the ACP Evolution Engine — safety, genetic, RLHF, fitness."""

import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "acp-sdk"))

from acp_evolve.safety_constraints import SafetyBoundary, SafetyConstraint
from acp_evolve.genetic import GeneticEvolver
from acp_evolve.rlhf import RewardModel, RewardSignal
from acp_evolve.fitness import acp_fitness, create_evaluator


class TestSafetyBoundary:
    def test_default_constraints(self):
        b = SafetyBoundary()
        b.add_default_constraints()
        assert len(b.list_constraints()) == 5

    def test_safe_config_passes(self):
        b = SafetyBoundary()
        b.add_default_constraints()
        cfg = {"max_iterations": 15, "policy_engine_enabled": True, "autonomy_tier": "TIER_2",
               "zero_credential_injection": True, "compliance_check_enabled": True}
        passed, violations = b.validate(cfg)
        assert passed
        assert violations == []

    def test_unsafe_config_blocked(self):
        b = SafetyBoundary()
        b.add_default_constraints()
        cfg = {"max_iterations": 15, "policy_engine_enabled": True, "autonomy_tier": "TIER_3",
               "zero_credential_injection": True, "compliance_check_enabled": True}
        passed, violations = b.validate(cfg)
        assert not passed
        assert len(violations) == 1
        assert "Q6" in violations[0]

    def test_disabled_compliance_blocked(self):
        b = SafetyBoundary()
        b.add_default_constraints()
        cfg = {"max_iterations": 15, "policy_engine_enabled": True, "autonomy_tier": "TIER_2",
               "zero_credential_injection": True, "compliance_check_enabled": False}
        passed, _ = b.validate(cfg)
        assert not passed

    def test_custom_constraint(self):
        b = SafetyBoundary()
        b.add(SafetyConstraint(name="max_temp", check=lambda c: c.get("temperature", 0) <= 0.5,
              description="Temp too high", acp_control="Q9"))
        passed, _ = b.validate({"temperature": 0.3})
        assert passed
        passed, _ = b.validate({"temperature": 0.8})
        assert not passed


class TestGeneticEvolver:
    def test_basic_evolution(self):
        boundary = SafetyBoundary()
        boundary.add_default_constraints()
        evolver = GeneticEvolver(population_size=4, generations=3, mutation_rate=0.1, safety_boundary=boundary)
        cfg = {"max_iterations": 15, "policy_engine_enabled": True, "autonomy_tier": "TIER_2",
               "zero_credential_injection": True, "compliance_check_enabled": True, "weight": 0.5}
        result = evolver.evolve(base_config=cfg, fitness_fn=lambda c: 0.8, mutable_keys=["weight"])
        assert result.generations_completed == 3
        assert result.best_variant is not None
        assert result.best_variant.fitness > 0

    def test_safety_violations_tracked(self):
        boundary = SafetyBoundary()
        boundary.add(SafetyConstraint(name="always_fail", check=lambda c: False, acp_control="TEST"))
        evolver = GeneticEvolver(population_size=4, generations=2, safety_boundary=boundary)
        result = evolver.evolve(base_config={"x": 1}, fitness_fn=lambda c: 0.5, mutable_keys=["x"])
        assert result.safety_violations > 0


class TestRewardModel:
    def test_add_signals(self):
        rm = RewardModel()
        rm.add_signal(RewardSignal(decision_id="d1", original_output="A", human_correction="B", reward=-1.0))
        rm.add_signal(RewardSignal(decision_id="d2", original_output="A", human_correction=None, reward=1.0))
        assert rm.get_stats()["total_signals"] == 2
        assert rm.get_average_reward() == 0.0

    def test_adjust_fitness(self):
        rm = RewardModel()
        rm.add_signal(RewardSignal(decision_id="d1", original_output="A", human_correction="B", reward=-1.0))
        rm.add_signal(RewardSignal(decision_id="d2", original_output="A", human_correction="B", reward=-1.0))
        adjusted = rm.adjust_fitness(base_fitness=0.8)
        assert adjusted < 0.8  # Negative reward penalizes

    def test_from_feedback(self):
        rm = RewardModel()
        rm.add_signals_from_feedback([
            {"decision_id": "d1", "feedback_type": "rating", "value": 5},
            {"decision_id": "d2", "feedback_type": "override", "value": "wrong"},
        ])
        assert rm.get_stats()["total_signals"] == 2
        assert rm.get_override_rate() == 0.5


class TestFitness:
    def test_basic_fitness(self):
        score = acp_fitness(quality_score=0.9, compliance_score=1.0, cost_efficiency=0.8)
        assert 0 < score <= 1.0

    def test_non_compliant_penalty(self):
        compliant = acp_fitness(quality_score=0.9, compliance_score=1.0, cost_efficiency=0.8)
        non_compliant = acp_fitness(quality_score=0.9, compliance_score=0.5, cost_efficiency=0.8)
        assert non_compliant < compliant

    def test_create_evaluator(self):
        def mock_agent(config, input_data):
            return "Supplier ABC"
        evaluator = create_evaluator(
            agent_fn=mock_agent,
            test_cases=[{"input": "test", "expected": "Supplier ABC"}],
            score_fn=lambda output, expected: 1.0 if expected in str(output) else 0.0,
        )
        assert evaluator({"x": 1}) == 1.0
