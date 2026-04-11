# ACP on AWS

Deploys the full ACP Governance Platform on AWS using EC2 instances, RDS PostgreSQL, ElastiCache Redis, and an Application Load Balancer.

## Prerequisites

- AWS CLI configured (`aws configure`)
- Terraform >= 1.5
- An EC2 key pair (optional — SSM recommended for access)

## Deploy

```bash
terraform init
terraform apply -var="db_password=YourSecurePassword"
```

With all options:
```bash
terraform apply \
  -var="db_password=YourSecurePassword" \
  -var="acp_license_secret=my-license-secret" \
  -var="acp_admin_key=my-admin-key" \
  -var="dashboard_secret_key=my-dashboard-secret" \
  -var="domain_name=acpgovernance.com" \
  -var="create_ssl_cert=true" \
  -var="key_pair_name=my-keypair"
```

## What Gets Created

| Resource | Service | Details |
|----------|---------|---------|
| VPC | Networking | 10.0.0.0/16 with 2 public + 2 private subnets |
| RDS | Database | PostgreSQL 16, 2 databases (acp_dashboard, acp_licenses) |
| ElastiCache | Cache | Redis 7, single node |
| S3 | Storage | Audit log bucket with versioning + encryption |
| ALB | Load Balancer | HTTP/HTTPS with target groups per service |
| EC2 x3 | Compute | Dashboard, License Server, Gateway |
| IAM | Security | SSM + CloudWatch + S3 access |
| ACM | SSL | Wildcard cert (optional) |

## Post-Deploy

1. Get the ALB DNS: `terraform output alb_dns_name`
2. Create a CNAME record pointing your domain to the ALB DNS
3. Access dashboard: `http://<ALB_DNS>`
4. Create the `acp_licenses` database:
   ```bash
   # SSM into the license server instance
   aws ssm start-session --target $(terraform output -raw license_server_instance_id)
   # Then create the DB
   PGPASSWORD='...' psql -h <rds_endpoint> -U acpadmin -d acp_dashboard -c "CREATE DATABASE acp_licenses;"
   ```

## Teardown

```bash
terraform destroy -var="db_password=x"
```
