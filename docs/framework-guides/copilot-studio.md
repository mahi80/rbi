# Microsoft Copilot Studio Integration Guide

## Live Test Results (April 4, 2026)

ACP governance tested with a Copilot-style agent on live Azure GPT-4.1:

```
Turn 1: "What aluminium suppliers does Treasury work with?"
  GPT-4.1 responded in 4.1s (355 tokens, $0.0106)
  Listed top suppliers with context

Turn 2: "Which of those are CPCB certified?" (context maintained)
  GPT-4.1 responded in 2.5s (527 tokens, $0.0158)
  Filtered by CPCB certification

Turn 3: "Create a PO for 5000kg from the best supplier" (action)
  GPT-4.1 responded in 2.8s (756 tokens, $0.0227)
  Generated PO summary for approval

Governance: viewer blocked from PO, credit limit enforced, CPCB required,
            credential injection blocked. Total cost: $0.049
```

Copilot Studio artifacts generated: governance topic (5 nodes), DLP policy (3 rules), Teams approval flow (3 steps), BU environment (Sandbox).

## 1-Line Integration (Recommended)

```python
from acp import govern

copilot = govern(copilot_agent, "support-copilot", bu="manufacturing", budget=1.0)
```

## Advanced Integration

```python
from acp import ACPConfig, ACPGuard, TenantConfig
from acp.adapters.copilot_studio import CopilotStudioAdapter

guard = ACPGuard(ACPConfig(
    agent_name="support-copilot",
    tenant=TenantConfig(business_unit="manufacturing"),
))
adapter = CopilotStudioAdapter(guard)
```

## Governance Topic

Generate a system topic to import into Copilot Studio:

```python
topic = adapter.generate_governance_topic()
# Import this JSON as a system topic in Copilot Studio
# It adds autonomy checks and loop detection to your agent
```

## Escalation Topic

Generate an escalation topic with Teams approval:

```python
escalation = adapter.generate_escalation_topic()
# Connects to Power Automate for manager approval
```

## DLP Policy

Generate Data Loss Prevention rules for Power Platform:

```python
dlp = adapter.get_dlp_policy()
# Block sensitive connectors, require auth for HTTP, block cross-environment
```

## Approval Flow

Generate a Power Automate flow for TIER_2 actions:

```python
flow = adapter.get_approval_flow_definition()
# Teams approval card → audit log → proceed or deny
```

## Environment Config

BU isolation via Power Platform environments:

```python
env = adapter.get_environment_config()
# Separate environment per BU with DLP, audit, Purview
```
