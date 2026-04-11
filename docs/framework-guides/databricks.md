# Databricks Agent Framework Integration Guide

## 1-Line Integration (Recommended)

```python
from acp import govern

agent = govern(agent, "analytics-agent", bu="hindalco", budget=1.0)
```

## Advanced Integration

```python
from acp import ACPConfig, ACPGuard, TenantConfig
from acp.adapters.databricks import DatabricksAdapter

guard = ACPGuard(ACPConfig(
    agent_name="analytics-agent",
    tenant=TenantConfig(business_unit="hindalco"),
))
adapter = DatabricksAdapter(guard)
```

## MLflow Model Config

```python
model_config = adapter.get_model_config()
# ACP tags, MLflow tracing enabled, registered model name
# Use with: mlflow.pyfunc.log_model(..., **model_config)
```

## Model Serving with Guardrails

```python
endpoint = adapter.get_serving_endpoint_config()
# Mosaic AI Gateway guardrails: safety, PII blocking, prompt injection keywords
# Auto-capture to Inference Tables for audit
```

## Unity Catalog Governance

```python
uc = adapter.get_unity_catalog_config()
# BU-scoped catalog (acp_hindalco), schemas, ACLs, cross-catalog isolation
```

## Tool Registration

```python
tool_config = adapter.get_uc_tool_config("sap_query")
# UC function config with lineage tracking and data classification

@adapter.guarded_tool
def sap_query(query: str) -> str:
    """Query SAP for procurement data."""
    return sap.execute(query)
```

## 3-Tier Budget Enforcement

```python
budget = adapter.get_budget_config()
# Tiers:
#   soft_limit (80%)  → Slack notification, agent continues
#   approval_trigger (100%) → Review App ticket, agent pauses
#   hard_block (200%) → PagerDuty alert, immediate stop
# Tracking via Mosaic AI Gateway metering + Inference Tables
```

## Notifications (Slack + Email + PagerDuty + SQL Alerts)

```python
notif = adapter.get_notification_config()
# Channels: Slack, Email, PagerDuty
# Databricks SQL Alerts for budget and policy violations
# Off-hours detection: auto-escalate to CRITICAL
```

## Natural Language Policy Generation

```python
nl = adapter.get_nl_policy_config()
# Provider: Databricks Foundation Models, fallback: built-in keywords
# 30 default policies across 7 categories pre-loaded
# Policy storage in Unity Catalog table
```

## Evaluation & Monitoring

```python
evaluation = adapter.get_evaluation_config()
# Built-in judges (groundedness, relevance, safety) + ACP custom scorers
# Human review via Review App

monitoring = adapter.get_monitoring_config()
# Lakehouse Monitoring: latency, cost, quality metrics + 3-tier budget alerts
# Drift detection with Jensen-Shannon divergence
# Budget utilization tracking with Slack/Email/PagerDuty notifications
```

## A/B Testing

```python
routing = adapter.get_traffic_routing_config("v1.0", "v2.0", treatment_pct=10.0)
# Traffic split with sticky user assignment
```

## ResponsesAgent Config

```python
agent_config = adapter.get_responses_agent_config()
# For building custom mlflow.pyfunc.ResponsesAgent subclasses
```
