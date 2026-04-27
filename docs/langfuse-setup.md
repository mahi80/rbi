# Langfuse Observability Setup

ACP integrates deeply with Langfuse for LLM-specific observability. Every ACP control maps to Langfuse traces, spans, and scores.

## Installation

```bash
pip install -e "./acp-sdk[langfuse]"
```

## Configuration

Set environment variables (or use `.env`):

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-xxxxx
LANGFUSE_SECRET_KEY=sk-lf-xxxxx
LANGFUSE_HOST=https://cloud.langfuse.com   # or self-hosted URL
```

## Quick Start

```python
from acp import ACPConfig, ACPGuard, TenantConfig, CostConfig
from acp.observability import ACPLangfuseCallback

# Create guard
config = ACPConfig(
    agent_name="procurement",
    tenant=TenantConfig(business_unit="treasury"),
    cost=CostConfig(budget_per_task_usd=5.0),
)
guard = ACPGuard(config)

# Create Langfuse callback
callback = ACPLangfuseCallback(
    project="treasury-procurement",
    business_unit="treasury",
    cost_budget_usd=5.0,
    quality_threshold=0.85,
    alert_on_loop=True,
    trace_decisions=True,
)

# Register with guard — all events auto-sent to Langfuse
guard.on_event(callback.handle_event)

# Now every tool call is traced
guard.pre_tool_call("sap_query", args={"query": "PR-1234"})
guard.post_tool_call("sap_query", tokens_used=500, cost_usd=0.01, success=True)

# Score decisions
callback.score_decision("d1", quality=0.92, business_impact=50000, compliance=1.0)

# Trace LLM calls directly
callback.trace_llm_call(
    model="claude-sonnet",
    input_messages=[{"role": "user", "content": "Recommend supplier"}],
    output_text="I recommend Supplier ABC...",
    tokens_input=200,
    tokens_output=500,
    cost_usd=0.008,
)
```

## What Gets Traced

| ACP Control | Langfuse Feature | What's Captured |
|-------------|-----------------|-----------------|
| Q1 Loop Guard | Trace span | Iteration count, alert on high count |
| Q3 Versioning | Experiment | A/B prompt comparison results |
| Q4 Tracing | Generation + Span | Full node-level trace per LLM call |
| Q7 Quality | Score | Business-impact weighted quality |
| Q10 Drift | Time-series | Quality degradation trends |
| Q11 Cost | Usage | Per-call cost tracking + budget alerts |
| Q12 Feedback | Score | Human annotations feed reward model |
| Q17 Experiment | Experiment | A/B agent variant comparison |

## Without Langfuse

The callback works gracefully without Langfuse installed. All events are logged to Python's `logging` module as a fallback.

```python
callback = ACPLangfuseCallback(project="test", enabled=False)
# Still captures events locally
events = callback.get_events()
scores = callback.get_scores()
total_cost = callback.get_total_cost()
```

## Self-Hosted Langfuse

Uncomment the `langfuse` service in `infra/docker-compose/docker-compose.yml` and set:

```bash
LANGFUSE_HOST=http://localhost:3000
```
