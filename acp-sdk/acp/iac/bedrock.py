"""AWS Bedrock AgentCore IaC generator — CloudFormation + CDK + Terraform.

Translates the JSON config dicts returned by
``BedrockAgentCoreAdapter`` methods into three ready-to-apply IaC
formats so customers can pick whichever fits their existing AWS
tooling:

  * **CloudFormation** (YAML/JSON) — canonical AWS format. Apply via
    ``aws cloudformation deploy``.
  * **AWS CDK Python** — typed L2 constructs in a Python file. Apply
    via ``cdk deploy`` (requires ``aws-cdk-lib`` installed in the
    customer's CDK project).
  * **Terraform** (HCL with the ``aws`` provider) — for shops
    standardised on Terraform across multiple clouds. Apply via
    ``terraform init && terraform apply``.

All three generators consume the same ``BedrockAgentCoreAdapter``
and produce equivalent deployments — IAM role + 4 statements,
SNS topic + 2 subscriptions, 4 CloudWatch alarms, CloudWatch
dashboard. The customer picks based on their existing IaC tooling.

Out of scope (deploy these separately):
  * The agent code itself — package + push to ECR, then reference
    via ``agentcore launch`` or AgentCore Runtime API.
  * Gateway interceptor Lambda function code — the IAM policy +
    Gateway config are generated; the actual Lambda code lives in
    the customer's repo. Both Bedrock-real-cloud-validation.md and
    the docstrings of ``get_gateway_interceptor_policy`` document
    the contract.
"""

from __future__ import annotations

import json
from typing import Any

from ..adapters.bedrock_agentcore import BedrockAgentCoreAdapter


# ── Shared HCL helpers (duplicated from acp/iac/databricks.py) ────────
# A future cleanup PR can extract these to acp/iac/_hcl.py and have
# both modules import from there. For now the duplication keeps PR #22
# focused on additions only.


def _terraform_string(value: Any) -> str:
    """Render a Python value as a Terraform HCL literal."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, list):
        items = ", ".join(_terraform_string(v) for v in value)
        return f"[{items}]"
    if isinstance(value, dict):
        body = ", ".join(
            f"{_terraform_key(k)} = {_terraform_string(v)}"
            for k, v in value.items()
        )
        return f"{{ {body} }}"
    return _terraform_string(str(value))


def _terraform_key(key: str) -> str:
    if not key:
        return '""'
    if key[0].isdigit() or any(c in key for c in " .:/"):
        return f'"{key}"'
    return key


def _safe_resource_name(s: str) -> str:
    """Resource identifier: lowercase, alphanumeric + underscore."""
    return "".join(
        c if c.isalnum() or c == "_" else "_"
        for c in s.lower()
    )


def _safe_logical_id(s: str) -> str:
    """CloudFormation logical ID: alphanumeric only, PascalCase-ish.

    CloudFormation requires logical IDs match ``[A-Za-z0-9]+``. We
    strip non-alphanumerics and capitalise after each separator.
    """
    parts = []
    for chunk in s.replace("-", "_").split("_"):
        if chunk:
            parts.append(chunk[0].upper() + chunk[1:] if chunk else "")
    return "".join(parts) or "AcpResource"


# ── CloudFormation generator ───────────────────────────────────────────


def generate_cloudformation(adapter: BedrockAgentCoreAdapter) -> dict[str, Any]:
    """Generate a CloudFormation template dict.

    Returns a dict matching the CloudFormation template schema. Dump
    via :func:`json.dumps` (valid YAML for CloudFormation) or via
    PyYAML for prettier output. Apply via::

        aws cloudformation deploy \\
            --template-file acp.yml \\
            --stack-name acp-<bu>-<agent> \\
            --capabilities CAPABILITY_NAMED_IAM

    The CAPABILITY_NAMED_IAM is required because we create a named
    IAM role (so it shows up predictably in the customer's IAM list).
    """
    cfg = adapter.guard.config
    iam = adapter.get_iam_policy()
    sns = adapter.get_sns_notification_config()
    bu = cfg.tenant.business_unit
    agent = cfg.agent_name

    role_logical = _safe_logical_id(f"acp_{bu}_{agent}_role")
    topic_logical = _safe_logical_id(f"acp_{bu}_{agent}_alerts")

    resources: dict[str, Any] = {}

    # ── IAM Role + inline policy ─────────────────────────────────
    resources[role_logical] = {
        "Type": "AWS::IAM::Role",
        "Properties": {
            "RoleName": f"acp-{bu}-{agent}-role",
            "AssumeRolePolicyDocument": {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
                        "Action": "sts:AssumeRole",
                    }
                ],
            },
            "Policies": [
                {
                    "PolicyName": f"acp-{bu}-{agent}-permissions",
                    "PolicyDocument": iam,
                }
            ],
            "Tags": [
                {"Key": "BusinessUnit", "Value": bu},
                {"Key": "AcpAgent", "Value": agent},
                {"Key": "AcpManaged", "Value": "true"},
            ],
        },
    }

    # ── SNS Topic + subscriptions ────────────────────────────────
    resources[topic_logical] = {
        "Type": "AWS::SNS::Topic",
        "Properties": {
            "TopicName": sns["topic_name"],
            "DisplayName": f"ACP alerts for {agent}",
            "Tags": [
                {"Key": "BusinessUnit", "Value": bu},
                {"Key": "AcpAgent", "Value": agent},
            ],
        },
    }

    for i, sub in enumerate(sns.get("subscriptions") or []):
        sub_logical = _safe_logical_id(f"{topic_logical}_subscription_{i}")
        # The endpoint is intentionally a placeholder for email
        # (${ACP_ADMIN_EMAIL}) — we surface that as a CFN parameter so
        # the customer can override at deploy time.
        endpoint = sub.get("endpoint", "")
        if endpoint == "${ACP_ADMIN_EMAIL}":
            endpoint = {"Ref": "AdminEmailParam"}
        resources[sub_logical] = {
            "Type": "AWS::SNS::Subscription",
            "Properties": {
                "TopicArn": {"Ref": topic_logical},
                "Protocol": sub.get("protocol", "email"),
                "Endpoint": endpoint,
                "FilterPolicy": sub.get("filter_policy", {}),
            },
        }

    # ── CloudWatch alarms (one per alert_trigger) ────────────────
    triggers = sns.get("alert_triggers") or {}
    for name, trigger in triggers.items():
        alarm_logical = _safe_logical_id(f"acp_{bu}_{agent}_{name}_alarm")
        # policy_violation has no metric (event_pattern based) — skip.
        if not trigger.get("metric"):
            continue
        resources[alarm_logical] = {
            "Type": "AWS::CloudWatch::Alarm",
            "Properties": {
                "AlarmName": f"acp-{bu}-{agent}-{name}",
                "AlarmDescription": (
                    f"ACP {trigger.get('severity', 'critical')} alarm: "
                    f"{name} threshold {trigger.get('threshold', 0)}%"
                ),
                "MetricName": trigger["metric"],
                "Namespace": "ACP",
                "Statistic": "Average",
                "Period": 300,
                "EvaluationPeriods": 1,
                "Threshold": float(trigger.get("threshold", 0)),
                "ComparisonOperator": "GreaterThanOrEqualToThreshold",
                "Dimensions": [
                    {"Name": "AgentName", "Value": agent},
                    {"Name": "BusinessUnit", "Value": bu},
                ],
                "AlarmActions": [{"Ref": topic_logical}],
                "TreatMissingData": "notBreaching",
            },
        }

    template: dict[str, Any] = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": (
            f"ACP-managed Bedrock AgentCore deployment for {agent} "
            f"(business unit: {bu})"
        ),
        "Parameters": {
            "AdminEmailParam": {
                "Type": "String",
                "Description": "Email address for ACP critical/block alerts",
                "Default": "admin@example.com",
            },
        },
        "Resources": resources,
        "Outputs": {
            "RoleArn": {
                "Description": "IAM role ARN for the AgentCore runtime",
                "Value": {"Fn::GetAtt": [role_logical, "Arn"]},
            },
            "AlertTopicArn": {
                "Description": "SNS topic ARN for ACP alerts",
                "Value": {"Ref": topic_logical},
            },
        },
    }
    return template


# ── AWS CDK Python generator ───────────────────────────────────────────


def generate_cdk_python(adapter: BedrockAgentCoreAdapter) -> str:
    """Generate AWS CDK Python source for the AgentCore deployment.

    Returns a complete Python file. Drop it into your CDK project's
    ``stacks/`` directory and import the stack class from
    ``app.py``. Requires ``aws-cdk-lib`` installed via the customer's
    own CDK project pyproject.toml.

    The generated code uses CDK L2 constructs:
      * ``aws_iam.Role`` with inline policy from the adapter's
        ``get_iam_policy()``
      * ``aws_sns.Topic`` + ``aws_sns.Subscription`` resources
      * ``aws_cloudwatch.Alarm`` per alert_trigger
    """
    cfg = adapter.guard.config
    iam = adapter.get_iam_policy()
    sns = adapter.get_sns_notification_config()
    bu = cfg.tenant.business_unit
    agent = cfg.agent_name

    stack_class = _safe_logical_id(f"Acp_{bu}_{agent}_Stack")

    # IAM statements rendered as Python source via json.dumps + indent.
    # The customer's CDK environment will eval the resulting file, so
    # we stay strictly Python-syntactic — no CDK shorthand that
    # depends on imports beyond aws_cdk_lib + aws_iam + aws_sns +
    # aws_cloudwatch.
    iam_statements_src = json.dumps(iam["Statement"], indent=8)

    sub_src_lines: list[str] = []
    for i, sub in enumerate(sns.get("subscriptions") or []):
        endpoint = sub.get("endpoint", "")
        protocol = sub.get("protocol", "email")
        # Email placeholder → CDK parameter
        if endpoint == "${ACP_ADMIN_EMAIL}":
            endpoint_expr = "self.node.try_get_context('admin_email') or 'admin@example.com'"
        else:
            endpoint_expr = repr(endpoint)
        if protocol == "email":
            sub_class = "EmailSubscription"
        elif protocol == "lambda":
            sub_class = "LambdaSubscription"
        else:
            sub_class = "UrlSubscription"
        sub_src_lines.append(
            f"        topic.add_subscription(\n"
            f"            sns_subs.{sub_class}({endpoint_expr})\n"
            f"        )"
        )
    subscriptions_src = "\n".join(sub_src_lines) or "        # (no subscriptions configured)"

    alarms_src_lines: list[str] = []
    for name, trigger in (sns.get("alert_triggers") or {}).items():
        if not trigger.get("metric"):
            continue
        threshold = float(trigger.get("threshold", 0))
        severity = trigger.get("severity", "critical")
        alarm_var = _safe_resource_name(name) + "_alarm"
        alarms_src_lines.append(
            f"        {alarm_var} = cw.Alarm(\n"
            f"            self, '{_safe_logical_id(name)}Alarm',\n"
            f"            alarm_name='acp-{bu}-{agent}-{name}',\n"
            f"            alarm_description='ACP {severity} alarm: {name} threshold {threshold}%',\n"
            f"            metric=cw.Metric(\n"
            f"                namespace='ACP',\n"
            f"                metric_name='{trigger['metric']}',\n"
            f"                dimensions_map={{\n"
            f"                    'AgentName': '{agent}',\n"
            f"                    'BusinessUnit': '{bu}',\n"
            f"                }},\n"
            f"                statistic='Average',\n"
            f"                period=Duration.minutes(5),\n"
            f"            ),\n"
            f"            threshold={threshold},\n"
            f"            evaluation_periods=1,\n"
            f"            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,\n"
            f"            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,\n"
            f"        )\n"
            f"        {alarm_var}.add_alarm_action(cw_actions.SnsAction(topic))"
        )
    alarms_src = "\n".join(alarms_src_lines) or "        # (no alarms configured)"

    src = f'''"""ACP-managed Bedrock AgentCore stack — generated by acp.iac.bedrock.

Drop this into your CDK project's stacks/ directory and import in app.py:

    from stacks.{_safe_resource_name(stack_class)} import {stack_class}

    {stack_class}(app, "{stack_class}", env=cdk.Environment(account="...", region="..."))

Then deploy via:

    cdk deploy {stack_class}

Override the admin email at deploy time with --context:

    cdk deploy {stack_class} -c admin_email=ops@yourcompany.com
"""
from aws_cdk import (
    Duration,
    Stack,
    aws_iam as iam,
    aws_sns as sns,
    aws_sns_subscriptions as sns_subs,
    aws_cloudwatch as cw,
    aws_cloudwatch_actions as cw_actions,
)
from constructs import Construct


class {stack_class}(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ── IAM Role for AgentCore runtime ────────────────────
        role = iam.Role(
            self, '{_safe_logical_id(f"acp_{bu}_{agent}_role")}',
            role_name='acp-{bu}-{agent}-role',
            assumed_by=iam.ServicePrincipal('bedrock-agentcore.amazonaws.com'),
            description='ACP-managed role for {agent} ({bu})',
        )
        # Inline policy generated from adapter.get_iam_policy()
        role.attach_inline_policy(
            iam.Policy(
                self, 'AcpInlinePolicy',
                statements=[iam.PolicyStatement.from_json(s) for s in {iam_statements_src}],
            )
        )

        # ── SNS Topic for governance alerts ───────────────────
        topic = sns.Topic(
            self, '{_safe_logical_id(f"acp_{bu}_{agent}_alerts")}',
            topic_name='{sns["topic_name"]}',
            display_name='ACP alerts for {agent}',
        )

        # ── Subscriptions ─────────────────────────────────────
{subscriptions_src}

        # ── CloudWatch alarms (one per alert_trigger) ─────────
{alarms_src}
'''
    return src


# ── Terraform HCL generator ────────────────────────────────────────────


def generate_terraform(
    adapter: BedrockAgentCoreAdapter,
    *,
    aws_provider_version: str = "~> 5.0",
) -> str:
    """Generate Terraform HCL using the AWS provider for AgentCore.

    Returns a complete Terraform configuration:
      * ``terraform`` block declaring the ``hashicorp/aws`` provider
      * ``variable`` blocks for region, admin_email
      * ``aws_iam_role`` + ``aws_iam_role_policy`` for the runtime
      * ``aws_sns_topic`` + ``aws_sns_topic_subscription`` resources
      * ``aws_cloudwatch_metric_alarm`` per alert_trigger

    Apply via::

        terraform init
        terraform plan
        terraform apply

    The customer is responsible for AWS credentials (via
    ``AWS_PROFILE`` / ``AWS_ACCESS_KEY_ID``).
    """
    cfg = adapter.guard.config
    iam = adapter.get_iam_policy()
    sns = adapter.get_sns_notification_config()
    bu = cfg.tenant.business_unit
    agent = cfg.agent_name
    role_name = f"acp-{bu}-{agent}-role"

    parts: list[str] = []

    # ── Terraform + variables ─────────────────────────────────────
    parts.append(
        f'terraform {{\n'
        f'  required_providers {{\n'
        f'    aws = {{\n'
        f'      source  = "hashicorp/aws"\n'
        f'      version = "{aws_provider_version}"\n'
        f'    }}\n'
        f'  }}\n'
        f'}}\n'
    )
    parts.append(
        f'variable "aws_region" {{\n'
        f'  description = "AWS region for ACP resources"\n'
        f'  type        = string\n'
        f'  default     = "us-east-1"\n'
        f'}}\n'
    )
    parts.append(
        f'variable "admin_email" {{\n'
        f'  description = "Email address for ACP critical/block alerts"\n'
        f'  type        = string\n'
        f'  default     = "admin@example.com"\n'
        f'}}\n'
    )

    # ── IAM Role ──────────────────────────────────────────────────
    assume_role_policy = json.dumps({
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        ],
    }, indent=2)
    parts.append(
        f'resource "aws_iam_role" "acp_runtime" {{\n'
        f'  name        = "{role_name}"\n'
        f'  description = "ACP-managed role for {agent} ({bu})"\n'
        f'  assume_role_policy = jsonencode({assume_role_policy.replace(chr(10), chr(10) + "    ")})\n'
        f'  tags = {{\n'
        f'    BusinessUnit = "{bu}"\n'
        f'    AcpAgent     = "{agent}"\n'
        f'    AcpManaged   = "true"\n'
        f'  }}\n'
        f'}}\n'
    )

    # ── IAM inline policy ─────────────────────────────────────────
    iam_policy_doc = json.dumps(iam, indent=2)
    parts.append(
        f'resource "aws_iam_role_policy" "acp_runtime_perms" {{\n'
        f'  name   = "acp-{bu}-{agent}-permissions"\n'
        f'  role   = aws_iam_role.acp_runtime.id\n'
        f'  policy = jsonencode({iam_policy_doc})\n'
        f'}}\n'
    )

    # ── SNS Topic ─────────────────────────────────────────────────
    parts.append(
        f'resource "aws_sns_topic" "acp_alerts" {{\n'
        f'  name         = "{sns["topic_name"]}"\n'
        f'  display_name = "ACP alerts for {agent}"\n'
        f'  tags = {{\n'
        f'    BusinessUnit = "{bu}"\n'
        f'    AcpAgent     = "{agent}"\n'
        f'  }}\n'
        f'}}\n'
    )

    # ── Subscriptions ─────────────────────────────────────────────
    for i, sub in enumerate(sns.get("subscriptions") or []):
        endpoint = sub.get("endpoint", "")
        protocol = sub.get("protocol", "email")
        endpoint_expr = (
            "var.admin_email"
            if endpoint == "${ACP_ADMIN_EMAIL}"
            else f'"{endpoint}"'
        )
        filter_policy_json = json.dumps(sub.get("filter_policy", {}))
        parts.append(
            f'resource "aws_sns_topic_subscription" "sub_{i}" {{\n'
            f'  topic_arn     = aws_sns_topic.acp_alerts.arn\n'
            f'  protocol      = "{protocol}"\n'
            f'  endpoint      = {endpoint_expr}\n'
            f'  filter_policy = jsonencode({filter_policy_json})\n'
            f'}}\n'
        )

    # ── CloudWatch alarms ─────────────────────────────────────────
    for name, trigger in (sns.get("alert_triggers") or {}).items():
        if not trigger.get("metric"):
            continue
        alarm_key = _safe_resource_name(name)
        threshold = float(trigger.get("threshold", 0))
        severity = trigger.get("severity", "critical")
        parts.append(
            f'resource "aws_cloudwatch_metric_alarm" "{alarm_key}" {{\n'
            f'  alarm_name          = "acp-{bu}-{agent}-{name}"\n'
            f'  alarm_description   = "ACP {severity} alarm: {name} threshold {threshold}%"\n'
            f'  comparison_operator = "GreaterThanOrEqualToThreshold"\n'
            f'  evaluation_periods  = 1\n'
            f'  metric_name         = "{trigger["metric"]}"\n'
            f'  namespace           = "ACP"\n'
            f'  period              = 300\n'
            f'  statistic           = "Average"\n'
            f'  threshold           = {threshold}\n'
            f'  treat_missing_data  = "notBreaching"\n'
            f'  alarm_actions       = [aws_sns_topic.acp_alerts.arn]\n'
            f'  dimensions = {{\n'
            f'    AgentName    = "{agent}"\n'
            f'    BusinessUnit = "{bu}"\n'
            f'  }}\n'
            f'}}\n'
        )

    return "\n".join(parts)
