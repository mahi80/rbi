# AWS Bedrock AgentCore Integration Guide

## 1-Line Integration (Recommended)

```python
from acp import govern

agent = govern(agent, "procurement", bu="treasury", budget=1.0)
```

## Advanced Integration

```python
from acp import ACPConfig, ACPGuard, TenantConfig
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter

guard = ACPGuard(ACPConfig(
    agent_name="procurement",
    tenant=TenantConfig(business_unit="treasury"),
))
adapter = BedrockAgentCoreAdapter(guard)
```

## Runtime Configuration

```python
runtime = adapter.get_runtime_config()
# Session isolation (microVM), memory strategies, governance settings
```

## Gateway Interceptors

Generate the policy for your AgentCore Gateway REQUEST Lambda:

```python
policy = adapter.get_gateway_interceptor_policy()
# Rules: loop_guard, autonomy_gate, cost_gate_3tier, content_scanner, tenant_isolation
# Deploy this as a Lambda attached to your AgentCore Gateway
```

## 3-Tier Budget Enforcement

Budget enforcement uses three tiers instead of binary pass/kill:

```python
runtime = adapter.get_runtime_config()
# runtime["governance"]["budget"] contains:
#   soft_limit_pct: 0.80     → Warning notification, agent continues
#   approval_trigger_pct: 1.0 → Agent pauses, approval card created
#   hard_block_pct: 2.0       → Immediate stop, manual restart
#   budget_mode: "approval_required" | "hard_limit" | "unlimited"
```

## SNS Notifications

Real-time alerts via SNS for budget events and policy violations:

```python
sns_config = adapter.get_sns_notification_config()
# Topic: acp-alerts-{bu}-{agent}
# Subscriptions: email (critical/block), Lambda→Slack (all)
# Triggers: budget soft limit, approval needed, hard block, policy violations
```

## Natural Language Policy Generation

Admin types English policies, Bedrock converts to enforcement patterns:

```python
nl_config = adapter.get_nl_policy_config()
# Provider: bedrock (Claude Haiku), fallback: built-in keywords
# 30 default policies across 7 categories pre-loaded
```

## IAM Policies

Generate BU-scoped IAM policies:

```python
iam = adapter.get_iam_policy()
# Bedrock model access, AgentCore runtime, Secrets Manager (BU-scoped)
```

## A2A Protocol

For multi-agent orchestration:

```python
a2a = adapter.get_a2a_config()
# Agent card, capabilities, ACP metadata
```

## CloudWatch Metrics

Push ACP metrics to CloudWatch:

```python
metrics = adapter.get_cloudwatch_metrics()
# ACPIterationCount, ACPCostUSD, ACPOverrideRate, ACPBudgetUtilization
# Dimensions: AgentName, BusinessUnit
```
