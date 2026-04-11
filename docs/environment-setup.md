# Environment Setup

ACP uses environment variables for all external service credentials. This keeps secrets out of code and config files.

## Quick Setup

```bash
# Copy the template
cp .env.example .env

# Edit with your values
nano .env  # or any editor
```

## Required Variables

At minimum, you need ONE LLM provider:

```bash
# Pick one (or more):
ANTHROPIC_API_KEY=sk-ant-xxxxx          # Claude
OPENAI_API_KEY=sk-xxxxx                  # GPT-4o
AZURE_OPENAI_API_KEY=xxxxx               # Azure OpenAI
AWS_ACCESS_KEY_ID=xxxxx                  # Bedrock
```

## All Variables

### LLM Providers

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | One of these | Claude API key |
| `ANTHROPIC_MODEL` | No | Default: `claude-sonnet-4-20250514` |
| `OPENAI_API_KEY` | One of these | OpenAI API key |
| `OPENAI_MODEL` | No | Default: `gpt-4o` |
| `AZURE_OPENAI_API_KEY` | One of these | Azure OpenAI key |
| `AZURE_OPENAI_ENDPOINT` | With Azure | Resource endpoint URL |
| `AZURE_OPENAI_API_VERSION` | No | Default: `2024-12-01-preview` |
| `AZURE_OPENAI_DEPLOYMENT` | With Azure | Deployment name |
| `AWS_ACCESS_KEY_ID` | One of these | AWS access key |
| `AWS_SECRET_ACCESS_KEY` | With AWS | AWS secret key |
| `AWS_REGION` | No | Default: `us-east-1` |

### Observability (Langfuse)

| Variable | Required | Description |
|----------|----------|-------------|
| `LANGFUSE_PUBLIC_KEY` | No | Langfuse public key |
| `LANGFUSE_SECRET_KEY` | No | Langfuse secret key |
| `LANGFUSE_HOST` | No | Default: `https://cloud.langfuse.com` |

### Memory (Mem0)

| Variable | Required | Description |
|----------|----------|-------------|
| `MEM0_API_KEY` | No | Mem0 cloud API key |
| `MEM0_VECTOR_STORE` | No | Default: `qdrant` |
| `MEM0_QDRANT_URL` | No | Default: `http://localhost:6333` |

### Infrastructure

| Variable | Required | Description |
|----------|----------|-------------|
| `ACP_GATEWAY_PORT` | No | Default: `8080` |
| `ACP_DATABASE_URL` | For gateway | PostgreSQL connection string |
| `ACP_REDIS_URL` | For gateway | Redis connection string |
| `ACP_DATA_REGION` | No | Data residency region (`eu`, `us`, `in`) |

### Alerting

| Variable | Required | Description |
|----------|----------|-------------|
| `PAGERDUTY_ROUTING_KEY` | No | PagerDuty integration key |
| `SLACK_WEBHOOK_URL` | No | Slack webhook for alerts |

## Loading in Code

```python
from acp.env import ACPEnv

env = ACPEnv.from_env(dotenv_path=".env")

print(env.llm.available_providers)      # ['anthropic', 'openai']
print(env.observability.langfuse_available)  # True/False
print(env.memory.mem0_available)        # True/False

warnings = env.validate()
for w in warnings:
    print(f"Warning: {w}")
```
