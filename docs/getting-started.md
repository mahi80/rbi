# Getting Started with ACP

This guide takes you from zero to a fully governed AI agent in under 10 minutes.

---

## Prerequisites

- Python 3.10+
- pip

## Installation

```bash
# Core SDK (no dependencies beyond pydantic + opentelemetry)
pip install -e ./acp-sdk

# With Langfuse observability
pip install -e "./acp-sdk[langfuse]"

# With all optional integrations
pip install -e "./acp-sdk[all]"
```

## Quick Start — 1 Line to Governance

```python
from acp import govern

# Any framework — 1 line
agent = govern(agent, "my-agent", budget=1.0)
```

That's it. All 32 active governance controls active. Auto-detects your framework (LangGraph, CrewAI, etc.), wraps all tools, tracks cost/tokens/iterations, enforces budget limits.

### Every Framework in 1 Line

```python
from acp import govern

# LangGraph
graph = govern(builder.compile(), "my-graph")

# CrewAI
crew = govern(Crew(agents=[...], tasks=[...]), "my-crew", bu="hindalco")

# LangGraph Supervisor
app = govern(create_supervisor(agents=[...]).compile(), "my-supervisor")

# Any Python agent
agent = govern(my_agent, "my-agent", tier="TIER_2")
```

### Decorator (Zero Change to Existing Code)

```python
from acp import governed

@governed("my-agent", bu="hindalco", budget=2.0)
def build_agent():
    # Your existing agent code — no changes needed
    return graph.compile()

agent = build_agent()  # Governed automatically
```

### Environment Variables (Zero Code Config)

```bash
export ACP_AGENT_NAME=my-agent
export ACP_BU=hindalco
export ACP_BUDGET=1.0
export ACP_DASHBOARD_URL=https://acpgovernance.com
```

```python
from acp import govern
agent = govern(agent)  # All config from env vars
```

## Advanced — Full Control (Manual Wrapping)

For fine-grained per-tool control, use the explicit ACPGuard pattern:

```python
from acp import ACPConfig, ACPGuard

config = ACPConfig(agent_name="my-agent")
guard = ACPGuard(config)

guard.pre_tool_call("search_database", args={"query": "inventory"})
guard.post_tool_call("search_database", tokens_used=500, cost_usd=0.01, success=True)

print(guard.should_continue())  # True
print(guard.get_metrics())       # Full metrics dict
```

## Real-World Example — Procurement Agent

```python
from acp import (
    ACPConfig, ACPGuard, ACPDecision,
    LoopGuardConfig, CostConfig, AutonomyConfig,
    AutonomyTier, TenantConfig, SecurityConfig,
    DataClassification,
)

# Configure for production
config = ACPConfig(
    agent_name="procurement-agent",
    agent_version="1.2.0",

    # Q1: Stop after 15 iterations, 50K tokens, or 3 retries per tool
    loop_guard=LoopGuardConfig(
        max_iterations=15,
        token_budget=50_000,
        max_tool_retries=3,
        timeout_per_node_sec=30,
    ),

    # Q11: Max $1 per task, alert at 50/75/90%
    cost=CostConfig(
        budget_per_task_usd=1.0,
        alert_thresholds=[0.50, 0.75, 0.90],
        enable_model_routing=True,
        fallback_model="claude-haiku",
    ),

    # Q6: Managers can execute with approval, operators read-only
    autonomy=AutonomyConfig(
        default_tier=AutonomyTier.TIER_2,
        tier_role_mapping={
            "operator": AutonomyTier.TIER_1,
            "manager": AutonomyTier.TIER_2,
            "cdo": AutonomyTier.TIER_3,
        },
    ),

    # Q18: Isolate to Hindalco business unit
    tenant=TenantConfig(business_unit="hindalco"),

    # Q8: Confidential data, never inject creds into prompts
    security=SecurityConfig(
        data_classification=DataClassification.CONFIDENTIAL,
        zero_credential_injection=True,
        secret_vault_provider="env",
    ),
)

guard = ACPGuard(config)

# --- Agent loop ---
for step in range(20):
    try:
        # Pre-check: will raise ACPViolation if limits exceeded
        guard.pre_tool_call(
            tool_name="sap_query",
            args={"query": f"step_{step}"},
            user_role="manager",
        )

        # Your actual tool call
        result = {"data": f"result_{step}"}

        # Post-check: track cost and tokens
        guard.post_tool_call(
            tool_name="sap_query",
            result=result,
            tokens_used=1000,
            cost_usd=0.02,
            success=True,
        )

        # Record decision for audit
        guard.record_decision(ACPDecision(
            decision_id=f"d_{step}",
            agent_name="",
            input_summary=f"Query step {step}",
            output_summary=f"Got {result}",
            reasoning="Standard procurement query",
            confidence=0.95,
        ))

        if not guard.should_continue():
            break

    except Exception as e:
        print(f"ACP stopped agent: {e}")
        break

# Finalize and get metrics
final = guard.finalize("completed")
print(final)
```

## Using with Framework Adapters

ACP supports 8 frameworks (LangGraph, CrewAI, Azure AI Agent, Bedrock/Strands, Copilot Studio, Databricks/MLflow, MCP, OpenAI Agents). The simplest approach is `govern()` (1 line). For advanced per-tool control, use the adapter pattern.

### LangGraph (1 Line)

```python
from acp import govern

graph = builder.compile()
graph = govern(graph, "my-agent", budget=1.0)       # Done. All tools governed.
result = graph.invoke({"query": "search inventory"})  # ACP controls every tool call
```

### LangGraph (Advanced — Per-Tool Decorators)

```python
from acp import ACPConfig, ACPGuard
from acp.adapters.langgraph import LangGraphAdapter

guard = ACPGuard(ACPConfig(agent_name="my-agent"))
adapter = LangGraphAdapter(guard)

@adapter.guarded_node
def tool_node(state):
    result = call_external_api(state["query"])
    return {"result": result}

graph_config = adapter.get_graph_config()
```

### CrewAI (1 Line)

```python
from acp import govern

crew = Crew(agents=[researcher, writer], tasks=[task1, task2])
crew = govern(crew, "my-crew", bu="hindalco", budget=2.0)  # Done.
result = crew.kickoff()
```

### CrewAI (Advanced)

```python
from acp.adapters.crewai import CrewAIAdapter

adapter = CrewAIAdapter(guard)
agent_config = adapter.get_agent_config()

@adapter.guarded_tool
def my_tool(query: str) -> dict:
    return {"data": search(query)}
```

### Azure AI Foundry

```python
from acp.adapters.azure_ai import AzureAIFoundryAdapter

adapter = AzureAIFoundryAdapter(guard)
agent_config = adapter.get_agent_config()    # Model, temperature, response_format
thread_config = adapter.get_thread_config()  # max_turns, approval_required
versioning = adapter.get_versioning_config() # agent_name:version, blue/green
purview = adapter.get_purview_config()       # DLP, sensitivity labels, audit
evaluation = adapter.get_evaluation_config() # Groundedness, relevance, custom metrics
```

### AWS Bedrock AgentCore

```python
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter

adapter = BedrockAgentCoreAdapter(guard)
runtime = adapter.get_runtime_config()        # Session TTL, microVM isolation
policy = adapter.get_gateway_interceptor_policy()  # REQUEST Lambda policy
iam = adapter.get_iam_policy()                # BU-scoped IAM
a2a = adapter.get_a2a_config()                # Agent-to-Agent protocol
cw = adapter.get_cloudwatch_metrics()         # CloudWatch custom metrics
```

### Microsoft Copilot Studio

```python
from acp.adapters.copilot_studio import CopilotStudioAdapter

adapter = CopilotStudioAdapter(guard)
topic = adapter.generate_governance_topic()     # System topic for import
dlp = adapter.get_dlp_policy()                  # Power Platform DLP rules
flow = adapter.get_approval_flow_definition()   # Teams approval flow
env = adapter.get_environment_config()          # BU environment isolation
```

### Databricks Agent Framework

```python
from acp.adapters.databricks import DatabricksAdapter

adapter = DatabricksAdapter(guard)
model = adapter.get_model_config()             # MLflow model with ACP tags
endpoint = adapter.get_serving_endpoint_config()  # Mosaic AI guardrails
uc = adapter.get_unity_catalog_config()        # BU-scoped catalog + ACLs
monitoring = adapter.get_monitoring_config()   # Lakehouse Monitoring + drift
evaluation = adapter.get_evaluation_config()   # LLM judges + custom scorers
routing = adapter.get_traffic_routing_config("v1", "v2", 10.0)  # A/B testing
```

## Next Steps

- [All 35 Controls Reference](./acp-35-controls.md)
- [Observability with Langfuse](./langfuse-setup.md)
- [Evolution Engine (DSPy + evolveRL)](./evolution-guide.md)
- [ACP Gateway Deployment](./deployment/gateway.md)
- [Docker Compose Quick Start](./deployment/docker.md)
