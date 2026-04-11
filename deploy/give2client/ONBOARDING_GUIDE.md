# ACP Governance — Client Onboarding Guide

## Prerequisites

Before you begin, ensure you have:
- [ ] License key and API key (provided by ACP team)
- [ ] Azure or AWS account with admin access
- [ ] Docker and Docker Compose installed (for local/VM deployment)
- [ ] Terraform >= 1.5 (for cloud deployment)
- [ ] Python >= 3.10
- [ ] Your AI agent source code (LangGraph, CrewAI, Azure AI, Bedrock, etc.)
- [ ] LLM API keys (Azure OpenAI / Anthropic Claude / OpenAI)

---

## Step 1: Scan Your Agent Code

```bash
# Install the ACP SDK
pip install -e ./acp-sdk

# Scan your agent codebase — auto-detects framework and integration points
acp-scan /path/to/your/agent/code -o scan-report.json
```

The scanner will output:
- Framework detected (LangGraph, CrewAI, Azure AI, Bedrock, Databricks, etc.)
- Exact file and line number where `govern()` should be inserted
- Recommended configuration (budget, tier, agent name)

## Step 2: Apply Governance

```bash
# Preview changes first (safe — no files modified)
acp-apply scan-report.json --dry-run --bu your-team --budget 2.0

# Apply for real
acp-apply scan-report.json \
  --bu your-team \
  --budget 2.0 \
  --tier TIER_2 \
  --dashboard-url http://your-dashboard:3000 \
  --api-key your-api-key
```

This automatically:
1. Inserts `from acp import govern` + `govern(compiled, ...)` in your code
2. Generates `.env.acp` with configuration
3. Adds `acp-sdk` to your dependencies

## Step 3: Configure Environment

```bash
# Copy the env template
cp deploy/give2client/env.example .env
```

Edit `.env` and fill in:
1. **ACP_LICENSE_KEY** — paste the key provided by ACP team
2. **ACP_DATABASE_URL** — your PostgreSQL connection string
3. **ACP_REDIS_URL** — your Redis connection string
4. **ACP_DASHBOARD_SECRET_KEY** — generate a random string
5. **LLM keys** — Azure OpenAI, Claude, or OpenAI API keys
6. **Agent config** — business unit, budget, tier

## Step 4: Deploy Infrastructure

### Option A: Docker Compose (VM / Local)

```bash
cd deploy/docker
cp ../../.env .env
docker compose -f docker-compose.client.yml up -d
```

### Option B: Azure (Terraform)

```bash
cd deploy/terraform/azure
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars: client_name, db_password, acp_license_key, LLM keys

terraform init
terraform plan      # Review what will be created
terraform apply     # Create: Resource Group, PostgreSQL, Container App, Key Vault
```

### Option C: AWS (Terraform)

```bash
cd deploy/terraform/aws
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars

terraform init
terraform plan
terraform apply     # Create: VPC, RDS, ECS Fargate, ALB
```

## Step 5: Run Database Migration

```bash
cd acp-dashboard
alembic upgrade head    # Creates all 17 tables
```

## Step 6: Start Your Agent

Restart your AI application. On startup:
1. ACP SDK validates your license key
2. Agent auto-registers with the governance dashboard
3. All 24 controls activate
4. Heartbeats start (every 10 seconds)
5. Agent appears in the dashboard "Active Agents" table

## Step 7: Verify

```bash
# Check dashboard health
curl http://your-dashboard:3000/health

# Check your agent is registered
curl http://your-dashboard:3000/api/agents

# Check compliance (6 frameworks)
curl http://your-dashboard:3000/api/compliance

# Check RBI checklist (77 sub-controls)
curl http://your-dashboard:3000/api/compliance/rbi/checklist
```

Open the dashboard in your browser to see:
- 6 compliance score circles (EU AI Act, GDPR, OWASP, RBI, NIST, UK)
- 24 control status indicators
- Real-time audit log
- RBI 77 sub-control checklist with evidence tracking

---

## What Gets Activated

| Control | What it does | Active by default |
|---------|-------------|------------------|
| Q1 Loop Guard | Stops runaway agents (iteration + token + cost limits) | Always |
| Q6 Autonomy | TIER_2 requires approval for write actions | Always |
| Q8 Security | Blocks SQL injection, credential leakage, PII | Always |
| Q11 Cost | 3-tier budget enforcement (warn → pause → block) | Always |
| Q13 Compliance | 6 regulatory framework tracking | Always |
| Q14 Fairness | Bias detection across protected groups | Config |
| Q23 Red Team | Adversarial testing (OWASP LLM Top 10) | Config |
| ... | +17 more controls | See docs |

## Autonomy Tiers

| Tier | Behavior | Use Case |
|------|----------|----------|
| TIER_1 | Read-only, auto-approved | Analytics, search, reporting |
| TIER_2 | Write actions require dashboard approval | Transactions, data updates |
| TIER_3 | Full autonomy with audit trail | Admin operations |

---

## RBI FREE-AI Compliance

The dashboard includes a dedicated RBI compliance section:
- **77 sub-control checklist** — mark status, add evidence, assign owners
- **Pre-deployment approval gate** — 10-item risk assessment before go-live
- **Consumer protection** — AI disclosure, complaint tracking, opt-out
- **Auditor export** — download compliance data as JSON
- **8 process templates** — board oversight, ethics committee, training, etc.

---

## Support

- Email: support@acpgovernance.com
- License portal: https://admin.acpgovernance.com
- Documentation: See `docs/` directory
