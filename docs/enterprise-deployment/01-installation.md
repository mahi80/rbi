# Installation Guide

Five ways to install ACP, from simplest to most secure.

---

## Prerequisites

- Python 3.10+ (for SDK)
- Docker (for gateway + dashboard containers)
- An LLM provider key (Anthropic, OpenAI, Azure OpenAI, or Databricks)
- An ACP license key (contact sales@acp-governance.dev)

---

## Option A: pip Install (Fastest)

Best for: Developer laptops, quick testing, single-agent setups.

```bash
pip install acp-sdk
```

Then in your Python code:

```python
from acp import ACPConfig, ACPGuard
config = ACPConfig(agent_name="my-agent", ...)
guard = ACPGuard(config)
```

To also run the dashboard:

```bash
git clone https://github.com/mahi80/ACP_governance_framework-.git
cd acp-platform/acp-dashboard
pip install -r requirements.txt
python app.py
# Dashboard at http://localhost:3000
```

---

## Option B: Docker Compose (Recommended for Teams)

Best for: Team environments, POC deployments, small-medium scale.

Starts: ACP Gateway + Dashboard + PostgreSQL + Redis + Qdrant

```bash
git clone https://github.com/mahi80/ACP_governance_framework-.git
cd acp-platform/infra/docker-compose

# Configure
cp .env.example .env
nano .env   # Add: ACP_LICENSE_KEY, LLM provider key, webhook URLs

# Start all services
docker compose up -d

# Verify
curl http://localhost:8080/health   # Gateway
curl http://localhost:3000/health   # Dashboard
```

Services started:

| Service | Port | Purpose |
|---------|------|---------|
| acp-gateway | 8080 | MCP governance proxy |
| acp-dashboard | 3000 | Web UI (approvals, review, monitoring) |
| postgresql | 5432 | Audit logs, consent, assessments |
| redis | 6379 | Session state, loop counts, cost tracking |
| qdrant | 6333 | Vector DB for Mem0 agent memory |

---

## Option C: Kubernetes / Helm (Enterprise Scale)

Best for: Production, 50+ agents, HA requirements, multi-BU.

### Step 1: Set up infrastructure

```bash
# Using Terraform (pick your cloud)
cd acp-platform/infra/terraform/aws    # or azure, gcp, on-prem
terraform init
terraform apply -var="db_password=your-secure-password"
```

### Step 2: Deploy ACP services

```bash
# Build and push Docker images
docker build -t your-registry/acp-gateway:0.1.0 ./acp-gateway
docker build -t your-registry/acp-dashboard:0.2.0 ./acp-dashboard
docker push your-registry/acp-gateway:0.1.0
docker push your-registry/acp-dashboard:0.2.0

# Deploy via Helm
cd acp-platform/infra/helm

# Pick your cloud values file
helm install acp-gw acp-gateway/ -f values/values-aws.yaml      # AWS
helm install acp-gw acp-gateway/ -f values/values-azure.yaml     # Azure
helm install acp-gw acp-gateway/ -f values/values-gcp.yaml       # GCP
helm install acp-gw acp-gateway/ -f values/values-onprem.yaml    # On-prem

helm install acp-ui acp-dashboard/ -f values/values-aws.yaml
```

### Step 3: Verify

```bash
kubectl get pods -n acp
# acp-gateway-xxx   Running
# acp-dashboard-xxx Running

kubectl port-forward svc/acp-gateway 8080:8080
curl http://localhost:8080/health
```

---

## Option D: Cloud Terraform (AWS / Azure / Databricks)

Best for: Enterprise customers, full cloud deployment, `terraform apply` to production.

Terraform creates the complete ACP stack: VPC/VNet, PostgreSQL, Redis, load balancer, and 3 EC2/VM instances (dashboard, gateway, license server).

### AWS

```bash
cd acp-platform/infra/terraform/aws
terraform init
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="acp_license_secret=your-secret" \
  -var="acp_admin_key=your-admin-key"

# Output: ALB DNS, RDS endpoint, instance IDs
terraform output alb_dns_name
```

### Azure

```bash
cd acp-platform/infra/terraform/azure
terraform init
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="admin_ssh_public_key=$(cat ~/.ssh/id_rsa.pub)"

# Output: App Gateway IP, PostgreSQL FQDN, VM IPs
terraform output dashboard_url
```

### Databricks (add-on)

Adds ACP governance to an existing Databricks workspace. Requires a running ACP Gateway.

```bash
cd acp-platform/infra/terraform/databricks
terraform init
terraform apply \
  -var="databricks_host=https://your-workspace.cloud.databricks.com" \
  -var="databricks_token=dapi..." \
  -var="acp_gateway_url=https://gateway.acpgovernance.com" \
  -var="acp_license_key=your-key"
```

Creates: Unity Catalog (per-BU), secret scopes, governed cluster policy, MLflow experiments, job templates.

See `infra/terraform/README.md` for full variable reference and sizing guide.

---

## Option E: Air-Gapped (No Internet)

Best for: Government, defense, banking, highly regulated environments.

### On a connected machine:

```bash
cd acp-platform/infra/air-gapped
chmod +x package.sh
./package.sh
# Creates: acp-airgap-bundle.tar.gz (~500MB)
```

### Transfer to air-gapped network:

Copy `acp-airgap-bundle.tar.gz` via USB, tape, or secure file transfer.

### On the air-gapped machine:

```bash
chmod +x load.sh
./load.sh
# Loads Docker images, installs Python packages

# If you have Harbor registry:
export HARBOR_REGISTRY=harbor.internal:5000
./load.sh   # Pushes images to Harbor
```

### For LLM without internet:

Use an on-premises model server:

```bash
# Option 1: vLLM
pip install vllm
vllm serve meta-llama/Meta-Llama-3-70B-Instruct --port 8000

# Option 2: Ollama
ollama serve
ollama pull llama3:70b

# Option 3: Text Generation Inference (TGI)
docker run -p 8080:80 ghcr.io/huggingface/text-generation-inference:latest \
  --model-id meta-llama/Meta-Llama-3-70B-Instruct

# Then set in .env:
OPENAI_API_KEY=not-needed
OPENAI_API_BASE=http://localhost:8000/v1   # Point at local model
```

---

## Post-Installation Checklist

- [ ] License key set in `.env` (`ACP_LICENSE_KEY`)
- [ ] LLM provider key set (at least one: Anthropic, OpenAI, Azure, Databricks)
- [ ] Dashboard accessible at port 3000
- [ ] Gateway accessible at port 8080 (if using MCP proxy)
- [ ] Health check passes: `curl http://localhost:3000/health`
- [ ] Can log in to dashboard (local user or OAuth)
- [ ] Can add an agent via "+ Add Agent" form
- [ ] Webhook URL configured (Slack, Teams, or ServiceNow)

---

## Next Steps

1. [Configure environment variables](./02-configuration.md)
2. [Onboard your first agent](./03-agent-onboarding.md)
3. [Set up monitoring](./04-operations.md)
