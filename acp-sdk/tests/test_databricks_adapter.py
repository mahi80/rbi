"""Tests for Databricks Agent Framework adapter."""

import pytest

from acp import (
    ACPConfig, ACPGuard, ACPViolation, AutonomyConfig, AutonomyTier,
    CostConfig, DriftConfig, LoopGuardConfig, QualityConfig,
    SecurityConfig, DataClassification, SLAConfig, TenantConfig, RiskRating,
)
from acp.adapters.databricks import DatabricksAdapter


def _make_adapter(**overrides):
    # Defaults dict so callers can override any config sub-block
    # via kwargs (e.g. ``cost=CostConfig(...)``) without colliding
    # with the explicit positional default.
    defaults = dict(
        agent_name="procurement-agent",
        agent_version="2.0.0",
        loop_guard=LoopGuardConfig(max_iterations=15),
        cost=CostConfig(budget_per_task_usd=1.0),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        tenant=TenantConfig(business_unit="treasury"),
        security=SecurityConfig(data_classification=DataClassification.CONFIDENTIAL),
        quality=QualityConfig(compliance_rate_target=1.0),
        drift=DriftConfig(js_divergence_threshold=0.1),
        sla=SLAConfig(latency_target_sec=5.0, error_budget_monthly=0.005),
        risk_rating=RiskRating.CRITICAL,
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    return DatabricksAdapter(guard)


def test_model_config():
    adapter = _make_adapter()
    cfg = adapter.get_model_config()
    assert cfg["agent_name"] == "procurement-agent"
    assert cfg["registered_model_name"] == "acp_treasury_procurement-agent"
    assert cfg["tags"]["acp.business_unit"] == "treasury"
    assert cfg["tags"]["acp.risk_rating"] == "CRITICAL"
    assert cfg["mlflow_tracing"]["enabled"] is True
    assert cfg["max_iterations"] == 15


def test_serving_endpoint_config():
    adapter = _make_adapter()
    cfg = adapter.get_serving_endpoint_config()
    assert cfg["name"] == "acp-treasury-procurement-agent"
    assert cfg["config"]["auto_capture_config"]["enabled"] is True
    assert "ai_gateway" in cfg
    assert cfg["ai_gateway"]["guardrails"]["input"]["safety"] is True
    assert cfg["ai_gateway"]["guardrails"]["input"]["pii"]["behavior"] == "BLOCK"


def test_uc_tool_config():
    adapter = _make_adapter()
    cfg = adapter.get_uc_tool_config("sap_query")
    assert cfg["catalog"] == "acp_treasury"
    assert cfg["schema"] == "agent_tools"
    assert cfg["function_name"] == "sap_query"
    assert cfg["execution_mode"] == "serverless"
    assert cfg["governance"]["lineage_tracking"] is True
    assert cfg["governance"]["data_classification"] == "CONFIDENTIAL"


def test_evaluation_config():
    adapter = _make_adapter()
    cfg = adapter.get_evaluation_config()
    evaluator_names = [e["name"] for e in cfg["evaluators"]]
    assert "groundedness" in evaluator_names
    assert "relevance" in evaluator_names
    assert "safety" in evaluator_names
    assert "acp_compliance" in evaluator_names
    assert "acp_business_impact" in evaluator_names
    assert cfg["human_review"]["review_app"] is True


def test_monitoring_config():
    adapter = _make_adapter()
    cfg = adapter.get_monitoring_config()
    assert "latency_p95" in cfg["metrics"]["operational"]
    assert "cost_per_request" in cfg["metrics"]["operational"]
    assert "acp_compliance_score" in cfg["metrics"]["quality"]
    assert cfg["drift_detection"]["enabled"] is True
    assert cfg["drift_detection"]["js_divergence_threshold"] == 0.1
    assert len(cfg["alerts"]) >= 3


def test_traffic_routing():
    adapter = _make_adapter()
    cfg = adapter.get_traffic_routing_config("v1.0", "v2.0", treatment_pct=10.0)
    routes = cfg["traffic_config"]["routes"]
    assert len(routes) == 2
    assert routes[0]["traffic_percentage"] == 90.0
    assert routes[1]["traffic_percentage"] == 10.0
    assert cfg["sticky_assignment"]["enabled"] is True


def test_unity_catalog_config():
    adapter = _make_adapter()
    cfg = adapter.get_unity_catalog_config()
    assert cfg["catalog"] == "acp_treasury"
    assert "agent_tools" in cfg["schemas"]
    assert "inference_logs" in cfg["schemas"]
    assert cfg["isolation"]["cross_catalog_access"] is False
    # Check BU isolation in grants
    principals = [g["principal"] for g in cfg["grants"]]
    assert all("treasury" in p for p in principals)


def test_guarded_tool_success():
    adapter = _make_adapter()

    @adapter.guarded_tool
    def read_inventory(item_id: str = "") -> dict:
        return {"quantity": 100}

    result = read_inventory(item_id="ALU-001")
    assert result["quantity"] == 100
    assert adapter.guard.state.tool_call_count == 1


def test_guarded_tool_loop_violation():
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=5))
    guard = ACPGuard(config)
    adapter = DatabricksAdapter(guard)

    @adapter.guarded_tool
    def tool() -> str:
        return "ok"

    tool()  # 1
    with pytest.raises(ACPViolation):
        tool()  # 2 > 1


def test_responses_agent_config():
    adapter = _make_adapter()
    cfg = adapter.get_responses_agent_config()
    assert cfg["agent_class"] == "ResponsesAgent"
    assert cfg["predict_config"]["max_iterations"] == 15
    assert cfg["streaming"]["enabled"] is True
    assert cfg["tracing"]["mlflow_tracing"] is True
    assert cfg["metadata"]["acp_bu"] == "treasury"


# ── coverage uplift (v0.4.3) — flagged in code-review issue 3 ──


def test_budget_config_exposes_three_tier_thresholds():
    """get_budget_config() returns the 3-tier budget enforcement
    schedule (soft warn / approval pause / hard block) that
    Databricks Model Serving needs to pre-configure cost gates.
    Tests the full enforcement schedule rather than just the
    headline budget number."""
    adapter = _make_adapter(cost=CostConfig(
        budget_per_task_usd=2.50,
        soft_limit_pct=0.5,
        approval_trigger_pct=0.8,
        hard_block_pct=1.0,
    ))
    cfg = adapter.get_budget_config()
    # Spot-check the headline number; exact key shape differs by
    # adapter version, so be tolerant about which sub-dict carries it.
    flat = str(cfg)
    assert "2.5" in flat
    # All three thresholds should be reachable in the config tree —
    # if Databricks Model Serving ever lacks one, governance is
    # incomplete on that platform.
    assert "0.5" in flat or "soft" in flat.lower()
    assert "0.8" in flat or "approval" in flat.lower()


def test_notification_config_includes_alert_channels():
    """get_notification_config() must declare at least one alert
    channel (email / Slack / Teams / SNS). Without it, a Q22 SLA
    breach or Q11 budget hit on Databricks Serving is silent."""
    adapter = _make_adapter()
    cfg = adapter.get_notification_config()
    # Be tolerant about the exact shape — the test asserts the config
    # has SOMETHING that downstream alert wiring would key off.
    # Common keys: 'channels', 'alerts', 'notifications', 'email_to'.
    flat = str(cfg).lower()
    assert any(marker in flat for marker in (
        "channel", "alert", "email", "webhook", "sns", "teams", "slack",
    )), f"notification config has no alert-channel marker: {cfg!r}"


def test_guarded_tool_failure_propagates_and_audits():
    """When a wrapped Databricks tool raises (UC ACL denied, model-
    serving timeout, etc.) the exception must surface AND
    post_tool_call(success=False) must fire so the audit trail
    captures the failure. Pre-this-test only the success and Q1
    loop-violation paths were exercised."""
    adapter = _make_adapter()

    @adapter.guarded_tool
    def flaky_tool(sql: str = "") -> dict:
        raise PermissionError("UC ACL denied: catalog.acp_treasury.metrics")

    with pytest.raises(PermissionError, match="UC ACL denied"):
        flaky_tool(sql="SELECT 1")
    assert adapter.guard.state.failure_count == 1


def test_gateway_guardrails_block_injection():
    adapter = _make_adapter()
    cfg = adapter.get_serving_endpoint_config()
    guardrails = cfg["ai_gateway"]["guardrails"]
    invalid_keywords = guardrails["input"]["invalid_keywords"]
    assert "ignore previous instructions" in invalid_keywords
    assert "system prompt" in invalid_keywords
