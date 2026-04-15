# MUST DO — Before Client Delivery

## 1. BUILD BINARY-HARDENED SDK WHEEL

**Status: NOT DONE**
**Priority: CRITICAL**
**Why: Client must NOT receive source code for guard, licensing, integrity, swarm**

```bash
# Build the binary-hardened wheel (compiles to .so/.pyd)
bash deploy/sdk/build-binary.sh

# Output: dist/acp_sdk-0.1.0-py3-none-any.whl (with compiled binaries)
```

**What gets compiled to native binary (unreadable):**
- `acp/guard.py` → `.so` (35 control pipeline — cannot be bypassed)
- `acp/licensing.py` → `.so` (license validation — cannot be patched)
- `acp/integrity.py` → `.so` (tamper detection)
- `acp/controls/swarm.py` → `.so` (multi-agent budget controls)

**After build:** Remove `.py` source files from the wheel. Client gets only `.so` binaries.

**Test:** Install the binary wheel in a fresh venv, run `govern()`, confirm all 32 active controls work.

---

## 2. REMOVE SOURCE CODE FROM CLIENT REPO

Before sharing `mahi80/rbi` with client, create a client-specific repo WITHOUT:
- [ ] `acp-license-server/` (license generation — stays internal)
- [ ] `.py` source for guard, licensing, integrity, swarm (replaced by binary `.so/.pyd`)
- [ ] Any internal credentials, API keys, or deployment secrets
- [ ] `CLAUDE.md` (internal context)
- [ ] This file (`MUST_DO_BEFORE_CLIENT_DELIVERY.md`)

---

## 3. TEST BINARY WHEEL END-TO-END

- [ ] Install binary wheel: `pip install dist/acp_sdk-*.whl`
- [ ] Run `govern()` — all 32 active controls active
- [ ] Run scanner: `acp-scan` detects framework
- [ ] Run apply: `acp-apply` inserts governance
- [ ] License validation works with binary licensing module
- [ ] SQL injection blocked
- [ ] Content scanner works
- [ ] 85 tests pass with binary wheel

---

## 4. PYTHON VERSION + VIRTUAL ENVIRONMENT

**Status: DOCUMENT FOR CLIENT**
**Priority: HIGH**

**Supported Python versions:**
- Python 3.10 (minimum)
- Python 3.11 (recommended for production)
- Python 3.12 (recommended — used in Docker images)
- Python 3.13+ (compatible but not tested in production)

**Virtual environment setup (include in client onboarding):**
```bash
# Create venv
python3.12 -m venv .venv
source .venv/bin/activate    # Linux/Mac
.venv\Scripts\activate       # Windows

# Install SDK
pip install acp_sdk-0.1.0-py3-none-any.whl

# Verify
python -c "from acp import govern; print('ACP SDK ready')"
```

**Docker base image:** `python:3.12-slim` (all Dockerfiles use this)

**Client checklist:**
- [ ] Confirm client's Python version is 3.10+
- [ ] Confirm client uses venv or conda (not system Python)
- [ ] Binary wheel (.so) is built for client's Python version (e.g., cpython-312)
- [ ] If client uses Python 3.10 or 3.11, rebuild binary wheel targeting that version

---

## 5. INFRASTRUCTURE SIZING GUIDE

### Minimum Requirements (Must Run Smoothly)

| Component | Minimum | Purpose |
|-----------|---------|---------|
| **CPU** | 2 vCPU | Dashboard API + governance pipeline |
| **RAM** | 4 GB | FastAPI + React + SDK controls in memory |
| **Disk** | 20 GB | PostgreSQL data + Docker images + logs |
| **PostgreSQL** | 2 vCPU, 4 GB RAM, 32 GB storage | 18-20 tables, audit logs, trace spans |
| **Redis** | 1 GB | Session state, heartbeat cache, loop counters |
| **Python** | 3.10+ (3.12 recommended) | SDK runtime |
| **Network** | Outbound HTTPS to license.acpgovernance.com | Daily license validation |

### Sizing by Agent Count

| Scale | Agents | Dashboard VM | PostgreSQL | Redis | Monthly Cost |
|-------|--------|-------------|-----------|-------|-------------|
| **Pilot** | 1-5 | 2 vCPU / 4 GB | db.t3.micro / B1ms | 1 GB Basic | **~$30/mo** |
| **Small** | 5-25 | 2 vCPU / 8 GB | db.t3.small / B2s | 2 GB Standard | **~$80/mo** |
| **Medium** | 25-50 | 4 vCPU / 16 GB | db.t3.medium / GP_D2s_v3 | 4 GB Standard | **~$180/mo** |
| **Large** | 50-100 | 8 vCPU / 32 GB | db.r6g.large / GP_D4s_v3 | 8 GB Premium | **~$400/mo** |
| **Enterprise** | 100-500 | 16 vCPU / 64 GB (multi-node) | db.r6g.xlarge + Read Replica | 16 GB Cluster | **~$1,200/mo** |

### What Scales With Agent Count

| Resource | What grows | Why |
|----------|-----------|-----|
| **PostgreSQL storage** | +1 GB per agent per month | Audit logs (every tool call), trace spans (every LLM call) |
| **PostgreSQL CPU** | +0.1 vCPU per 10 agents | Heartbeat writes every 10s per agent |
| **Redis memory** | +50 MB per agent | Session state, cost accumulators, loop counters |
| **Dashboard CPU** | +0.1 vCPU per 10 agents | API requests, WebSocket connections |
| **Network** | +1 KB/s per agent | Heartbeat + audit + trace batches |

### What Does NOT Scale (Fixed Cost)

| Resource | Size | Why fixed |
|----------|------|-----------|
| React frontend | ~5 MB static | Served once, cached by browser |
| SDK binary | ~2 MB wheel | Installed once on agent |
| Compliance engine | Minimal CPU | 6 frameworks scored on heartbeat |
| Content scanner | Minimal CPU | 40 regex patterns, microsecond per check |
| License validation | 1 call/day | Daily phone-home only |

### Azure Sizing (Terraform variables)

```hcl
# Pilot (1-5 agents)
db_ha_enabled  = false
database_type  = "flexible"
# Uses B_Standard_B1ms automatically

# Production (25+ agents)
db_ha_enabled  = true
database_type  = "flexible"
# Upgrades to GP_Standard_D2s_v3 + Zone-Redundant automatically
```

### AWS Sizing (Terraform variables)

```hcl
# Pilot (1-5 agents)
db_ha_enabled  = false
# Uses db.t3.micro automatically

# Production (25+ agents)
db_ha_enabled  = true
# Upgrades to db.t3.medium + Multi-AZ automatically
```

### Full Infrastructure Map (All Components)

```
┌─────────────────────────────────────────────────────────────────┐
│                    CLIENT ENVIRONMENT                            │
│                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │ AI Agent(s)  │  │ ACP Dashboard│  │ ACP Gateway          │  │
│  │ + ACP SDK    │  │ :3000        │  │ :8080 (optional)     │  │
│  │ govern()     │──│ React + API  │  │ MCP/A2A/HTTP proxy   │  │
│  └──────────────┘  └──────┬───────┘  └──────────────────────┘  │
│                           │                                      │
│  ┌────────────────────────┴────────────────────────────┐        │
│  │              DATA LAYER                              │        │
│  │                                                      │        │
│  │  ┌─────────────────┐  ┌────────────┐               │        │
│  │  │ PostgreSQL      │  │ Redis      │               │        │
│  │  │ 18-20 tables    │  │ Sessions   │               │        │
│  │  │ Audit + Traces  │  │ Heartbeats │               │        │
│  │  └─────────────────┘  └────────────┘               │        │
│  │                                                      │        │
│  │  ┌─────────────────┐  ┌────────────────────────┐   │        │
│  │  │ Langfuse        │  │ Prometheus + Grafana    │   │        │
│  │  │ (optional)      │  │ (optional)              │   │        │
│  │  │ LLM observability│  │ System metrics + alerts │   │        │
│  │  └─────────────────┘  └────────────────────────┘   │        │
│  └──────────────────────────────────────────────────────┘        │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
         │
         │ License validation (daily)
         ▼
┌──────────────────────┐
│ license.acpgovernance│
│ (ACP-hosted, NOT     │
│  in client infra)    │
└──────────────────────┘
```

### Component-by-Component Sizing

#### PostgreSQL (REQUIRED)

| Option | Provider | SKU | Cost | Best For |
|--------|----------|-----|------|----------|
| **Azure Flexible Server** | Azure | B_Standard_B1ms (Pilot) / GP_Standard_D2s_v3 (Prod) | $15-60/mo | Indian clients (Central India region) |
| **Azure CosmosDB for PostgreSQL** | Azure | 2 vCore Burstable | $50-100/mo | Global distribution, multi-region |
| **AWS RDS PostgreSQL** | AWS | db.t3.micro (Pilot) / db.t3.medium (Prod) | $15-50/mo | AWS-native clients |
| **AWS Aurora PostgreSQL** | AWS | db.r6g.large | $100-200/mo | High throughput, auto-scaling storage |
| **Self-hosted PostgreSQL** | Docker/VM | 2 vCPU / 4 GB RAM | VM cost only | On-prem / air-gapped |

**Storage estimate:** ~1 GB per agent per month (audit_log + trace_spans)

#### Redis (REQUIRED)

| Option | Provider | SKU | Cost | Best For |
|--------|----------|-----|------|----------|
| **Azure Cache for Redis** | Azure | Basic C0 (250 MB) / Standard C1 (1 GB) | $15-50/mo | Azure clients |
| **AWS ElastiCache Redis** | AWS | cache.t3.micro / cache.t3.small | $12-25/mo | AWS clients |
| **Self-hosted Redis** | Docker/VM | 512 MB - 2 GB | VM cost only | On-prem / air-gapped |

**Memory estimate:** ~50 MB per agent (session state, cost accumulators, loop counters)

#### Langfuse (OPTIONAL — for LLM quality dashboards)

| Option | Provider | Cost | What It Adds |
|--------|----------|------|-------------|
| **Langfuse Cloud** | langfuse.com | Free tier → $59/mo Pro | Quality scoring, experiment A/B, prompt playground |
| **Self-hosted Langfuse** | Docker | PostgreSQL + ClickHouse required | Full data ownership, ~$30/mo infra |
| **Skip Langfuse** | — | $0 | Use built-in trace_spans table instead (covers 90% of use cases) |

**When to use Langfuse:** Client wants LLM quality dashboards, prompt experiment A/B testing, human evaluation annotations. NOT needed for governance — trace_spans covers audit/compliance.

#### Prometheus + Grafana (OPTIONAL — for system monitoring)

| Option | Provider | Cost | What It Adds |
|--------|----------|------|-------------|
| **Azure Monitor** | Azure | Included with Log Analytics | Metrics, alerts, dashboards — native |
| **AWS CloudWatch** | AWS | ~$3/mo | Metrics, alerts, logs — native |
| **Self-hosted Prometheus + Grafana** | Docker | VM cost only | Custom dashboards, ACP-specific alerts |
| **Skip** | — | $0 | Dashboard health endpoint + Docker logs sufficient for pilot |

**ACP includes:** `infra/docker-compose/prometheus.yml` + `grafana/dashboards/acp-overview.json` + `alerts/acp-alerts.yml` — ready to deploy if client wants monitoring.

#### ACP Gateway (OPTIONAL — for MCP/A2A/HTTP proxy)

| When to use | When to skip |
|-------------|-------------|
| Client has MCP servers that need governance at network level | Client only uses LangGraph/CrewAI (SDK-level governance sufficient) |
| Multiple teams share tool servers | Single team, single agent |
| Need to govern HTTP tool calls without code changes | `govern()` already wraps all tools |

**Resource:** 1 vCPU / 1 GB — lightweight FastAPI proxy

### Total Infrastructure Cost Summary

#### Without Optional Components (Minimum)

**Azure (Container Apps + Flex PG + Azure Cache Redis):**

| Scale | PostgreSQL Flex | Azure Cache Redis | Container App | **Total Azure** |
|-------|----------------|------------------|--------------|----------------|
| **Pilot** (1-5 agents) | B1ms $15 | Basic C0 $16 | 0.5 vCPU $10 | **~$41/mo** |
| **Small** (5-25 agents) | B2s $30 | Standard C0 $40 | 1 vCPU $20 | **~$90/mo** |
| **Medium** (25-50 agents) | GP_D2s_v3 $65 | Standard C1 $80 | 2 vCPU $40 | **~$185/mo** |
| **Large** (50-100 agents) | GP_D2s_v3+HA $130 | Standard C2 $160 | 4 vCPU $80 | **~$370/mo** |
| **Enterprise** (100-500) | GP_D4s_v3+HA+Replica $260 | Premium P1 $225 | 8 vCPU x2 $160 | **~$645/mo** |

**AWS (ECS Fargate + RDS + ElastiCache):**

| Scale | RDS PostgreSQL | ElastiCache Redis | ECS Fargate | ALB | **Total AWS** |
|-------|---------------|------------------|-------------|-----|--------------|
| **Pilot** (1-5 agents) | db.t3.micro $15 | cache.t3.micro $12 | 0.5 vCPU $10 | $16 | **~$53/mo** |
| **Small** (5-25 agents) | db.t3.small $30 | cache.t3.small $24 | 1 vCPU $20 | $16 | **~$90/mo** |
| **Medium** (25-50 agents) | db.t3.medium $65 | cache.t3.medium $48 | 2 vCPU $40 | $16 | **~$169/mo** |
| **Large** (50-100 agents) | db.t3.medium+Multi-AZ $130 | cache.t3.small x2 $48 | 4 vCPU $80 | $16 | **~$274/mo** |
| **Enterprise** (100-500) | db.r6g.large+Multi-AZ+Replica $300 | cache.r6g.large $180 | 8 vCPU x2 $160 | $16 | **~$656/mo** |

#### With ALL Optional Components (Full Stack)

**Additional cost on top of minimum:**

| Component | Pilot | Small | Medium | Large | Enterprise |
|-----------|-------|-------|--------|-------|-----------|
| **Langfuse Cloud** | $0 (free tier) | $59 | $59 | $59 | $59 |
| **Langfuse Self-Hosted** | $15 | $30 | $50 | $80 | $120 |
| **Prometheus + Grafana** | $10 | $15 | $25 | $40 | $60 |
| **ACP Gateway** | $5 | $10 | $20 | $30 | $50 |
| **Total Add-ons** | **$30-35** | **$84-114** | **$104-154** | **$129-209** | **$169-289** |

**Full Stack Total (Minimum + All Add-ons):**

| Scale | Azure Full Stack | AWS Full Stack |
|-------|-----------------|---------------|
| **Pilot** (1-5 agents) | **~$71-76/mo** | **~$83-88/mo** |
| **Small** (5-25 agents) | **~$174-204/mo** | **~$174-204/mo** |
| **Medium** (25-50 agents) | **~$289-339/mo** | **~$273-323/mo** |
| **Large** (50-100 agents) | **~$499-579/mo** | **~$403-483/mo** |
| **Enterprise** (100-500) | **~$814-934/mo** | **~$825-945/mo** |

#### Optional Component Sizing Detail

**Langfuse (Self-Hosted):**

| Scale | VM | PostgreSQL (Langfuse DB) | ClickHouse | Total |
|-------|----|-----------------------|------------|-------|
| Pilot | 1 vCPU / 2 GB | Shared with ACP DB | Skip | ~$15/mo |
| Medium | 2 vCPU / 4 GB | Separate DB (t3.micro) | 2 vCPU / 4 GB | ~$50/mo |
| Enterprise | 4 vCPU / 8 GB | Separate DB (t3.small) | 4 vCPU / 16 GB | ~$120/mo |

*Langfuse Cloud ($59/mo Pro) avoids self-hosting complexity — recommended for most clients.*

**Prometheus + Grafana:**

| Scale | VM | Storage | Retention | Total |
|-------|----|---------|-----------| ------|
| Pilot | 1 vCPU / 1 GB | 5 GB | 15 days | ~$10/mo |
| Medium | 2 vCPU / 4 GB | 20 GB | 30 days | ~$25/mo |
| Enterprise | 2 vCPU / 8 GB | 50 GB | 90 days | ~$60/mo |

*Alternative: Use Azure Monitor / AWS CloudWatch (included, $0 extra) — skip self-hosted entirely.*

**ACP Gateway:**

| Scale | VM | Connections | Total |
|-------|----|-----------| ------|
| Pilot | 0.5 vCPU / 512 MB | 1-10 concurrent | ~$10/mo |
| Medium | 1 vCPU / 1 GB | 10-50 concurrent | ~$20/mo |
| Enterprise | 2 vCPU / 4 GB | 50-200 concurrent | ~$50/mo |

*Skip if agents use `govern()` SDK-level wrapping — Gateway only needed for network-level MCP/A2A/HTTP proxy.*

### Compute Options (No VMs — Serverless / Managed)

Clients in regulated industries (banking, insurance) typically **reject VMs** due to patching, SSH access, and compliance overhead. Use managed compute instead:

#### Azure Compute Options

| Option | What It Is | Security | Scaling | Cost (Medium) | Best For |
|--------|-----------|----------|---------|--------------|----------|
| **Container Apps** (Terraform default) | Serverless containers, no VM management | No SSH, managed TLS, VNet injection | Auto 1-10 replicas | ~$10-40/mo | Most clients — zero infra management |
| **App Service** (Web App) | PaaS web hosting, deployment slots | Managed SSL, VNet integration, IP restrictions | Manual/auto scale | ~$15-55/mo | Clients who want Azure Portal UI |
| **AKS** (Kubernetes) | Managed K8s cluster | Network policies, pod security, RBAC | HPA + cluster autoscaler | ~$70-200/mo | Enterprise with existing K8s team |
| **Container Instances** | Single-container serverless | Basic networking | No auto-scale | ~$5-15/mo | Dev/pilot only |

**Recommendation:** Container Apps for most clients. AKS only if client already runs Kubernetes.

#### AWS Compute Options

| Option | What It Is | Security | Scaling | Cost (Medium) | Best For |
|--------|-----------|----------|---------|--------------|----------|
| **ECS Fargate** (Terraform default) | Serverless containers, no EC2 management | No SSH, task IAM roles, VPC | Auto 1-10 tasks | ~$12-50/mo | Most clients — zero infra management |
| **App Runner** | PaaS from container/source | Managed TLS, auto-deploy from ECR | Auto-scale | ~$10-40/mo | Simplest option, minimal config |
| **EKS** (Kubernetes) | Managed K8s cluster | Pod security policies, IRSA, network policies | HPA + Karpenter | ~$75-200/mo | Enterprise with existing K8s team |
| **Lambda + API Gateway** | Serverless functions | IAM per function | Infinite | ~$5-20/mo | Low-traffic pilot (cold start risk) |

**Recommendation:** ECS Fargate for most clients. App Runner if client wants simplest possible setup.

#### Terraform Already Supports

| Provider | Compute | In Terraform? | Notes |
|----------|---------|--------------|-------|
| Azure | Container Apps | Yes (default) | `deploy/terraform/azure/main.tf` |
| Azure | App Service | No | Can add via `azurerm_linux_web_app` |
| Azure | AKS | No | Use `infra/helm/` charts instead |
| AWS | ECS Fargate | Yes (default) | `deploy/terraform/aws/main.tf` |
| AWS | App Runner | No | Can add via `aws_apprunner_service` |
| AWS | EKS | No | Use `infra/helm/` charts instead |

#### For Kubernetes Clients (AKS / EKS)

Helm charts are already included:
```bash
# Install ACP Dashboard
helm install acp-dashboard infra/helm/acp-dashboard/ \
  --set image.repository=acpgovernance/acp \
  --set env.ACP_DATABASE_URL=postgresql://... \
  --set env.ACP_REDIS_URL=redis://... \
  --set env.ACP_LICENSE_KEY=...

# Install ACP Gateway (optional)
helm install acp-gateway infra/helm/acp-gateway/ \
  --set env.ACP_DASHBOARD_URL=http://acp-dashboard:3000

# Values files per cloud:
# infra/helm/values/values-azure.yaml
# infra/helm/values/values-aws.yaml
# infra/helm/values/values-gcp.yaml
# infra/helm/values/values-onprem.yaml
```

#### Security Comparison: VM vs Managed

| Concern | VM | Container Apps / Fargate |
|---------|----|-----------------------|
| SSH access | Open (risk) | No SSH — no shell access |
| OS patching | Client responsibility | Cloud provider manages |
| TLS certificates | Manual (certbot) | Auto-managed |
| Network isolation | NSG/Security Groups | VNet injection / VPC task networking |
| Secrets management | `.env` files on disk | Key Vault / Secrets Manager integration |
| Compliance audit | Manual server hardening | Cloud provider attestation (SOC2, ISO) |
| Cost | Fixed (always running) | Pay-per-use (scale to zero possible) |

---

### Database Retention & Cleanup

| Table | Growth rate | Recommended retention | Cleanup |
|-------|-----------|----------------------|---------|
| `audit_log` | ~100 rows/agent/day | 90 days | Cron: DELETE WHERE created_at < NOW() - INTERVAL '90 days' |
| `trace_spans` | ~50 rows/agent/day | 30 days | Cron: DELETE WHERE started_at < NOW() - INTERVAL '30 days' |
| `compliance_scores` | ~10 rows/agent/day | 365 days | Annual archive |
| `drift_snapshots` | ~5 rows/agent/day | 180 days | Semi-annual archive |
| `evolution_runs` | ~1 row/agent/month | Forever | No cleanup needed |
| All other tables | Minimal | Forever | No cleanup needed |

---

## 6. VERIFY LICENSE ANTI-TAMPERING

- [ ] Binary licensing module rejects expired keys
- [ ] Binary licensing module rejects wrong org fingerprint
- [ ] Cannot monkey-patch `is_valid()` to return True
- [ ] Daily phone-home works from binary module
