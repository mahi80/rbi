# ACP on Azure

Deploys the full ACP Governance Platform on Azure using Linux VMs, PostgreSQL Flexible Server, Azure Cache for Redis, and Application Gateway.

## Prerequisites

- Azure CLI logged in (`az login`)
- Terraform >= 1.5
- SSH public key for VM access

## Deploy

```bash
terraform init
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="admin_ssh_public_key=$(cat ~/.ssh/id_rsa.pub)"
```

With all options:
```bash
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="admin_ssh_public_key=$(cat ~/.ssh/id_rsa.pub)" \
  -var="resource_group_name=rg-acp-prod" \
  -var="location=uksouth" \
  -var="acp_license_secret=my-license-secret" \
  -var="acp_admin_key=my-admin-key" \
  -var="domain_name=acpgovernance.com"
```

## What Gets Created

| Resource | Service | Details |
|----------|---------|---------|
| Resource Group | Organization | All resources grouped |
| VNet | Networking | 10.0.0.0/16 with app, data, appgw subnets |
| PostgreSQL Flexible | Database | v16, B_Standard_B1ms, 2 databases |
| Azure Cache | Redis | Basic C0, TLS 1.2 |
| Storage Account | Audit Logs | Versioned, encrypted |
| Linux VMs x3 | Compute | Dashboard, License Server, Gateway |
| App Gateway | Load Balancer | Path-based routing, SSL ready |
| NSGs x2 | Security | App ports + DB isolation |

## Post-Deploy

1. Get public IPs: `terraform output dashboard_public_ip`
2. SSH into VMs: `ssh azureuser@<public_ip>`
3. Access dashboard: `terraform output dashboard_url`

## Teardown

```bash
terraform destroy \
  -var="db_password=x" \
  -var="admin_ssh_public_key=x"
```
