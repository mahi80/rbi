# Docker Compose Deployment

Run the full ACP stack locally with Docker Compose.

## Prerequisites

- Docker and Docker Compose installed
- Copy `.env.example` to `.env` and fill in API keys

## Quick Start

```bash
cd infra/docker-compose

# Copy environment template
cp .env.example .env
# Edit .env with your API keys

# Start all services
docker compose up -d

# Check health
curl http://localhost:8080/health
```

## Services

| Service | Port | Purpose |
|---------|------|---------|
| `acp-gateway` | 8080 | MCP-native governance proxy |
| `postgres` | 5432 | Audit logs, consent records |
| `redis` | 6379 | Loop counts, sessions, cost |
| `qdrant` | 6333 | Vector DB for Mem0 memory |

## Gateway API Endpoints

```bash
# Health check
curl http://localhost:8080/health

# Pre-flight tool check
curl -X POST http://localhost:8080/v1/tool/check \
  -H "Content-Type: application/json" \
  -d '{"tool_name": "sap_query", "user_role": "operator", "business_unit": "hindalco"}'

# Record tool completion
curl -X POST "http://localhost:8080/v1/tool/complete?session_id=abc&tool_name=sap_query&tokens_used=500&cost_usd=0.01"

# View audit log
curl http://localhost:8080/v1/audit?business_unit=hindalco

# View metrics
curl http://localhost:8080/v1/metrics

# List active sessions
curl http://localhost:8080/v1/sessions
```

## Adding Langfuse (Self-Hosted)

Uncomment the `langfuse` service in `docker-compose.yml` and set:

```bash
LANGFUSE_HOST=http://langfuse:3000
```

## Production Deployment

For production, use the Helm charts in `infra/helm/` with Kubernetes. See [deployment guides](./aws.md) for cloud-specific instructions.
