# ACP Terraform Infrastructure

Production-ready Infrastructure-as-Code for deploying the ACP Governance Platform on AWS, Azure, or Databricks.

## Architecture

```
terraform/
  aws/          # VPC + RDS + ElastiCache + ALB + 3 EC2 instances
  azure/        # VNet + PostgreSQL Flexible + Redis + App Gateway + 3 VMs
  databricks/   # Unity Catalog + Secret Scope + Cluster Policy + Jobs
  modules/      # Reusable modules (networking, database, cache, storage, kubernetes)
```

Each cloud configuration deploys:
- **ACP Dashboard** (port 3000) — Governance UI with PostgreSQL backend
- **ACP Gateway** (port 8080) — MCP-native policy enforcement proxy
- **ACP License Server** (port 4000/4001) — RSA-4096 license management
- **PostgreSQL 16** — Two databases: `acp_dashboard` + `acp_licenses`
- **Redis 7** — Gateway session cache
- **Load Balancer** — SSL termination + host/path-based routing

## Quick Start

### AWS

```bash
cd infra/terraform/aws
terraform init
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="acp_license_secret=your-license-secret" \
  -var="acp_admin_key=your-admin-key"
```

### Azure

```bash
cd infra/terraform/azure
terraform init
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="admin_ssh_public_key=$(cat ~/.ssh/id_rsa.pub)" \
  -var="acp_license_secret=your-license-secret"
```

### Databricks (add-on)

Requires a running ACP Gateway. Deploys governance controls into your Databricks workspace:

```bash
cd infra/terraform/databricks
terraform init
terraform apply \
  -var="databricks_host=https://your-workspace.cloud.databricks.com" \
  -var="databricks_token=dapi..." \
  -var="acp_gateway_url=https://gateway.acpgovernance.com" \
  -var="acp_license_key=your-key"
```

## State Management

For production, configure remote state:

**AWS:**
```hcl
terraform {
  backend "s3" {
    bucket = "your-terraform-state"
    key    = "acp/terraform.tfstate"
    region = "us-east-1"
  }
}
```

**Azure:**
```hcl
terraform {
  backend "azurerm" {
    resource_group_name  = "terraform-state-rg"
    storage_account_name = "tfstateacp"
    container_name       = "tfstate"
    key                  = "acp.tfstate"
  }
}
```

## Environment Sizing

| Resource | Dev | Production |
|----------|-----|------------|
| EC2/VM | t3.small / B2s | t3.medium / B4ms |
| RDS/PostgreSQL | db.t3.micro / B1ms | db.t3.medium / GP_Standard_D2s_v3 |
| Redis | cache.t3.micro / Basic C0 | cache.t3.small / Standard C1 |
| Multi-AZ DB | No | Yes |
| ALB/App GW | Single | Yes |

## Security

- All database passwords are `sensitive` Terraform variables
- EC2 instances use IAM instance profiles (SSM for remote access, no SSH keys needed)
- Databases are in private subnets, not publicly accessible
- Redis requires TLS 1.2+ (Azure), VPC-only access (AWS)
- S3/Blob storage uses server-side encryption + versioning
