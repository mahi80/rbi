# ACP Governance Platform — Enterprise Installation Guide

Step-by-step installation for production deployment. Covers all components:
ACP Dashboard, PostgreSQL, Redis, Langfuse, Prometheus, Grafana, SSL, and SSO.

---

## Architecture Overview

```
                    ┌─────────────────────────────────────────┐
                    │           Customer Network              │
                    │                                         │
  Users ──HTTPS──► │  Nginx (SSL termination)                │
                    │    ├── /          → ACP Dashboard :3000 │
                    │    ├── /langfuse  → Langfuse :3100      │
                    │    └── /grafana   → Grafana :3001       │
                    │                                         │
                    │  ACP Dashboard (FastAPI + React)        │
                    │    ├── PostgreSQL :5432                  │
                    │    ├── Redis :6379                       │
                    │    └── Prometheus :9090                  │
                    │                                         │
  AI Agents ──────► │  SDK → govern() → Dashboard API         │
                    └─────────────────────────────────────────┘
```

---

## Option 1: One-Click Docker Compose (Recommended)

**Best for**: Single VM, POC, small-to-medium deployments.

### Prerequisites
- Ubuntu 22.04+ / Amazon Linux 2023 / any Docker-capable OS
- Docker Engine 24+ and Docker Compose V2
- 4GB+ RAM, 2+ vCPU, 20GB disk
- Domain name pointed to the VM IP (for SSL)

### Step 1: Clone and Configure

```bash
git clone https://github.com/mahi80/AgentControl.git
cd AgentControl/deploy/one-click
chmod +x setup.sh
```

### Step 2: Run Setup

```bash
./setup.sh
```

The script will:
1. Check Docker prerequisites
2. Ask for domain name (e.g., `acp.yourcompany.com`)
3. Ask if you want SSL (auto-provisions Let's Encrypt)
4. Generate random secrets (API key, DB password, session key)
5. Write `.env` config file
6. Build and start all containers
7. Wait for health checks
8. Seed default governance policies and templates
9. Print dashboard URL and credentials

### Step 3: Verify

```bash
# Dashboard
curl https://acp.yourcompany.com/health

# API
curl -H "X-API-Key: YOUR_API_KEY" https://acp.yourcompany.com/api/agents
```

### What Gets Deployed

| Service | Port | Description |
|---------|------|-------------|
| ACP Dashboard | 3000 | Governance UI + API (32 active controls, 32 pages) |
| PostgreSQL 16 | 5432 | Database (ACP + Langfuse) |
| Redis 7 | 6379 | Cache, sessions, rate limiting |
| Langfuse | 3100 | Observability, LLM tracing (Q4) |
| Nginx | 80/443 | Reverse proxy + SSL termination |

---

## Option 2: Terraform (Azure)

**Best for**: Azure cloud, managed services, HA deployments.

### Prerequisites
- Azure CLI (`az login` completed)
- Terraform 1.5+
- Azure subscription with Contributor role

### Step 1: Configure

```bash
cd deploy/terraform/azure
cp terraform.tfvars.example terraform.tfvars
```

Edit `terraform.tfvars`:
```hcl
client_name       = "yourcompany"
location          = "centralindia"      # or "eastus", "westeurope"
db_admin_password = "YourSecurePassword123!"
acp_api_key       = "sk-your-random-api-key"

# Optional: Enterprise license (50 agents free without this)
# acp_license_key = "eyJ2IjEx..."

# HA mode (adds zone-redundant PostgreSQL + geo-backup)
db_ha_enabled     = true
```

### Step 2: Deploy

```bash
terraform init
terraform plan    # Review what will be created
terraform apply   # Create infrastructure (~5 minutes)
```

### What Gets Created

| Resource | Type | Purpose |
|----------|------|---------|
| Resource Group | `rg-yourcompany-acp` | Container for all resources |
| PostgreSQL Flexible | `Standard_B1ms` | Database (zone-redundant if HA) |
| Azure Cache Redis | `Basic_C0` | Caching + sessions |
| Container App | `acpgovernance/acp` | Dashboard + SDK |
| Key Vault | — | Secrets management |
| Log Analytics | — | Monitoring + diagnostics |

### Step 3: Get Dashboard URL

```bash
terraform output dashboard_url
terraform output api_key
```

---

## Option 3: Terraform (AWS)

**Best for**: AWS cloud, ECS/Fargate, managed RDS.

### Step 1: Configure

```bash
cd deploy/terraform/aws
cp terraform.tfvars.example terraform.tfvars
```

Edit `terraform.tfvars`:
```hcl
region            = "ap-south-1"        # Mumbai
client_name       = "yourcompany"
db_password       = "YourSecurePassword123!"
acp_api_key       = "sk-your-random-api-key"
acp_image         = "acpgovernance/acp:latest"
db_ha_enabled     = true                # Multi-AZ RDS
```

### Step 2: Deploy

```bash
terraform init
terraform plan
terraform apply   # ~8 minutes
```

### What Gets Created

| Resource | Type | Purpose |
|----------|------|---------|
| VPC | 2 AZs, public + private subnets | Network isolation |
| RDS PostgreSQL | `db.t3.medium` | Database (Multi-AZ if HA) |
| ElastiCache Redis | `cache.t3.micro` | Caching |
| ECS Fargate | — | Container orchestration |
| ALB | — | Load balancer + SSL |
| ECR | — | Container registry |
| CloudWatch Logs | — | Centralized logging |

### Step 3: Get Dashboard URL

```bash
terraform output alb_dns_name
```

---

## Option 4: Helm (Kubernetes)

**Best for**: Existing K8s clusters (EKS, AKS, GKE, on-prem).

### Step 1: Install

```bash
helm install acp infra/helm/acp-dashboard \
  -f infra/helm/values/values-azure.yaml \   # or values-aws.yaml, values-gcp.yaml
  --set database.url="postgresql://user:pass@your-rds:5432/acp" \
  --set redis.url="redis://your-redis:6379/0" \
  --set dashboard.apiKey="sk-your-key" \
  --set ingress.host="acp.yourcompany.com" \
  --set ingress.tls.enabled=true
```

### Step 2: Verify

```bash
kubectl get pods -l app=acp-dashboard
kubectl port-forward svc/acp-dashboard 3000:3000
```

---

## Adding Monitoring Stack (Prometheus + Grafana)

Deploy on a separate VM for production, or alongside ACP for smaller setups.

### Separate VM (Recommended for Production)

```bash
# On monitoring VM:
cd deploy/monitoring
cp .env.example .env
# Edit prometheus.yml — set your ACP dashboard IP
docker compose up -d
```

### SSL for Monitoring

```bash
# Point DNS: monitor.yourcompany.com → monitoring VM IP
sudo apt install -y nginx certbot python3-certbot-nginx
# Configure nginx reverse proxy (see deploy/monitoring/nginx.conf)
sudo certbot --nginx -d monitor.yourcompany.com --non-interactive --agree-tos --email admin@yourcompany.com
```

### Monitoring URLs

| Service | Default Port | Via Nginx |
|---------|-------------|-----------|
| Grafana | 3001 | `https://monitor.yourcompany.com/` |
| Prometheus | 9090 | `https://monitor.yourcompany.com/prometheus/` |
| Langfuse | 3100 | `https://monitor.yourcompany.com/langfuse/` |
| Alertmanager | 9093 | `https://monitor.yourcompany.com/alertmanager/` |

### Grafana Setup

1. Open `https://monitor.yourcompany.com`
2. Login: admin / admin (change on first login)
3. Prometheus datasource is pre-configured
4. Import ACP dashboard: Dashboards → Import → Upload `infra/docker-compose/grafana/dashboards/acp-overview.json`

### Alert Rules (Pre-configured)

| Alert | Trigger | Severity |
|-------|---------|----------|
| ACPDashboardDown | Dashboard unreachable for 2 min | Critical |
| HighBlockRate | >30% governance blocks for 5 min | Warning |
| BudgetExceeded | Agent budget >90% consumed | Warning |
| P1Incident | New P1 incident detected | Critical |

---

## Adding Langfuse (LLM Tracing)

Langfuse captures every LLM call, token usage, cost, and latency for Q4 (Tracing) compliance.

### Connect ACP to Langfuse

Set these environment variables on the ACP Dashboard:

```bash
# In .env or docker-compose environment:
LANGFUSE_HOST=https://monitor.yourcompany.com/langfuse
LANGFUSE_PUBLIC_KEY=pk-lf-xxxxx
LANGFUSE_SECRET_KEY=sk-lf-xxxxx
```

### Create Langfuse API Keys

1. Open `https://monitor.yourcompany.com/langfuse`
2. Create account (first user becomes admin)
3. Settings → API Keys → Create New
4. Copy Public Key and Secret Key into ACP .env

---

## SSO / SAML Authentication

ACP supports 4 authentication methods for enterprise login.

### Option A: Google OAuth (Quickest)

```bash
# In .env:
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-your-secret
OAUTH_REDIRECT_BASE=https://acp.yourcompany.com
ACP_ADMIN_EMAILS=admin@yourcompany.com
```

Get credentials: [Google Cloud Console](https://console.cloud.google.com/apis/credentials)

Add redirect URI: `https://acp.yourcompany.com/auth/google/callback`

### Option B: Microsoft Entra ID (Azure AD)

```bash
# In .env:
MICROSOFT_CLIENT_ID=your-app-id
MICROSOFT_CLIENT_SECRET=your-client-secret
MICROSOFT_TENANT_ID=your-tenant-id
OAUTH_REDIRECT_BASE=https://acp.yourcompany.com
```

Azure Portal → App Registrations → New → Set redirect URI:
`https://acp.yourcompany.com/auth/microsoft/callback`

### Option C: SAML 2.0 (Okta, OneLogin, PingFederate)

```bash
# In .env:
SAML_IDP_ENTITY_ID=https://your-idp.okta.com/abc123
SAML_IDP_SSO_URL=https://your-idp.okta.com/app/abc123/sso/saml
SAML_IDP_CERT=/path/to/idp-certificate.pem
SAML_SP_ENTITY_ID=https://acp.yourcompany.com
SAML_SP_ACS_URL=https://acp.yourcompany.com/auth/saml/callback
```

ACP metadata URL (give to your IdP admin):
`https://acp.yourcompany.com/auth/saml/metadata`

**SAML attribute mapping:**
| SAML Attribute | ACP Field | Required |
|---|---|---|
| `email` or `nameID` | User email | Yes |
| `groups` or `memberOf` | Role mapping | Optional |
| `department` | Business Unit | Optional |

### Option D: OIDC (Generic OpenID Connect)

```bash
# In .env:
OIDC_ISSUER=https://your-idp.com/.well-known/openid-configuration
OIDC_CLIENT_ID=your-client-id
OIDC_CLIENT_SECRET=your-secret
OIDC_REDIRECT_URI=https://acp.yourcompany.com/auth/oidc/callback
```

### Role Mapping

ACP maps SSO users to roles:

| SSO Group/Role | ACP Role | Access |
|---|---|---|
| `acp-admins` | Admin | Full access, policy management |
| `acp-cio` | CIO | Approve agents, view all BUs |
| `acp-bu-heads` | BU Head | Approve agents in their BU |
| (default) | Developer | Submit agents, view own BU |

Configure role mapping:
```bash
# In .env:
ACP_ADMIN_EMAILS=ciso@yourcompany.com,admin@yourcompany.com
ACP_CIO_EMAILS=cio@yourcompany.com
ACP_BU_HEAD_EMAILS=bu-lending@yourcompany.com,bu-wealth@yourcompany.com
```

---

## Post-Installation Checklist

```
[ ] Dashboard accessible at https://your-domain
[ ] Login with SSO working
[ ] API returns agents: curl -H "X-API-Key: KEY" https://your-domain/api/agents
[ ] Grafana shows ACP dashboard metrics
[ ] Langfuse captures traces
[ ] Prometheus targets show UP
[ ] Run seed data: docker exec acp python /app/acp-dashboard/seed_sample_data.py
[ ] Generate test report: Dashboard → Reports → Generate RBI Report
[ ] Onboard first agent: Dashboard → Onboard Agent
[ ] Alert test: docker exec acp curl -X POST localhost:3000/api/incidents -d '{"severity":"P1","title":"test"}'
```

---

## Infrastructure Sizing

| Tier | Agents | Dashboard VM | Database | Redis | Monitoring VM |
|------|--------|-------------|----------|-------|---------------|
| **Pilot** (1-5) | 5 | 2 vCPU, 4GB | Shared | Shared | Not needed |
| **Small** (5-20) | 20 | 2 vCPU, 8GB | db.t3.micro | cache.t3.micro | 2 vCPU, 4GB |
| **Medium** (20-50) | 50 | 4 vCPU, 16GB | db.t3.medium | cache.t3.small | 2 vCPU, 8GB |
| **Large** (50-200) | 200 | 8 vCPU, 32GB | db.r6g.large | cache.r6g.large | 4 vCPU, 16GB |
| **Enterprise** (200+) | Unlimited | K8s (3+ nodes) | RDS Multi-AZ | ElastiCache HA | Dedicated cluster |

---

## Support

Enterprise license and deployment assistance: msb80@gmail.com
