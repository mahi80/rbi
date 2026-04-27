# Configuration Guide

All environment variables and settings explained.

---

## .env File Setup

Copy the template and fill in your values:

```bash
cp .env.example .env
```

## Required Variables (Must Set)

| Variable | Example | Description |
|----------|---------|-------------|
| `ACP_LICENSE_KEY` | `ACP-PRO-HIND-xxxxx` | Your license key from ACP vendor |
| At least ONE LLM key: | | |
| `ANTHROPIC_API_KEY` | `sk-ant-xxxxx` | Claude API key |
| `OPENAI_API_KEY` | `sk-xxxxx` | OpenAI API key |
| `AZURE_OPENAI_API_KEY` | `xxxxx` | Azure OpenAI key |
| `DATABRICKS_HOST` + `DATABRICKS_TOKEN` | see below | Databricks workspace |

## LLM Provider Configuration

### Anthropic (Claude)

```bash
ANTHROPIC_API_KEY=sk-ant-xxxxx
ANTHROPIC_MODEL=claude-sonnet-4-20250514
```

### OpenAI

```bash
OPENAI_API_KEY=sk-xxxxx
OPENAI_MODEL=gpt-4o
```

### Azure OpenAI

```bash
AZURE_OPENAI_API_KEY=xxxxx
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_API_VERSION=2024-12-01-preview
AZURE_OPENAI_DEPLOYMENT=gpt-4o
```

### AWS Bedrock

```bash
AWS_ACCESS_KEY_ID=xxxxx
AWS_SECRET_ACCESS_KEY=xxxxx
AWS_REGION=us-east-1
AWS_BEDROCK_MODEL_ID=anthropic.claude-3-sonnet-20240229-v1:0
```

### Databricks / Mosaic AI

```bash
DATABRICKS_HOST=https://dbc-xxxxx.cloud.databricks.com
DATABRICKS_TOKEN=dapi-xxxxx
DATABRICKS_WORKSPACE_ID=xxxxx
DATABRICKS_MODEL_NAME=databricks-meta-llama-3-1-70b-instruct
DATABRICKS_MODEL_TEMPERATURE=0.1
DATABRICKS_MODEL_MAX_TOKENS=4096

# Unity Catalog (each BU gets its own catalog)
DATABRICKS_CATALOG=acp_treasury
DATABRICKS_SCHEMA=agent_tools

# Model Serving
DATABRICKS_SERVING_ENDPOINT=acp-treasury-procurement

# MLflow
MLFLOW_EXPERIMENT_NAME=/acp-agents/procurement

# Monitoring
DATABRICKS_MONITOR_TABLE=acp_treasury.inference_logs.procurement_payload

# Guardrails
DATABRICKS_GUARDRAIL_SAFETY=true
DATABRICKS_GUARDRAIL_PII_BLOCK=true

# Compute
DATABRICKS_SERVERLESS=true
```

## Observability

```bash
# Langfuse (recommended for LLM tracing)
LANGFUSE_PUBLIC_KEY=pk-lf-xxxxx
LANGFUSE_SECRET_KEY=sk-lf-xxxxx
LANGFUSE_HOST=https://cloud.langfuse.com
# Self-hosted: LANGFUSE_HOST=http://langfuse:3000

# OpenTelemetry
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
```

## Dashboard

```bash
ACP_DASHBOARD_PORT=3000
ACP_DASHBOARD_SECRET_KEY=a-random-64-char-string-for-sessions

# OAuth (optional but recommended for production)
GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxxx
# OR
MICROSOFT_CLIENT_ID=xxxxx
MICROSOFT_CLIENT_SECRET=xxxxx
MICROSOFT_TENANT_ID=your-tenant-id

OAUTH_REDIRECT_BASE=https://acp.your-domain.com
```

## Gateway

```bash
ACP_GATEWAY_HOST=0.0.0.0
ACP_GATEWAY_PORT=8080
ACP_DATABASE_URL=postgresql://acp:password@postgres:5432/acp
ACP_REDIS_URL=redis://redis:6379/0
```

## Webhooks (Approval Notifications)

```bash
# Slack
ACP_WEBHOOK_URL=https://hooks.slack.com/services/T00/B00/xxxx

# Microsoft Teams
ACP_WEBHOOK_URL=https://outlook.office.com/webhook/xxxx

# ServiceNow
ACP_WEBHOOK_URL=https://instance.service-now.com/api/now/table/incident

# PagerDuty (for critical alerts)
PAGERDUTY_ROUTING_KEY=xxxxx
```

## Licensing

```bash
ACP_LICENSE_KEY=ACP-PRO-HIND-50A-20270401-abc123...
ACP_LICENSE_SERVER=https://license.acp-governance.dev
```

## Loading in Code

```python
from acp.env import ACPEnv

env = ACPEnv.from_env(dotenv_path=".env")

# Check what's available
print(env.llm.available_providers)     # ['anthropic', 'openai']
print(env.databricks.available)        # True/False
print(env.observability.langfuse_available)  # True/False

# Warnings about missing config
for w in env.validate():
    print(f"Warning: {w}")
```
