# ACP SDK — Agentic Control Plan

Enterprise AI Agent Governance Framework with 32 active controls, framework-agnostic, deploy-anywhere.

## Install

```bash
pip install acp-sdk
```

## Quick Start

```python
from acp import ACPConfig, ACPGuard, LoopGuardConfig, CostConfig, TenantConfig

config = ACPConfig(
    agent_name="procurement-agent",
    loop_guard=LoopGuardConfig(max_iterations=15),
    cost=CostConfig(budget_per_task_usd=1.0),
    tenant=TenantConfig(business_unit="hindalco"),
)

guard = ACPGuard(config)
guard.pre_tool_call("sap_create_po", args={"amount": 50000})
guard.post_tool_call("sap_create_po", tokens_used=500, cost_usd=0.01)
```
