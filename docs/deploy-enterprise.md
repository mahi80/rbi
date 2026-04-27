# ACP — Enterprise Deployment Guide

ACP is **cloud-portable by design**. The same `acpgovernance/acp:v59.5.3-monolith` Docker image runs unchanged on every target below — the difference is purely in the wrapping infrastructure-as-code. Pick the path that matches your organisation's existing platform standard.

---

## Decision matrix — which deployment path?

| If your org uses... | Pick | Why | Approx cost (small/DR) |
|---|---|---|---|
| **Azure** + already runs Container Apps or AKS | [Azure Container Apps](#path-1-azure-container-apps) | Native ACA, scales to zero, simplest Azure-managed | ~$40–60/mo |
| **Azure** + needs full K8s + RBAC + service mesh | [AKS via Helm](#path-5-helm--aks-eks-gke) | Production K8s, multi-pod HA | ~$140/mo |
| **AWS** | [App Runner via CloudFormation](#path-2-aws-app-runner) | Managed equivalent of ACA on AWS | ~$95/mo |
| **GCP** | [Cloud Run via Terraform](#path-3-gcp-cloud-run) | Scales to zero, cheapest at low traffic | ~$25–45/mo |
| **EKS or GKE** already in production | [Helm chart](#path-5-helm--aks-eks-gke) | Same chart as AKS | varies by cluster |
| **On-prem / air-gapped** (RBI prefers this for many REs) | [Docker Compose](#path-4-on-prem--docker-compose) | One Linux host, no cloud | hardware only |
| **Bare-metal Kubernetes** (k3s / OpenShift / Rancher) | [Helm chart](#path-5-helm--aks-eks-gke) | Same chart, embedded Postgres + Redis | hardware only |

All five paths produce **identical functional behaviour** — same controls, same audit trail, same Q chat, same threat-impact detector. The only operational differences are how you supply secrets and how you scale.

---

## Common prerequisites (every path)

1. Generate three secrets and keep them somewhere safe (Key Vault / Secrets Manager / Vault):
   ```bash
   openssl rand -hex 24    # ACP_API_KEY (agent auth)
   openssl rand -hex 32    # ACP_DASHBOARD_SECRET_KEY (session)
   openssl rand -base64 24 # POSTGRES_PASSWORD (16+ chars)
   ```
2. **Optional**: a [Groq](https://console.groq.com) free-tier API key for cloud SLM (Q chat narration). Without it, Q falls back to local Ollama+Gemma if available, or to deterministic intents only.
3. **Optional**: an ACP commercial license key (community tier works without — capped at 50 agents).

---

## Path 1: Azure Container Apps

The recommended **Azure DR target tonight** and the cheapest Azure path long-term. Bicep template at [`deploy/azure/aca.bicep`](../deploy/azure/aca.bicep).

```bash
az deployment group create \
  --resource-group <RG> \
  --template-file deploy/azure/aca.bicep \
  --parameters \
    location=centralindia \
    prefix=acp-dr \
    imageTag=v59.5.3-monolith \
    adminPassword='<strong>' \
    apiKey='<openssl rand -hex 24>' \
    dashboardSecretKey='<openssl rand -hex 32>' \
    groqApiKey='<optional>' \
    replicaCount=1
```

What this provisions:
- Log Analytics workspace
- Container Apps Environment (consumption plan)
- Container App pulling `acpgovernance/acp:v59.5.3-monolith` from Docker Hub
- Azure Database for PostgreSQL Flexible Server (B1ms / Burstable)
- Firewall rule allowing the ACA outbound IP range to reach Postgres

Cost (centralindia, on-demand):
- ACA env: ~$0/mo idle
- ACA replica: ~$15/mo per replica running
- PG Flex B1ms: ~$25/mo
- **Total at single replica: ~$40-60/mo**

Smoke test:
```bash
APP_URL=$(az containerapp show -g <RG> -n acp-dr-app --query 'properties.configuration.ingress.fqdn' -o tsv)
curl -fsk "https://$APP_URL/api/health"   # expect 200
```

---

## Path 2: AWS App Runner

CloudFormation template at [`deploy/aws/apprunner.yaml`](../deploy/aws/apprunner.yaml).

```bash
aws cloudformation create-stack \
  --stack-name acp-dr \
  --template-body file://deploy/aws/apprunner.yaml \
  --parameters \
    ParameterKey=ImageTag,ParameterValue=v59.5.3-monolith \
    ParameterKey=DBPassword,ParameterValue=<strong> \
    ParameterKey=ApiKey,ParameterValue=$(openssl rand -hex 24) \
    ParameterKey=DashboardSecretKey,ParameterValue=$(openssl rand -hex 32) \
    ParameterKey=GroqApiKey,ParameterValue=<optional> \
  --capabilities CAPABILITY_IAM
```

What this provisions:
- VPC + 2 private subnets (1 per AZ) for RDS
- VPC Connector for App Runner → RDS connectivity
- RDS PostgreSQL 16 (db.t4g.micro)
- App Runner service pulling `acpgovernance/acp` from Docker Hub
- Secrets Manager entries for sensitive env vars
- IAM role for App Runner → Secrets Manager

Cost (us-east-1, on-demand):
- App Runner (1 vCPU/2 GB, always-on): ~$50/mo
- RDS db.t4g.micro: ~$13/mo
- VPC + NAT Gateway: ~$32/mo (NAT is the cost driver)
- **Total: ~$95/mo**

To cut cost: replace App Runner with ECS Fargate Spot (~$15/mo) for non-prod / DR-cold workloads if 30 s cold starts are acceptable.

Smoke test:
```bash
APP_URL=$(aws cloudformation describe-stacks --stack-name acp-dr \
  --query 'Stacks[0].Outputs[?OutputKey==`AppUrl`].OutputValue' -o text)
curl -fsk "$APP_URL/api/health"   # expect 200
```

---

## Path 3: GCP Cloud Run

Terraform module at [`deploy/gcp/cloudrun.tf`](../deploy/gcp/cloudrun.tf).

```bash
cd deploy/gcp
terraform init
terraform apply \
  -var "project_id=acp-dr" \
  -var "region=asia-south1" \
  -var "db_password=<strong>" \
  -var "api_key=$(openssl rand -hex 24)" \
  -var "session_key=$(openssl rand -hex 32)" \
  -var "groq_api_key=<optional>"
```

What this provisions:
- VPC + connector
- Cloud SQL for PostgreSQL 16 (db-f1-micro, private IP)
- Secret Manager entries
- Cloud Run v2 service with public ingress
- IAM binding for unauthenticated access

Cost (asia-south1, on-demand):
- Cloud Run (set `min_instance_count=0` for true scale-to-zero): ~$0-15/mo
- Cloud SQL db-f1-micro: ~$10/mo
- VPC Connector: ~$10/mo
- **Total at low traffic: ~$25-45/mo** (the cheapest cloud path)

Smoke test:
```bash
APP_URL=$(terraform output -raw app_url)
curl -fsk "$APP_URL/api/health"   # expect 200
```

---

## Path 4: On-prem / Docker Compose

For RBI-regulated entities that **cannot ship traffic to any public cloud** — the strictest reading of RBI FREE-AI Rec 15 + DPDPA. Many banks default to this.

```bash
cd deploy
cp .env.example .env
# Edit .env — fill in POSTGRES_PASSWORD, ACP_API_KEY, ACP_DASHBOARD_SECRET_KEY
docker compose up -d
docker compose ps   # all healthy
curl http://localhost:3000/api/health
```

Hardware recommendation:
- 4 vCPU, 16 GB RAM, 100 GB SSD (matches Azure B4ms baseline)
- For SLM-on-host (Gemma 3 4B local): add another 8 GB RAM (~3 GB resident)
- For 100+ agents: bump to 8 vCPU, 32 GB RAM

What this brings up:
- `acp-postgres` (Postgres 16-alpine, persistent volume)
- `acp-redis` (Redis 7-alpine, append-only log)
- `ollama` (Gemma 3 4B local SLM — optional, skip if using Groq)
- `acp-google` (the dashboard + API, port 3000)

Production hardening (do BEFORE first agent registration):
- TLS at a reverse proxy in front of `acp-google` (nginx / Caddy / Traefik)
- Strong `ACP_DASHBOARD_SECRET_KEY` (32+ char random, kept in vault)
- Rotate `ACP_API_KEY` every 90 days
- `ACP_THREAT_INTEL_FETCH=1` only if outbound HTTPS to GitHub is allowed
- `ACP_THREAT_AUTO_PAUSE=0` until you've watched detection cycles for a week
- Backup: nightly `pg_dump` to encrypted offsite storage (built-in cron in [scripts/dr-backup.sh](../scripts/dr-backup.sh))

Air-gapped install (no Docker Hub access):
1. On a connected machine: `docker pull acpgovernance/acp:v59.5.3-monolith && docker save -o acp-v59.5.3.tar acpgovernance/acp:v59.5.3-monolith`
2. SCP the tarball + `docker-compose.yml` + `.env` to the air-gapped host
3. `docker load -i acp-v59.5.3.tar && docker compose up -d`

---

## Path 5: Helm — AKS / EKS / GKE / k3s / OpenShift

Single chart at [`charts/acp/`](../charts/acp/) deploys to any standard Kubernetes (1.27+).

```bash
helm install acp ./charts/acp \
  --namespace acp --create-namespace \
  --set secrets.dbPassword='<strong>' \
  --set secrets.apiKey='<openssl rand -hex 24>' \
  --set secrets.sessionKey='<openssl rand -hex 32>' \
  --set-string secrets.groqApiKey='<optional>' \
  --set ingress.host=acp.bank.example
```

What gets deployed (default values):
- 1 × `acp-google` Deployment (1 CPU req / 2 GB mem)
- 1 × `acp-postgres` StatefulSet (embedded mode; opt out via `postgres.embedded=false` to point at managed PG)
- 1 × `acp-redis` Deployment
- Optional `ollama` StatefulSet (set `ollama.enabled=true`)
- Service + Ingress (default class `nginx`)

Per-cloud nudges:

**AKS** — set:
```bash
--set ingress.className=nginx \
--set serviceAccount.annotations."azure\.workload\.identity/client-id"=<client-id>
```

**EKS** — set:
```bash
--set ingress.className=alb \
--set serviceAccount.annotations."eks\.amazonaws\.com/role-arn"=arn:aws:iam::<acct>:role/acp-irsa
```

**GKE** — set:
```bash
--set ingress.className=gce \
--set serviceAccount.annotations."iam\.gke\.io/gcp-service-account"=acp@<project>.iam.gserviceaccount.com
```

**k3s / on-prem** — leave defaults, ensure `nginx-ingress-controller` is installed.

Production: switch `postgres.embedded=false` and point at managed PG (RDS / Cloud SQL / Azure Database for PostgreSQL). Use [External Secrets Operator](https://external-secrets.io/) to wire `secrets.*` from Vault / KMS / Secret Manager.

Smoke test:
```bash
kubectl wait --for=condition=ready pod -l app.kubernetes.io/name=acp -n acp --timeout=300s
kubectl port-forward -n acp svc/acp 8080:80
curl http://localhost:8080/api/health
```

---

## State that needs migrating between deployments

If you're moving from one path to another (e.g., on-prem → ACA, or ACA → AKS), these are the only stateful pieces:

| Table / store | Migration approach |
|---|---|
| Postgres `acp` database | `pg_dump` from source, `psql -f` into target. ~7-50 MB depending on history. Alembic 035 migration auto-applies on first start of new container. |
| `acp-postgres` container volume (if embedded) | If switching to managed PG, dump + restore. If staying embedded, copy the volume. |
| `acp-redis` (heartbeat buffer) | Stateless cache — safe to lose. New container just rebuilds. |
| Ollama model cache | Re-pull `gemma3:4b` on new host (~3 GB download). |
| AEGIS vuln scanner DB | Lives inside Postgres — migrates with the dump. |
| License private key | Keep the same `ACP_LICENSE_KEY` env var; license server validates by domain. |

DR cutover RTO targets:
- ACA / Cloud Run / App Runner → DNS flip in Cloudflare = ~1 min once new path is hot-standby
- Helm on K8s → kubectl-based blue/green = ~2 min
- Docker Compose → manual cutover = ~10 min

---

## Cloud-equivalent service mapping (cheat sheet for proposals)

| ACP needs | Azure | AWS | GCP |
|---|---|---|---|
| Container runtime | Container Apps / AKS | App Runner / ECS Fargate / EKS | Cloud Run / GKE |
| Managed Postgres | Database for PostgreSQL Flexible Server | RDS for PostgreSQL | Cloud SQL for PostgreSQL |
| Managed Redis | Cache for Redis | ElastiCache for Redis | Memorystore for Redis |
| Object storage (DR backups) | Blob Storage | S3 | Cloud Storage |
| Container registry | Container Registry (ACR) | Elastic Container Registry (ECR) | Artifact Registry |
| Secret store | Key Vault | Secrets Manager | Secret Manager |
| Workload identity | Workload Identity / Managed Identity | IAM Roles for Service Accounts (IRSA) | Workload Identity |
| Logs / metrics | Log Analytics + Azure Monitor | CloudWatch | Cloud Logging + Cloud Monitoring |

The ACP image reads everything from env vars. **The only thing that changes between clouds is the wrapping IaC**, not the application.

---

## Verifying conformance after deployment

Independent of the deployment path, run these to verify ACP is operating correctly + RBI FREE-AI conformance is in effect:

```bash
# 1. Health
curl -fsk "$APP_URL/api/health"          # 200

# 2. RBI Rec 14 hard-prereq fires (no AI policy → BLOCK)
curl -sk -X POST "$APP_URL/api/ai/q/onboarding-advice" \
  -H "Content-Type: application/json" \
  -d '{"snapshot":{"bu":"lending"}}' | jq

# 3. RBI Rec 23 inventory exposes
curl -sk -H "X-API-Key: $K" "$APP_URL/api/agents" | jq '.agents | length'

# 4. RBI Rec 19/22 threat-impact scan + Prometheus
curl -sk -X POST -H "X-API-Key: $K" "$APP_URL/api/cyber-risk/threat-impact-scan" | jq
curl -sk "$APP_URL/metrics" | grep acp_threat_impact
```

Full conformance map: [docs/rbi-free-ai-conformance.md](rbi-free-ai-conformance.md).

---

## Choosing for production (post-DR-pilot)

After running ACA-as-DR (Path 1) for ~30 days as the test environment:

| If DR survived a real incident | Move prod to | Why |
|---|---|---|
| Yes, no surprises, cost was fine | **Azure Container Apps** (Path 1) at higher tier | You've validated it. Just bump replica count + size. |
| Yes, but you need on-prem for compliance | **Docker Compose** (Path 4) on a Linux host | Same image, no cloud egress. |
| Yes, but you need K8s for org standardisation | **Helm on AKS** (Path 5) | Same chart, native K8s deployment. |
| No, ACA had quirks (cold starts, networking, etc.) | **Helm on AKS** with `replicaCount=2` | More operational control, multi-pod HA. |

There is no wrong answer. The portability of the underlying image means switching paths later is 1-2 hours of work, not a re-architecture.

---

## Document references

- [RBI FREE-AI conformance map](rbi-free-ai-conformance.md) — per-recommendation coverage with file paths and live commands.
- [Bicep template](../deploy/azure/aca.bicep) — Azure Container Apps source.
- [CloudFormation template](../deploy/aws/apprunner.yaml) — AWS App Runner source.
- [Terraform module](../deploy/gcp/cloudrun.tf) — GCP Cloud Run source.
- [Helm chart](../charts/acp/) — Kubernetes source.
- [docker-compose.yml](../deploy/docker-compose.yml) — On-prem source.

_Last refreshed: 2026-04-27, against `acpgovernance/acp:v59.5.3-monolith`._
