# Microsoft Agent Framework 1.0 Integration Guide

The newest framework from Microsoft — unifies Semantic Kernel + AutoGen. Supports Azure Foundry, Azure OpenAI, OpenAI, Anthropic Claude, Amazon Bedrock, Google Gemini, and Ollama.

## Installation

```bash
pip install agent-framework
pip install -e ./acp-sdk
```

## Tested Live on Azure

ACP was tested live with Microsoft Agent Framework 1.0 on April 4, 2026:

```
Model:     GPT-4.1 on Azure OpenAI (itc-ai-agent-openai-dev, eastus)
Framework: agent-framework 1.0.0 (FoundryChatClient)
Response:  4.7 seconds
Cost:      $0.003 (tracked by ACP Q11)
Governance: viewer delete BLOCKED, credential injection BLOCKED
```

## 1-Line Integration (Recommended)

```python
from acp import govern
from agent_framework import Agent
from agent_framework.foundry import FoundryChatClient

agent = Agent(
    client=FoundryChatClient(
        project_endpoint="https://your-project.services.ai.azure.com",
        model="gpt-4.1",
    ),
    name="GovernedAgent",
    instructions="You are a helpful assistant.",
)

agent = govern(agent, "ms-agent", bu="treasury", budget=1.0)  # Done.
result = await agent.run(query)  # ACP governs all tool calls automatically
```

## Advanced Integration

```python
from acp import ACPConfig, ACPGuard

guard = ACPGuard(ACPConfig(agent_name="ms-agent"))

guard.pre_tool_call("llm_query", args={"prompt": query}, user_role="analyst")
result = await agent.run(query)
guard.post_tool_call("llm_query", result=str(result), tokens_used=100, cost_usd=0.003)
```

## Multi-Agent with ACP Governance

```python
from agent_framework.orchestrations import SequentialBuilder

# Each agent gets its own ACPGuard
writer_guard = ACPGuard(ACPConfig(agent_name="writer"))
reviewer_guard = ACPGuard(ACPConfig(agent_name="reviewer"))

writer = Agent(client=client, name="Writer", instructions="Write content.")
reviewer = Agent(client=client, name="Reviewer", instructions="Review and improve.")

# Sequential workflow — ACP governs each step
workflow = SequentialBuilder(participants=[writer, reviewer]).build()

async for event in workflow.run("Write a tagline for ACP", stream=True):
    if event.type == "output":
        writer_guard.post_tool_call("write", result=event.data, cost_usd=0.005)
```

## Supported Providers

Microsoft Agent Framework 1.0 supports these LLM providers. ACP governs all of them identically:

| Provider | Agent Framework Client | ACP Governance |
|----------|----------------------|----------------|
| Azure Foundry | `FoundryChatClient` | Same ACPGuard |
| Azure OpenAI | `AzureOpenAI` (via openai) | Same ACPGuard |
| OpenAI | `OpenAI` (via openai) | Same ACPGuard |
| Anthropic Claude | `agent-framework-claude` | Same ACPGuard |
| Amazon Bedrock | `agent-framework-bedrock` | Same ACPGuard |
| Google Gemini | `agent-framework-gemini` | Same ACPGuard |
| Ollama (local) | `agent-framework-ollama` | Same ACPGuard |

## Key Features

| Feature | How ACP Integrates |
|---------|-------------------|
| Middleware hooks | ACP can be added as middleware to intercept every call |
| MCP tool discovery | ACP Gateway acts as MCP proxy with governance |
| A2A protocol | ACP Swarm governs agent-to-agent communication |
| Memory (Mem0) | ACP Memory wraps Mem0 with BU isolation |
| Declarative agents (YAML) | ACP config can be loaded from YAML alongside |
| Checkpointing | ACP Q21 disaster recovery integrates with hydration |

## Environment Variables

```bash
# Azure AI Foundry (recommended)
AZURE_AI_FOUNDRY_ENDPOINT=https://your-project.services.ai.azure.com
AZURE_AI_FOUNDRY_MODEL=gpt-4.1

# Or Azure OpenAI directly
AZURE_OPENAI_API_KEY=xxxxx
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_DEPLOYMENT=gpt-4.1
```

## Run the Live Test

```bash
python examples/ms_agent_framework/01_live_azure_test.py
```
