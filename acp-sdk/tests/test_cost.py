"""Tests for Q11: Cost Gate control."""

import pytest

from acp.config import CostConfig
from acp.controls.cost import BudgetApprovalRequired, BudgetExceeded, CostGate


def test_basic_cost_tracking():
    gate = CostGate(CostConfig(budget_per_task_usd=1.0))

    gate.record_cost(0.05, tool_name="sap_query")
    gate.record_cost(0.10, tool_name="llm_call", model="claude-sonnet")

    assert gate.metrics.total_cost_usd == pytest.approx(0.15)
    assert gate.metrics.call_count == 2
    assert gate.metrics.cost_per_tool["sap_query"] == pytest.approx(0.05)
    assert gate.metrics.cost_per_model["claude-sonnet"] == pytest.approx(0.10)


def test_budget_exceeded():
    gate = CostGate(CostConfig(budget_per_task_usd=0.10, budget_mode="hard_limit"))

    gate.record_cost(0.05)
    gate.record_cost(0.04)

    with pytest.raises(BudgetExceeded, match="Budget exceeded"):
        gate.record_cost(0.02)  # 0.11 > 0.10


def test_budget_approval_required():
    gate = CostGate(CostConfig(budget_per_task_usd=0.10, budget_mode="approval_required"))

    gate.record_cost(0.05)
    gate.record_cost(0.04)

    with pytest.raises(BudgetApprovalRequired, match="approval required"):
        gate.record_cost(0.02)  # 0.11 > 0.10


def test_can_continue():
    gate = CostGate(CostConfig(budget_per_task_usd=0.10))

    gate.metrics.total_cost_usd = 0.09
    assert gate.can_continue()

    gate.metrics.total_cost_usd = 0.10
    assert not gate.can_continue()


def test_no_budget_limit():
    gate = CostGate(CostConfig())  # no budget set

    gate.record_cost(100.0)
    assert gate.can_continue()  # no limit to hit


def test_model_routing():
    gate = CostGate(CostConfig(
        budget_per_task_usd=1.0,
        enable_model_routing=True,
        fallback_model="claude-haiku",
    ))

    assert gate.select_model("simple") is None  # no cost pressure yet

    gate.metrics.total_cost_usd = 0.80  # 80% utilization
    assert gate.select_model("simple") == "claude-haiku"  # route to cheap model
    assert gate.select_model("complex") is None  # complex stays on default


def test_alert_thresholds():
    gate = CostGate(CostConfig(
        budget_per_task_usd=1.0,
        alert_thresholds=[0.50, 0.75, 0.90],
    ))

    gate.record_cost(0.49)
    assert len(gate.metrics.alerts_fired) == 0

    gate.record_cost(0.02)  # 0.51 → 51%
    assert 0.50 in gate.metrics.alerts_fired

    gate.record_cost(0.25)  # 0.76 → 76%
    assert 0.75 in gate.metrics.alerts_fired


def test_metrics():
    gate = CostGate(CostConfig(budget_per_task_usd=1.0))
    gate.record_cost(0.25, tool_name="t1", model="m1")
    gate.record_cost(0.15, tool_name="t2", model="m1")

    metrics = gate.get_metrics()
    assert metrics["total_cost_usd"] == pytest.approx(0.40)
    assert metrics["budget_usd"] == 1.0
    assert metrics["utilization_pct"] == pytest.approx(40.0)
    assert metrics["call_count"] == 2
    assert metrics["avg_cost_per_call"] == pytest.approx(0.20)
