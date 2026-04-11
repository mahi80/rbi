"""Tests for ACPConfig — central configuration."""

from acp import (
    ACPConfig,
    AutonomyConfig,
    AutonomyTier,
    CostConfig,
    DataClassification,
    DeterminismMode,
    LoopGuardConfig,
    RiskRating,
    TenantConfig,
)


def test_default_config():
    config = ACPConfig()
    assert config.agent_name == "unnamed-agent"
    assert config.loop_guard.max_iterations == 15
    assert config.loop_guard.token_budget == 50_000
    assert config.cost.budget_per_task_usd is None
    assert config.autonomy.default_tier == AutonomyTier.TIER_1
    assert config.tenant.business_unit == "default"
    assert config.risk_rating == RiskRating.HIGH


def test_custom_config():
    config = ACPConfig(
        agent_name="procurement-agent",
        agent_version="1.2.0",
        loop_guard=LoopGuardConfig(max_iterations=10, token_budget=30_000),
        cost=CostConfig(budget_per_task_usd=1.0, enable_model_routing=True),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        tenant=TenantConfig(business_unit="hindalco"),
        risk_rating=RiskRating.CRITICAL,
    )
    assert config.agent_name == "procurement-agent"
    assert config.loop_guard.max_iterations == 10
    assert config.cost.budget_per_task_usd == 1.0
    assert config.cost.enable_model_routing is True
    assert config.autonomy.default_tier == AutonomyTier.TIER_2
    assert config.tenant.business_unit == "hindalco"


def test_enums():
    assert AutonomyTier.TIER_1.value == "TIER_1"
    assert DeterminismMode.RULES.value == "rules"
    assert DataClassification.RESTRICTED.value == "RESTRICTED"
    assert RiskRating.CRITICAL.value == "CRITICAL"


def test_config_serialization():
    config = ACPConfig(agent_name="test-agent")
    data = config.model_dump()
    assert data["agent_name"] == "test-agent"
    assert data["loop_guard"]["max_iterations"] == 15

    restored = ACPConfig(**data)
    assert restored.agent_name == "test-agent"
    assert restored.loop_guard.max_iterations == 15


def test_all_24_controls_present():
    config = ACPConfig()
    controls = [
        "loop_guard", "policy_engine", "versioning", "tracing", "saga",
        "autonomy", "quality", "security", "determinism", "drift",
        "cost", "feedback", "compliance", "fairness", "explainability",
        "dependency", "experiment", "tenant", "consent", "agent_auth",
        "disaster_recovery", "sla", "redteam", "orchestration",
    ]
    for control in controls:
        assert hasattr(config, control), f"Missing control: {control}"
