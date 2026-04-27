# New Client Onboarding Guide

End-to-end guide for deploying ACP governance for a new client. Covers infrastructure provisioning, platform setup, first agent deployment, and go-live verification.

**Timeline**: 1-2 days for infrastructure + first agent. 1-2 weeks for full rollout with multiple BUs.

---

## Prerequisites

Before starting, ensure the client has:

| Requirement | Details |
|-------------|---------|
| Cloud account | AWS, Azure, GCP, or on-prem Kubernetes |
| LLM provider | API key for at least one: Anthropic (Claude), OpenAI, Azure OpenAI, or Databricks |
| ACP license key | Contact sales@acp-governance.dev or use the license admin dashboard |
| Domain name | For dashboard access (e.g., `acp.clientname.com`) |
| SSL certificate | Let's Encrypt (free) or corporate CA |
| VM or container host | For running dashboard + gateway |
| PostgreSQL database | Existing RDS/Azure PostgreSQL or provision new (see below) |

### Team Roles

| Role | What They Do | Time Needed |
|------|-------------|-------------|
| DevOps / Cloud Engineer | Provision infrastructure, deploy containers | Day 1-2 |
| Agent Developer | Wrap agents with ACP SDK, add heartbeat | Day 2-3 |
| Security / Compliance | Review network, data flow, access controls | Day 1 (parallel) |
| Business Admin | Configure policies, approval workflows, notification channels | Day 3+ |

---

## Step 1: Choose Your Deployment

| Scale | Agents | Recommended Option | Guide |
|-------|--------|--------------------|-------|
| POC / Demo | 1-5 | Docker Compose on a single VM | [Option A below](#option-a-single-vm-docker-compose) |
| Small-Medium | 5-50 | VM + managed PostgreSQL | [Option B below](#option-b-vm--managed-postgresql) |
| Enterprise | 50+ | Kubernetes + Helm + managed services | See [enterprise-deployment/01-installation.md](enterprise-deployment/01-installation.md) |
| Air-Gapped | Any | Offline bundle | See [enterprise-deployment/01-installation.md](enterprise-deployment/01-installation.md) |

---

## Option A: Single VM (Docker Compose)

Best for POC, demos, and small teams. Everything on one VM.

### Provision the VM

**AWS:**
```bash
# t3.medium (2 vCPU, 4GB RAM) is sufficient for up to 20 agents
aws ec2 run-instances \
  --image-id ami-0c02fb55956c7d316 \
  --instance-type t3.medium \
  --key-name your-key \
  --security-group-ids sg-xxxxx \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=acp-platform}]'
```

**Azure:**
```bash
az vm create \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --name acp-platform \
  --image Ubuntu2204 \
  --size Standard_B2s \
  --admin-username azureuser \
  --generate-ssh-keys
```

### Install and Start

```bash
# SSH into VM
ssh -i your-key.pem ec2-user@<VM_IP>  # AWS
ssh azureuser@<VM_IP>                   # Azure

# Install Docker
sudo yum install -y docker git  # Amazon Linux
sudo apt install -y docker.io docker-compose git  # Ubuntu

sudo systemctl start docker
sudo usermod -aG docker $USER
newgrp docker

# Clone and start
git clone https://github.com/mahi80/ACP_governance_framework-.git
cd acp-platform/infra/docker-compose

# Configure
cp ../../.env.example .env
nano .env
# Set: ACP_LICENSE_KEY, ANTHROPIC_API_KEY (or your LLM provider), SECRET_KEY
# Set: ACP_SEED_DEMO=false (production — no fake data)

# Start all services (PostgreSQL, Redis, Qdrant, Dashboard, Gateway)
docker compose up -d

# Verify
curl http://localhost:3000/health  # Dashboard
curl http://localhost:8080/health  # Gateway
```

Docker Compose includes its own PostgreSQL. Data persists via Docker volumes.

---

## Option B: VM + Managed PostgreSQL

Best for production. Uses cloud-managed PostgreSQL for reliability, backups, and persistence.

### Step 1: Provision Database

**AWS (add to existing RDS or create new):**

If you already have an RDS instance:
```bash
# Connect and create a new database
psql -h <YOUR_RDS_HOSTNAME> -U acpadmin -d postgres
CREATE DATABASE acp_dashboard;
```

If you need a new RDS instance:
```bash
aws rds create-db-instance \
  --db-instance-identifier acp-dashboard-db \
  --db-instance-class db.t3.micro \
  --engine postgres \
  --engine-version 16 \
  --master-username acpadmin \
  --master-user-password <YOUR_PASSWORD> \
  --allocated-storage 20

# Wait for instance to be available
aws rds wait db-instance-available --db-instance-identifier acp-dashboard-db

# Get the endpoint
aws rds describe-db-instances --db-instance-identifier acp-dashboard-db \
  --query 'DBInstances[0].Endpoint.Address' --output text
```

**Azure:**
```bash
# Create PostgreSQL Flexible Server (~$15/month)
az postgres flexible-server create \
  --name acp-dashboard-db \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --location <YOUR_REGION> \
  --admin-user acpadmin \
  --admin-password <YOUR_PASSWORD> \
  --sku-name Standard_B1ms \
  --storage-size 32 \
  --version 16

# Allow VM access
az postgres flexible-server firewall-rule create \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --name acp-dashboard-db \
  --rule-name AllowVM \
  --start-ip-address <VM_IP> \
  --end-ip-address <VM_IP>

# Create database
az postgres flexible-server db create \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --server-name acp-dashboard-db \
  --database-name acp_dashboard
```

### Step 2: Deploy Dashboard

```bash
# SSH into your VM
cd acp-platform/acp-dashboard
pip install -r requirements.txt

# Set environment
cat > /opt/acp-env.sh << 'EOF'
# Database (PostgreSQL)
export ACP_DATABASE_URL=postgresql://acpadmin:<PASSWORD>@<DB_HOSTNAME>:5432/acp_dashboard
export ACP_SEED_DEMO=false

# LLM Provider (at least one)
export ANTHROPIC_API_KEY=sk-ant-xxxxx
# export OPENAI_API_KEY=sk-xxxxx

# License
export ACP_LICENSE_KEY=ACP-PRO-CLIENT-xxxxx

# Dashboard
export ACP_DASHBOARD_SECRET_KEY=$(openssl rand -hex 32)
export ACP_DASHBOARD_PORT=3000

# OAuth (optional — see docs/oauth-setup.md)
# export GOOGLE_CLIENT_ID=xxxxx
# export MICROSOFT_CLIENT_ID=xxxxx
EOF

source /opt/acp-env.sh

# Start dashboard (tables auto-created on first run)
python app.py
# Or use systemd for production — see "Running as a Service" below
```

### Step 3: Set Up Reverse Proxy (Nginx + SSL)

```bash
sudo yum install -y nginx  # Amazon Linux
sudo apt install -y nginx  # Ubuntu

# Install certbot for free SSL
sudo yum install -y certbot python3-certbot-nginx  # Amazon Linux
sudo apt install -y certbot python3-certbot-nginx   # Ubuntu

# Configure Nginx
sudo tee /etc/nginx/conf.d/acp.conf << 'EOF'
server {
    listen 80;
    server_name acp.clientname.com;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF

sudo nginx -t && sudo systemctl restart nginx

# Get SSL certificate
sudo certbot --nginx -d acp.clientname.com
```

### Running as a Service (systemd)

```bash
sudo tee /etc/systemd/system/acp-dashboard.service << 'EOF'
[Unit]
Description=ACP Governance Dashboard
After=network.target

[Service]
User=ec2-user
WorkingDirectory=/home/ec2-user/acp-platform/acp-dashboard
EnvironmentFile=/opt/acp-env.sh
ExecStart=/usr/bin/python3 app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable acp-dashboard
sudo systemctl start acp-dashboard
sudo systemctl status acp-dashboard
```

---

## Step 2: Configure the Dashboard

Once the dashboard is running, open it in your browser.

### 2.1 Set Up Authentication (Optional)

For Google or Microsoft SSO, follow [docs/oauth-setup.md](oauth-setup.md). Set these environment variables:

```bash
# Google
GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxxx
OAUTH_REDIRECT_BASE=https://acp.clientname.com

# Microsoft Entra ID
MICROSOFT_CLIENT_ID=xxxxx
MICROSOFT_CLIENT_SECRET=xxxxx
MICROSOFT_TENANT_ID=xxxxx
```

### 2.2 Configure Global Policies

The dashboard ships with 30 default safety policies (SQL injection, credential exposure, PII protection, infrastructure safety). These are active by default.

To add client-specific policies:

1. Open dashboard > **Global Policies** tab
2. Type a policy in plain English (e.g., "All procurement above Rs.10L needs approval")
3. Select severity: Warning, Critical, or Block
4. Click **Generate Policy** (uses LLM to create enforcement patterns)
5. Review generated patterns > **Save Policy**

### 2.3 Configure Notifications

1. Open dashboard > **Notifications** tab
2. Set up channels:
   - **Slack**: Paste webhook URL
   - **Microsoft Teams**: Paste webhook URL
   - **Email**: Configure SMTP settings
   - **Telegram**: Set bot token + chat ID
3. Set business hours (off-hours access is flagged as suspicious)
4. Choose which channels trigger for Critical vs Warning events

---

## Step 3: Deploy the First Agent

### 3.1 Register in Dashboard

1. Open dashboard > click **"+ Add Agent"**
2. Fill in:
   - **Name**: `procurement-agent` (or your agent's name)
   - **BU**: `treasury` (business unit)
   - **Framework**: `LangGraph` (or CrewAI, Databricks, etc.)
   - **Autonomy**: `TIER_2 (Supervised)` (recommended for initial deployment)
   - **Cost Budget**: `$1.00` (adjust per use case)
   - **Max Iterations**: `15`
   - **Require Approval**: Yes
3. Click **Register** and note the `agent_id`

### 3.2 Add ACP SDK to Agent Code

```bash
pip install acp-sdk
```

**1-line integration (recommended):**

```python
from acp import govern

# LangGraph
graph = govern(graph, "procurement-agent", bu="treasury", budget=1.0)

# CrewAI
crew = govern(crew, "procurement-crew", bu="treasury", budget=2.0)

# Any agent
agent = govern(agent, "my-agent")
```

All 33 active governance controls (Q1-Q36) active automatically. Config from args or env vars.

**Decorator pattern (zero change to existing code):**

```python
from acp import governed

@governed("procurement-agent", bu="treasury", budget=1.0)
def build_agent():
    # Your existing agent code — unchanged
    return graph.compile()
```

**Advanced (full control per tool call):**

```python
from acp import ACPConfig, ACPGuard, LoopGuardConfig, CostConfig, AutonomyConfig, AutonomyTier, TenantConfig

config = ACPConfig(
    agent_name="procurement-agent",
    loop_guard=LoopGuardConfig(max_iterations=15, token_budget=50000),
    cost=CostConfig(budget_per_task_usd=1.0),
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="treasury"),
)
guard = ACPGuard(config)
guard.pre_tool_call("sap_create_po", args={"amount": 225000}, user_role="manager")
guard.post_tool_call("sap_create_po", result={"po_id": "PO-001"}, cost_usd=0.01)
```

### 3.3 Add Heartbeat (Live Metrics)

Sends metrics to dashboard every 30 seconds:

```python
import httpx, threading, time

DASHBOARD_URL = "https://acp.clientname.com"
AGENT_ID = "agent_procurement_agent_abc123"  # From registration

def heartbeat():
    while True:
        try:
            metrics = guard.get_metrics()
            httpx.post(f"{DASHBOARD_URL}/api/agents/{AGENT_ID}/heartbeat", json={
                "iterations": metrics["iterations"],
                "cost_usd": metrics["cost_usd"],
                "tool_calls": metrics["tool_calls"],
                "status": "active",
            }, timeout=5)
        except Exception:
            pass
        time.sleep(30)

threading.Thread(target=heartbeat, daemon=True).start()
```

---

## Step 4: Verify Everything Works

Run this checklist after deployment:

### Infrastructure

- [ ] Dashboard health check: `curl https://acp.clientname.com/health` returns 200
- [ ] Dashboard logs show `[DB] Connected: postgresql (persistent)` (not sqlite)
- [ ] SSL certificate valid: `curl -vI https://acp.clientname.com 2>&1 | grep "SSL certificate verify ok"`

### Agent Registration

- [ ] Register a test agent via dashboard UI
- [ ] Agent appears in the Agents tab with status "idle"
- [ ] Start the agent > status changes to "active" with live metrics

### Governance Controls

- [ ] Agent heartbeat updates metrics every 30 seconds in dashboard
- [ ] Trigger a content violation (e.g., agent outputs `DROP TABLE`) > appears in Content Violations tab
- [ ] Trigger cost budget limit > agent pauses or stops
- [ ] TIER_2 approval request appears in Approvals tab > approve/reject works

### Persistence

- [ ] Restart the dashboard service
- [ ] All agents, sessions, policies, and violations still visible (PostgreSQL, not lost)
- [ ] `ACP_SEED_DEMO=false` confirmed (no fake demo data)

### Notifications (if configured)

- [ ] Trigger a critical event > notification arrives on configured channel (Slack, Teams, Email)

---

## Step 5: Multi-BU Setup (Optional)

For clients with multiple business units (e.g., Treasury, Manufacturing, ABCL):

### Business Unit Isolation

Each BU has separate cost budgets, approval queues, and agent registrations:

```python
# Agent for Treasury
config_treasury = ACPConfig(
    agent_name="procurement-agent",
    tenant=TenantConfig(business_unit="treasury"),
    cost=CostConfig(budget_per_task_usd=2.0),
)

# Agent for Manufacturing
config_manufacturing = ACPConfig(
    agent_name="quality-inspector",
    tenant=TenantConfig(business_unit="manufacturing"),
    cost=CostConfig(budget_per_task_usd=0.5),
)
```

Dashboard filters by BU — each team sees only their agents, approvals, and costs.

### Kubernetes Namespace Isolation (Enterprise)

For enterprise deployments, Terraform creates per-BU namespaces:

```
acp-treasury    — Treasury agents only
acp-manufacturing   — Manufacturing agents only
acp-abcl        — ABCL agents only
```

See [enterprise-deployment/01-installation.md](enterprise-deployment/01-installation.md) for Helm-based multi-BU deployment.

---

## Cost Estimation

| Component | AWS | Azure | Notes |
|-----------|-----|-------|-------|
| VM (dashboard + agents) | t3.medium: ~$30/month | B2s: ~$30/month | Handles 20+ agents |
| Managed PostgreSQL | db.t3.micro: ~$15/month | B1ms: ~$15/month | Or use existing RDS ($0 extra) |
| Domain + SSL | Route 53: $0.50/month + Let's Encrypt: free | DNS zone: $0.50/month + Let's Encrypt: free | |
| LLM API calls | Varies by provider | Varies by provider | Per-agent cost tracked in dashboard |
| **Total platform** | **~$45-50/month** | **~$45-50/month** | Excludes LLM API costs |

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Dashboard shows "sqlite" in logs | `ACP_DATABASE_URL` not set — add to env file and restart |
| Tables not created | Dashboard auto-creates on startup — check PostgreSQL connectivity |
| Agent not appearing in dashboard | Check heartbeat URL and agent_id match. Verify network allows VM → dashboard connection |
| OAuth redirect error | Set `OAUTH_REDIRECT_BASE=https://your-domain.com` (must match domain, not localhost) |
| Demo data appearing | Set `ACP_SEED_DEMO=false` and restart dashboard |
| High latency on dashboard | Check PostgreSQL connection pool — dashboard uses `pool_pre_ping=True` to handle stale connections |
| SSL certificate issues | Run `sudo certbot renew` — check cron job exists for auto-renewal |

---

## What's Next

| Next Step | Guide |
|-----------|-------|
| Configure all environment variables | [02-configuration.md](enterprise-deployment/02-configuration.md) |
| Onboard more agents | [03-agent-onboarding.md](enterprise-deployment/03-agent-onboarding.md) |
| Set up LLM observability (Langfuse) | [langfuse-setup.md](langfuse-setup.md) |
| OAuth authentication | [oauth-setup.md](oauth-setup.md) |
| Day-2 monitoring and operations | [agent-management-guide.md](agent-management-guide.md) |
| Compliance and EU AI Act alignment | [compliance/](compliance/) |
| Framework-specific adapters | [framework-guides/](framework-guides/) |
