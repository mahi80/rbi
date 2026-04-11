# ACP Evolution Engine

Agents don't just follow rules — they get better over time. The evolution engine combines three approaches: DSPy programmatic optimization, evolveRL genetic algorithms, and RLHF from human feedback.

## Architecture

```
Human Override ──→ Feedback Captured ──→ Reward Model ──→ Fitness Adjusted
     (Q7)               (Q12)              (RLHF)          (evolveRL)
                                                               │
                                                               ▼
                                                    Genetic Algorithm
                                                    (population × generations)
                                                               │
                                                               ▼
                                                    Safety Boundary Check
                                                    (cannot bypass Q2, Q6, Q8, Q13)
                                                               │
                                                               ▼
                                                    Red Team (Rogue)
                                                    (CVSS < 7.0 to promote)
                                                               │
                                                               ▼
                                                    Promoted to Production
```

## Safety Constraints

Evolution has hard boundaries that CANNOT be crossed:

```python
from acp_evolve.safety_constraints import SafetyBoundary, SafetyConstraint

boundary = SafetyBoundary()
boundary.add_default_constraints()
# Adds:
#   - Loop guard must be active (Q1)
#   - Business rules must stay in code (Q2)
#   - Cannot grant TIER_3 autonomous access (Q6)
#   - Credential injection protection must stay on (Q8)
#   - Compliance checks cannot be disabled (Q13)

# Add custom constraints
boundary.add(SafetyConstraint(
    name="max_po_amount",
    check=lambda c: c.get("max_po_amount", 0) <= 1_000_000,
    description="PO amount limit cannot be raised above 10L by evolution",
    acp_control="Q2",
))

# Validate any evolved config
passed, violations = boundary.validate(evolved_config)
```

## Genetic Algorithm (evolveRL-inspired)

```python
from acp_evolve.genetic import GeneticEvolver
from acp_evolve.safety_constraints import SafetyBoundary

boundary = SafetyBoundary()
boundary.add_default_constraints()

evolver = GeneticEvolver(
    population_size=10,    # 10 agent variants per generation
    generations=20,        # 20 generations
    mutation_rate=0.1,     # 10% mutation probability
    elite_ratio=0.2,       # Keep top 20% each generation
    safety_boundary=boundary,
)

# Define base config and fitness function
base_config = {
    "temperature": 0.0,
    "max_iterations": 15,
    "policy_engine_enabled": True,
    "zero_credential_injection": True,
    "autonomy_tier": "TIER_2",
}

def evaluate_agent(config):
    """Run agent with this config and return quality score."""
    agent = create_agent(config)
    results = run_test_suite(agent)
    return results.accuracy * 0.6 + results.compliance * 0.4

result = evolver.evolve(
    base_config=base_config,
    fitness_fn=evaluate_agent,
    mutable_keys=["temperature"],  # Only evolve safe parameters
)

print(f"Best fitness: {result.best_variant.fitness}")
print(f"Generations: {result.generations_completed}")
print(f"Safety violations: {result.safety_violations}")
```

## RLHF — Learning from Human Feedback

```python
from acp_evolve.rlhf import RewardModel, RewardSignal

model = RewardModel()

# Feed human feedback from Q12 collector
model.add_signals_from_feedback(feedback_collector.export_for_training())

# Or add signals directly
model.add_signal(RewardSignal(
    decision_id="d1",
    original_output="Recommend Supplier DEF",
    human_correction="Supplier ABC is preferred for this category",
    reward=-1.0,  # Negative = override
))

# Adjust fitness based on accumulated feedback
adjusted = model.adjust_fitness(base_fitness=0.85)
# If override rate is high, fitness gets penalized

stats = model.get_stats()
# {"total_signals": 50, "average_reward": -0.3, "override_rate": 0.4}
```

## ACP-Aware Fitness Functions

```python
from acp_evolve.fitness import acp_fitness, create_evaluator

# Combine quality + compliance + cost into single fitness score
score = acp_fitness(
    quality_score=0.88,
    compliance_score=1.0,    # Must be 1.0 for regulated tasks
    cost_efficiency=0.75,
    weights={"quality": 0.5, "compliance": 0.3, "cost": 0.2},
)

# Create evaluator from test cases
evaluator = create_evaluator(
    agent_fn=run_agent,
    test_cases=[
        {"input": "PR-1234 for aluminium", "expected": "Supplier ABC"},
        {"input": "PR-5678 for copper", "expected": "Supplier XYZ"},
    ],
    score_fn=lambda output, expected: 1.0 if expected in str(output) else 0.0,
)

fitness = evaluator(agent_config)
```
