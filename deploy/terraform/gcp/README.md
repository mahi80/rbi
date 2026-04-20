# ACP — GCP Terraform Module

Provisions the complete ACP stack on Google Cloud Platform.

## What it creates

- VPC + subnet + firewall rules + private service access
- Service Account with minimal IAM (`secretAccessor`, `logWriter`, `monitoring.metricWriter`, `cloudsql.client`)
- Secrets in Secret Manager (DB password, Redis auth, dashboard secret key, API key)
- Cloud SQL PostgreSQL 16 with private IP
- Memorystore Redis 7 with AUTH + TLS
- Compute Engine VM (Ubuntu 22.04) that auto-installs Docker and starts ACP
- Cloud Load Balancer + Google-managed SSL cert

## Prerequisites

- GCP project with billing enabled
- `gcloud` authenticated: `gcloud auth application-default login`
- `terraform` v1.5+

## Usage

```bash
cp terraform.tfvars.example terraform.tfvars
# Edit project_id, domain, admin_emails

terraform init
terraform plan
terraform apply
```

After `apply`:

1. Create DNS A record pointing your domain to the `load_balancer_ip` output
2. Wait ~10 min for Google-managed SSL cert to provision
3. `curl https://<domain>/health` should return 200

## Cost (defaults)

- Compute e2-small: ~$15/mo
- Cloud SQL db-g1-small: ~$45/mo
- Memorystore 1GB BASIC: ~$30/mo
- Load Balancer: ~$20/mo
- **Total: ~$110/mo**

## Scaling up

Edit `terraform.tfvars`:
- `vm_type = "e2-medium"` — 2 vCPU, 4GB
- `db_tier = "db-custom-2-4096"` — 2 vCPU, 4GB dedicated
- `db_ha = true` — regional HA replica
- `redis_tier = "STANDARD_HA"` — with failover replica

Then `terraform apply`.

## Destroy

```bash
# Turn off deletion protection first
terraform apply -var="db_deletion_protection=false"
terraform destroy
```
