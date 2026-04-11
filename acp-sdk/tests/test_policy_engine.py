"""Tests for Q2: Policy Engine control."""

import pytest

from acp.controls.policy_engine import Policy, PolicyEngine, PolicyViolation


def test_basic_policy_pass():
    engine = PolicyEngine()
    engine.add_policy(Policy(
        name="max_amount",
        check=lambda ctx: ctx.get("amount", 0) <= 1_000_000,
        deny_message="Amount {amount} exceeds 10L limit",
    ))

    results = engine.evaluate("create_po", {"amount": 500_000})
    assert all(r.allowed for r in results)


def test_basic_policy_violation():
    engine = PolicyEngine()
    engine.add_policy(Policy(
        name="max_amount",
        check=lambda ctx: ctx.get("amount", 0) <= 1_000_000,
        deny_message="Amount {amount} exceeds 10L limit",
        applies_to=["create_po"],
    ))

    with pytest.raises(PolicyViolation, match="max_amount"):
        engine.evaluate("create_po", {"amount": 2_000_000})


def test_policy_applies_to_filter():
    engine = PolicyEngine()
    engine.add_policy(Policy(
        name="po_limit",
        check=lambda ctx: ctx.get("amount", 0) <= 100_000,
        applies_to=["create_po"],
    ))

    # Should pass — policy doesn't apply to read_data
    results = engine.evaluate("read_data", {"amount": 999_999})
    assert all(r.allowed for r in results)

    # Should fail — policy applies to create_po
    with pytest.raises(PolicyViolation):
        engine.evaluate("create_po", {"amount": 200_000})


def test_multiple_policies():
    engine = PolicyEngine()
    engine.add_policy(Policy(
        name="credit_check",
        check=lambda ctx: ctx.get("amount", 0) <= ctx.get("credit_limit", 0),
        deny_message="Amount exceeds credit limit",
    ))
    engine.add_policy(Policy(
        name="compliance_check",
        check=lambda ctx: ctx.get("has_cpcb_cert", False),
        deny_message="Missing CPCB certification",
    ))

    with pytest.raises(PolicyViolation) as exc_info:
        engine.evaluate("create_po", {
            "amount": 200_000,
            "credit_limit": 100_000,
            "has_cpcb_cert": False,
        })

    assert len(exc_info.value.violations) == 2


def test_non_strict_mode():
    engine = PolicyEngine(enforce_strict=False)
    engine.add_policy(Policy(
        name="soft_check",
        check=lambda ctx: False,
        deny_message="Soft violation",
    ))

    results = engine.evaluate("any_tool", {})
    assert not results[0].allowed  # violation detected but not raised


def test_evaluation_log():
    engine = PolicyEngine()
    engine.add_policy(Policy(name="p1", check=lambda ctx: True))

    engine.evaluate("tool", {})
    log = engine.get_evaluation_log()
    assert len(log) == 1
    assert log[0]["policy"] == "p1"
    assert log[0]["allowed"] is True


def test_list_policies():
    engine = PolicyEngine()
    engine.add_policy(Policy(name="p1", check=lambda ctx: True, description="Policy 1"))
    engine.add_policy(Policy(name="p2", check=lambda ctx: True, description="Policy 2"))

    policies = engine.list_policies()
    assert len(policies) == 2
    assert policies[0]["name"] == "p1"
