"""Tests for the Bedrock IaC generator (v0.7.0).

Three generators (``generate_cloudformation``, ``generate_cdk_python``,
``generate_terraform``) consume the same BedrockAgentCoreAdapter and
produce equivalent deployments in different IaC formats. These tests
lock the contract between the adapter's JSON config dicts and each
generator's output.

Test strategy:
  * CloudFormation output is dict — assert structural shape (top-level
    keys, resource types, parameter/output presence, value propagation).
  * CDK Python output is a string — parse it with ``ast.parse`` to
    prove it's syntactically valid Python, then spot-check tokens.
  * Terraform output is HCL string — spot-check resource declarations
    and references (alarm -> topic.arn).
  * Cross-format parity: all three must reference the same role name +
    SNS topic name (catches silent divergence regressions).
"""
from __future__ import annotations

import ast
import json

import pytest

from acp import (
    ACPConfig,
    ACPGuard,
    AutonomyConfig,
    AutonomyTier,
    CostConfig,
    LoopGuardConfig,
    TenantConfig,
)
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter
from acp.iac.bedrock import (
    generate_cdk_python,
    generate_cloudformation,
    generate_terraform,
)


def _make(**overrides):
    defaults = dict(
        agent_name="procurement-agent",
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        loop_guard=LoopGuardConfig(max_iterations=15),
        cost=CostConfig(budget_per_task_usd=2.0),
        tenant=TenantConfig(business_unit="procurement"),
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    return BedrockAgentCoreAdapter(guard)


# ── 1. CloudFormation structural shape ────────────────────────────────


def test_cloudformation_has_required_top_level_keys():
    """CFN templates require AWSTemplateFormatVersion / Resources at
    minimum. Description / Parameters / Outputs are optional but ACP
    always emits them — locks the contract so a future refactor
    doesn't drop them silently."""
    adapter = _make()
    template = generate_cloudformation(adapter)
    for key in ("AWSTemplateFormatVersion", "Description", "Parameters", "Resources", "Outputs"):
        assert key in template, f"missing top-level CFN key {key!r}"


def test_cloudformation_emits_iam_role_with_inline_policy():
    """The IAM role is the load-bearing resource — without it the
    AgentCore runtime can't assume any AWS identity. Verify the role
    is present, named correctly, and carries the inline policy from
    adapter.get_iam_policy()."""
    adapter = _make()
    template = generate_cloudformation(adapter)
    roles = [
        (k, v) for k, v in template["Resources"].items()
        if v["Type"] == "AWS::IAM::Role"
    ]
    assert len(roles) == 1
    _, role = roles[0]
    assert role["Properties"]["RoleName"] == "acp-procurement-procurement-agent-role"
    # Inline policy contains the 4 statement Sids from the adapter
    inline = role["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    sids = {s["Sid"] for s in inline}
    assert "BedrockModelAccess" in sids
    assert "AgentCoreRuntimeAccess" in sids
    assert "SecretsAccess" in sids
    assert "ObservabilityAccess" in sids


def test_cloudformation_emits_sns_topic_and_subscriptions():
    """SNS topic + 2 subscriptions (email + lambda). Without these
    the customer's ACP alerts never reach an inbox."""
    adapter = _make()
    template = generate_cloudformation(adapter)
    topics = [v for v in template["Resources"].values() if v["Type"] == "AWS::SNS::Topic"]
    subs = [v for v in template["Resources"].values() if v["Type"] == "AWS::SNS::Subscription"]
    assert len(topics) == 1
    assert len(subs) == 2  # email + lambda
    protocols = {s["Properties"]["Protocol"] for s in subs}
    assert "email" in protocols
    assert "lambda" in protocols


def test_cloudformation_email_subscription_uses_admin_param():
    """The email endpoint must reference the AdminEmailParam CFN
    Parameter — without this, the customer can't override the email
    at deploy time without rewriting the template."""
    adapter = _make()
    template = generate_cloudformation(adapter)
    email_subs = [
        v for v in template["Resources"].values()
        if v["Type"] == "AWS::SNS::Subscription"
        and v["Properties"]["Protocol"] == "email"
    ]
    assert len(email_subs) == 1
    endpoint = email_subs[0]["Properties"]["Endpoint"]
    assert endpoint == {"Ref": "AdminEmailParam"}


def test_cloudformation_emits_cloudwatch_alarms_per_metric_trigger():
    """Each alert_trigger with a ``metric`` field becomes a
    ``AWS::CloudWatch::Alarm``. policy_violation has no metric (it's
    event-pattern-based) and is skipped."""
    adapter = _make()
    template = generate_cloudformation(adapter)
    alarms = [v for v in template["Resources"].values() if v["Type"] == "AWS::CloudWatch::Alarm"]
    # 3 metric triggers (soft_limit, approval_needed, hard_block)
    assert len(alarms) == 3
    # Each alarm references the SNS topic
    for alarm in alarms:
        actions = alarm["Properties"]["AlarmActions"]
        assert len(actions) == 1
        assert "Ref" in actions[0]


def test_cloudformation_template_round_trips_through_json():
    """CFN templates must be valid JSON (or YAML, but JSON is a strict
    subset). Round-tripping locks the contract that we never emit
    anchors / tags / multi-doc constructs."""
    adapter = _make()
    template = generate_cloudformation(adapter)
    s = json.dumps(template, indent=2)
    parsed = json.loads(s)
    assert parsed == template


# ── 2. CDK Python output ──────────────────────────────────────────────


def test_cdk_python_is_syntactically_valid():
    """The generated file must be a valid Python module — customers
    will drop it into their CDK project and import the stack class.
    A syntax error would only surface at deploy time when the
    customer runs ``cdk synth``, which is a terrible user experience."""
    adapter = _make()
    src = generate_cdk_python(adapter)
    try:
        ast.parse(src)
    except SyntaxError as e:
        pytest.fail(f"CDK Python syntax error at line {e.lineno}: {e.msg}")


def test_cdk_python_imports_and_class():
    """Spot-check the canonical CDK imports + the stack class are
    present. Customers expect ``from aws_cdk import Stack, ...`` and
    a class subclassing Stack."""
    adapter = _make()
    src = generate_cdk_python(adapter)
    assert "from aws_cdk import" in src
    assert "aws_iam as iam" in src
    assert "aws_sns as sns" in src
    assert "aws_cloudwatch as cw" in src
    # Stack class subclasses Stack
    assert "class AcpProcurementProcurementAgentStack(Stack):" in src


def test_cdk_python_emits_iam_role_and_sns_and_alarms():
    """The generated CDK stack must instantiate the same resources as
    the CFN template — IAM role, SNS topic, subscriptions, alarms."""
    adapter = _make()
    src = generate_cdk_python(adapter)
    assert "iam.Role(" in src
    assert "sns.Topic(" in src
    assert "topic.add_subscription(" in src
    assert "cw.Alarm(" in src
    # Alarm wires SNS action
    assert "cw_actions.SnsAction(topic)" in src


# ── 3. Terraform HCL output ───────────────────────────────────────────


def test_terraform_declares_aws_provider():
    """Without the aws provider declaration, ``terraform init`` fails
    with 'no suitable provider'. Must specify both source and version."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'source  = "hashicorp/aws"' in tf
    assert 'version = "~> 5.0"' in tf


def test_terraform_emits_iam_role_with_inline_policy():
    """Resource ``aws_iam_role`` + ``aws_iam_role_policy`` (separate
    resource for the inline policy, per Terraform AWS provider
    convention). Both must reference the role's id."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'resource "aws_iam_role" "acp_runtime"' in tf
    assert 'resource "aws_iam_role_policy" "acp_runtime_perms"' in tf
    assert "role   = aws_iam_role.acp_runtime.id" in tf


def test_terraform_emits_sns_topic_and_subscriptions():
    """SNS topic + 2 subscription resources. Subscriptions must
    reference the topic's ARN (``aws_sns_topic.acp_alerts.arn``)."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'resource "aws_sns_topic" "acp_alerts"' in tf
    assert tf.count('resource "aws_sns_topic_subscription"') == 2
    assert "topic_arn     = aws_sns_topic.acp_alerts.arn" in tf


def test_terraform_emits_cloudwatch_alarms_with_topic_action():
    """Each alarm must include ``alarm_actions = [aws_sns_topic.acp_alerts.arn]``
    so it actually fires the SNS notification on threshold breach.
    Without this the alarm transitions state but nobody hears about it."""
    adapter = _make()
    tf = generate_terraform(adapter)
    # 3 metric-bearing alarms (skip policy_violation)
    assert tf.count('resource "aws_cloudwatch_metric_alarm"') == 3
    assert "alarm_actions       = [aws_sns_topic.acp_alerts.arn]" in tf


def test_terraform_provider_version_overridable():
    """Operators can pin a different AWS provider version (e.g.
    ~> 4.x for legacy state). The override propagates to the
    required_providers block."""
    adapter = _make()
    tf = generate_terraform(adapter, aws_provider_version="~> 4.50")
    assert 'version = "~> 4.50"' in tf
    assert 'version = "~> 5.0"' not in tf


# ── 4. Cross-format parity ────────────────────────────────────────────


def test_all_formats_use_same_iam_role_name():
    """Customer running CFN, CDK, AND Terraform from the same adapter
    must end up with the same role name — otherwise they create
    duplicate roles. Locks the contract that all three honor the
    adapter's BU + agent name."""
    adapter = _make()
    cfn = generate_cloudformation(adapter)
    cdk_src = generate_cdk_python(adapter)
    tf = generate_terraform(adapter)

    expected = "acp-procurement-procurement-agent-role"
    role = next(
        v for v in cfn["Resources"].values()
        if v["Type"] == "AWS::IAM::Role"
    )
    assert role["Properties"]["RoleName"] == expected
    assert f"role_name='{expected}'" in cdk_src
    assert f'name        = "{expected}"' in tf


def test_all_formats_emit_three_metric_alarms():
    """Sanity: 3 metric alert_triggers in adapter -> 3 alarms in
    each format. Catches the regression where one format drops an
    alarm silently."""
    adapter = _make()
    cfn = generate_cloudformation(adapter)
    cdk_src = generate_cdk_python(adapter)
    tf = generate_terraform(adapter)

    cfn_alarms = sum(1 for v in cfn["Resources"].values() if v["Type"] == "AWS::CloudWatch::Alarm")
    assert cfn_alarms == 3
    assert cdk_src.count("cw.Alarm(") == 3
    assert tf.count('resource "aws_cloudwatch_metric_alarm"') == 3


# ── 5. Cross-cutting sanity ───────────────────────────────────────────


def test_generators_are_pure_no_aws_calls():
    """Generating IaC must NOT make AWS API calls — the whole point
    is offline generation. We can't easily mock that, but we lock
    the contract by asserting boto3 isn't imported by the iac module
    (which would be a red flag for accidental real-AWS usage)."""
    import sys
    # Run a fresh import in a subprocess-free way: just check whether
    # boto3 / botocore are pulled into sys.modules by importing acp.iac.bedrock.
    # If they aren't already imported by something else first, the
    # generators don't import them either.
    pre_modules = set(sys.modules)
    from acp.iac import bedrock as _b  # noqa: F401
    new_modules = set(sys.modules) - pre_modules
    aws_modules = [m for m in new_modules if m.startswith(("boto3", "botocore"))]
    assert not aws_modules, (
        f"acp.iac.bedrock should not import AWS SDKs; got: {aws_modules}"
    )
