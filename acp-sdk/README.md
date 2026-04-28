# ACP SDK — Agentic Control Plan

Enterprise AI Agent Governance Framework with 36 active controls (Q1-Q36), framework-agnostic, deploy-anywhere.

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
    tenant=TenantConfig(business_unit="treasury"),
)

guard = ACPGuard(config)
guard.pre_tool_call("sap_create_po", args={"amount": 50000})
guard.post_tool_call("sap_create_po", tokens_used=500, cost_usd=0.01)
```

## Sandbox integration (ASGI agents)

For FastAPI / Starlette agents, drop in one middleware to get sandbox-probe
short-circuit + audit-row tagging for free:

```python
from fastapi import FastAPI
from acp.request_context import ACPSandboxMiddleware

app = FastAPI()
app.add_middleware(ACPSandboxMiddleware)
# When the dashboard's canary hits your agent with
# X-ACP-Sandbox-Probe: 1, the middleware returns 200 with a stub payload
# BEFORE your agent runs. Zero LLM cost on probe traffic.
# Production traffic passes through unchanged.
```

## Q21 Disaster Recovery — mount a volume for durable checkpoints

`StateManager` defaults to `FilesystemBackend` at `~/.acp/checkpoints/<agent>/`.
Inside a container this resolves to `/root/.acp/checkpoints/` which is on
the container's writable layer — it's lost when the container restarts.

For true DR, mount a volume:

```bash
docker run ... \
  -v acp-checkpoints:/root/.acp/checkpoints \
  -e ACP_CHECKPOINT_ROOT=/root/.acp/checkpoints \
  your-agent:latest
```

Or swap the backend entirely:

```python
from acp.controls.disaster_recovery import StateManager, CheckpointBackend

class S3Backend(CheckpointBackend):
    def save(self, cp): ...   # your bucket code
    def load(self, cid): ...
    def list_ids(self, agent_name=None): ...
    def delete(self, cid): ...

sm = StateManager(agent_name="credit-card-agent", backend=S3Backend(), guard=guard)
```

The `InMemoryBackend` is provided for tests — **do not** use it in
production. Metrics at `sm.dr_metrics()` report RTO/RPO per restore
cycle so you can prove your business-continuity SLAs.
