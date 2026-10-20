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

## Roadmap

The SDK is at v0.7.2 with all 9 framework adapters wired and the IaC
generator trio shipped. The remaining work is split into three buckets
by what's blocking them.

### High priority — closes the adapter test-coverage gap

1. **CrewAI adapter test file** (~0.5 day)
   - **What**: `acp-sdk/tests/test_adapter_crewai.py` mirroring the EvoAgentX
     pattern in PR #15 — agent boot, tool call interception, audit row
     emission.
   - **Why**: CrewAI is one of two remaining adapters with no dedicated
     test file. Without it, a regression in `acp/adapters/crewai.py` only
     surfaces when a customer hits it. The other 7 adapters have tests
     gating PRs at CI time; CrewAI silently skips that gate.
   - **Gate**: just engineering time. No external dependencies.

2. **A2A adapter test file** (~0.5 day)
   - **What**: same shape as #1, for `acp/adapters/a2a.py`.
   - **Why**: Same gap as CrewAI. Together these two complete the 9/9
     adapter-test-coverage matrix.
   - **Gate**: just engineering time.

### Medium priority — improves customer experience

3. **Bedrock Gateway interceptor Lambda code** (~1 day)
   - **What**: ship a reference Lambda that sits in front of Bedrock
     AgentCore and enforces governance signals before they reach the model.
   - **Why**: today the Bedrock IaC generator (PR #22, v0.7.0) emits the
     CloudFormation/CDK/Terraform for the gateway resource, but the actual
     interceptor function body is left as a stub for the customer. Shipping
     a working reference removes the biggest manual step in the Bedrock
     onboarding path.
   - **Gate**: just engineering time. AWS account for live testing optional.

4. **Reconcile `databricks` ↔ `databricks_mosaic` framework-key naming** (~30 min)
   - **What**: pick one canonical name across `acp/adapters/`, `acp/iac/`,
     and `framework_detector.py`. Currently scanner emits `databricks` but
     the IaC generator registers `databricks_mosaic`.
   - **Why**: the mismatch breaks auto-detection → IaC generator handoff
     for Mosaic AI customers. Trivial fix; bites every Mosaic AI onboarding
     until done.
   - **Gate**: just engineering time. One-line decision then a rename pass.

### Low priority — codebase hygiene

5. **Extract `acp/iac/_hcl.py` shared helpers** (~30 min)
   - **What**: pull the common HCL string-building helpers (heredoc, list
     formatting, attribute escaping) out of the per-cloud IaC modules into
     one shared file.
   - **Why**: the three IaC generators (Databricks, Bedrock, Copilot) have
     ~80 lines of duplicated HCL plumbing. Refactor doesn't change behavior
     but lowers the cost of adding the next IaC generator.
   - **Gate**: just engineering time. Not blocking anything.

### Gated on external triggers

6. **PyPI upload of `acp-sdk` v0.7.1+** (~30 min once unblocked)
   - **What**: `python -m build && twine upload dist/*` on the `acp-sdk`
     PyPI namespace.
   - **Why**: today customers install via `pip install git+https://...` —
     fine for pilots, friction for procurement. PyPI publication unlocks
     the standard `pip install acp-sdk` install line that appears in every
     adapter's docs.
   - **Gate**: (a) PyPI namespace claim under an account ACP controls,
     (b) explicit "the public API surface is stable for the next N weeks"
     decision so we don't ship breaking changes through a PyPI version bump.

7. **`mahi80/acp-sdk` public-repo split** (~1–2 days)
   - **What**: extract the `acp-sdk` directory from `mahi80/rbi` into a
     separate public repo with its own CI, releases, and contributors.
   - **Why**: enterprise sales prospects want to read the SDK source before
     adopting; private monorepo blocks that. Also gives the SDK its own
     issue tracker independent of dashboard noise.
   - **Gate**: enterprise-sales motion — only worth the split when a real
     prospect asks for it. Premature split adds ops burden for no gain.

8. **Real-tenant / real-cloud / real-workspace validation runs** (~4 hr per release, ~$5–15 each)
   - **What**: per-release smoke runs of the 5 frameworks that have IaC
     generators (LangGraph, MSAF, Databricks, Bedrock, Copilot) against
     actual customer-shaped tenants — Databricks workspace, Bedrock
     account, Copilot Studio bot, etc.
   - **Why**: the runtime test suite mocks the cloud APIs. A real run
     would catch IAM/role/capability drift that mocks can't see. Customer
     onboarding hits these surfaces first; we'd rather catch the drift in
     CI than at 11pm in a customer's prod.
   - **Gate**: audit/compliance need ("we last validated against live
     workspaces N days ago") plus paid-tenant access. Decision-driven, not
     engineering-driven.
