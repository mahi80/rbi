# Azure AI Foundry Integration Guide

## 1-Line Integration (Recommended)

```python
from acp import govern

agent = govern(agent, "foundry-agent", bu="treasury", budget=1.0)
```

## Advanced Integration

```python
from acp import ACPConfig, ACPGuard, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.azure_ai import AzureAIFoundryAdapter

guard = ACPGuard(ACPConfig(
    agent_name="foundry-agent",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="treasury"),
))
adapter = AzureAIFoundryAdapter(guard)
```

## Agent Configuration

```python
# Create agent with ACP settings
agent_config = adapter.get_agent_config()
# Use with: client.agents.create_agent(**agent_config)

# Thread config with approval gates
thread_config = adapter.get_thread_config()
# {"max_turns": 15, "approval_required": True, "approval_channel": "teams"}

# Tool-level config
tool_config = adapter.get_tool_config("sap_create_po")
# {"metadata": {"acp_approval_required": True, ...}}
```

## Versioning & Deployment

```python
versioning = adapter.get_versioning_config()
# {"agent_reference": "foundry-agent:2.1.0", "deployment_strategy": "blue_green"}
```

## 3-Tier Budget Enforcement

```python
budget = adapter.get_budget_config()
# Tiers:
#   soft_limit (80%)  → Teams notification, agent continues
#   approval_trigger (100%) → Teams adaptive card, agent pauses
#   hard_block (200%) → Immediate stop, manual restart
```

## Notifications (Teams + Azure Monitor + Sentinel)

```python
notif = adapter.get_notification_config()
# Channels: Teams adaptive cards, Azure Monitor alerts, Sentinel analytics
# Off-hours detection: auto-escalate to CRITICAL
# Events: budget warnings, policy violations, off-hours access
```

## Natural Language Policy Generation

```python
nl = adapter.get_nl_policy_config()
# Provider: Azure OpenAI, fallback: built-in keywords
# 30 default policies across 7 categories pre-loaded
```

## Compliance (Purview)

```python
purview = adapter.get_purview_config()
# DLP policies, sensitivity labels, audit settings, compliance frameworks
```

## Evaluation

```python
evaluation = adapter.get_evaluation_config()
# Groundedness, relevance, coherence, safety + ACP custom metrics
```

## BU Isolation

```python
project = adapter.get_project_config()
# Each BU gets its own Foundry project with RBAC and private endpoints
```
