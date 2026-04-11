"""Tests for Q1: Loop Guard control."""

import pytest

from acp.config import LoopGuardConfig
from acp.controls.loop_guard import (
    CircuitBreakerOpen,
    DeadManSwitchTriggered,
    LoopGuard,
    LoopViolation,
)


def test_iteration_limit():
    guard = LoopGuard(LoopGuardConfig(max_iterations=3, deadman_switch_steps=10))

    guard.check_iteration()  # 1
    guard.check_iteration()  # 2
    guard.check_iteration()  # 3

    with pytest.raises(LoopViolation, match="Iteration limit exceeded"):
        guard.check_iteration()  # 4 > 3


def test_token_budget():
    guard = LoopGuard(LoopGuardConfig(token_budget=1000))

    guard.add_tokens(500)
    guard.add_tokens(400)

    with pytest.raises(LoopViolation, match="Token budget exceeded"):
        guard.add_tokens(200)  # 1100 > 1000


def test_dead_man_switch():
    guard = LoopGuard(LoopGuardConfig(max_iterations=20, deadman_switch_steps=5))

    for _ in range(4):
        guard.check_iteration()

    with pytest.raises(DeadManSwitchTriggered, match="Dead-man switch"):
        guard.check_iteration()  # step 5


def test_circuit_breaker():
    guard = LoopGuard(LoopGuardConfig(max_tool_retries=3, circuit_breaker_enabled=True))

    guard.record_retry("sap_call")  # 1
    guard.record_retry("sap_call")  # 2

    with pytest.raises(CircuitBreakerOpen, match="Circuit breaker opened"):
        guard.record_retry("sap_call")  # 3 >= max

    assert not guard.is_tool_available("sap_call")
    assert guard.is_tool_available("other_tool")


def test_can_continue():
    guard = LoopGuard(LoopGuardConfig(max_iterations=3, token_budget=1000))

    guard.metrics.iteration_count = 2
    guard.metrics.tokens_used = 500
    assert guard.can_continue()

    guard.metrics.iteration_count = 3
    assert not guard.can_continue()


def test_metrics():
    guard = LoopGuard(LoopGuardConfig(max_iterations=10, token_budget=5000))
    guard.check_iteration()
    guard.add_tokens(1000)

    metrics = guard.get_metrics()
    assert metrics["iterations"] == 1
    assert metrics["tokens_used"] == 1000
    assert metrics["utilization_pct"] == 10.0
