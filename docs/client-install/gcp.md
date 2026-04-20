# GCP Installation Guide

> Deploy ACP Governance Platform on Google Cloud Platform in ~60 min.
> Uses: Compute Engine + Cloud SQL PostgreSQL + Memorystore Redis + Cloud Load Balancer.

---

## Architecture

```
          Internet
             │
     ┌───────▼───────┐
     │   Cloud DNS   │
     └───────┬───────┘
             │
     ┌───────▼──────────┐
     │ Cloud Load       │ ← Google-managed SSL cert
     │ Balancer (HTTPS) │
     └───────┬──────────┘
             │ VPC (10.0.0.0/16)
┌────────────┼─────────────┐
│ ┌──────────▼──────────┐  │
│ │ Compute Engine VM   │  │  Private IP, firewall: acp-app-fw
│ │ Docker: acp:latest  │  │  Service account: acp-vm-sa
│ └─────┬─────────┬────┘  │
│       │         │        │
│  ┌────▼───┐  ┌─▼──────┐ │
│  │Cloud   │  │Memory- │ │
│  │SQL PG16│  │store   │ │
│  │        │  │Redis 7 │ │
│  └────────┘  └────────┘ │
└──────────────────────────┘
```

---

## Prerequisites

| Tool | Install | Verify |
|---|---|---|
| gcloud CLI | https://cloud.google.com/sdk/docs/install | `gcloud --version` |
| Docker | https://docs.docker.com/get-docker/ | `docker --version` |
| Terraform (optional) | https://terraform.io | `terraform version` |

**GCP project requirements:**
- Billing account enabled
- APIs enabled (gcloud enables them automatically when needed):
  - `compute.googleapis.com`
  - `sqladmin.googleapis.com`
  - `redis.googleapis.com`
  - `servicenetworking.googleapis.com`
  - `certificatemanager.googleapis.com`

**Estimated monthly cost (small prod):** ~$165
- Compute Engine e2-small: ~$15
- Cloud SQL db-g1-small (shared core): ~$45
- Memorystore Basic 1GB: ~$30
- Cloud Load Balancer: ~$20
- Managed SSL cert: free
- Data transfer + storage: ~$55

---

## Step 1 — Login + project setup

```bash
gcloud auth login
export PROJECT_ID="my-acp-project"
export REGION="us-central1"
export ZONE="us-central1-a"
export DOMAIN="dashboard.yourcompany.com"

gcloud config set project $PROJECT_ID
gcloud config set compute/region $REGION

# Enable required APIs
gcloud services enable \
  compute.googleapis.com \
  sqladmin.googleapis.com \
  redis.googleapis.com \
  servicenetworking.googleapis.com \
  certificatemanager.googleapis.com \
  secretmanager.googleapis.com
```

---

## Step 2 — Service Account for the VM

```bash
gcloud iam service-accounts create acp-vm-sa \
  --display-name "ACP Dashboard VM Service Account"

export SA="acp-vm-sa@${PROJECT_ID}.iam.gserviceaccount.com"

# Grant minimal roles
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:$SA" \
  --role="roles/secretmanager.secretAccessor"

gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:$SA" \
  --role="roles/logging.logWriter"

gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:$SA" \
  --role="roles/monitoring.metricWriter"

gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:$SA" \
  --role="roles/cloudsql.client"
```

---

## Step 3 — VPC + firewall

```bash
# Create custom VPC
gcloud compute networks create acp-vpc --subnet-mode=custom

# Subnet for app
gcloud compute networks subnets create acp-subnet \
  --network=acp-vpc --range=10.0.1.0/24 --region=$REGION

# Firewall: allow HTTP from load balancer health checks
gcloud compute firewall-rules create acp-allow-lb-health \
  --network=acp-vpc \
  --allow=tcp:3000 \
  --source-ranges=130.211.0.0/22,35.191.0.0/16 \
  --target-tags=acp-app

# Firewall: allow SSH from IAP
gcloud compute firewall-rules create acp-allow-iap-ssh \
  --network=acp-vpc \
  --allow=tcp:22 \
  --source-ranges=35.235.240.0/20

# Internal firewall: allow app → Cloud SQL + Redis
gcloud compute firewall-rules create acp-allow-internal \
  --network=acp-vpc \
  --allow=tcp:5432,tcp:6379 \
  --source-tags=acp-app \
  --target-tags=acp-db,acp-redis
```

### Private Service Access for Cloud SQL + Memorystore

```bash
gcloud compute addresses create google-managed-services-acp-vpc \
  --global --purpose=VPC_PEERING --prefix-length=16 \
  --network=acp-vpc

gcloud services vpc-peerings connect \
  --service=servicenetworking.googleapis.com \
  --ranges=google-managed-services-acp-vpc \
  --network=acp-vpc
```

---

## Step 4 — Secrets in Secret Manager

```bash
# Generate secrets
DB_PW=$(openssl rand -base64 24 | tr -d '=/+')
SECRET_KEY=$(openssl rand -hex 32)
API_KEY=$(openssl rand -hex 32)

echo -n "$DB_PW" | gcloud secrets create acp-db-password --data-file=-
echo -n "$SECRET_KEY" | gcloud secrets create acp-dashboard-secret-key --data-file=-
echo -n "$API_KEY" | gcloud secrets create acp-api-key --data-file=-
```

---

## Step 5 — Cloud SQL PostgreSQL 16

```bash
DB_PW=$(gcloud secrets versions access latest --secret=acp-db-password)

gcloud sql instances create acp-postgres \
  --database-version=POSTGRES_16 \
  --tier=db-g1-small \
  --region=$REGION \
  --network=acp-vpc \
  --no-assign-ip \
  --backup-start-time=03:00 \
  --database-flags=cloudsql.enable_pgaudit=on \
  --storage-size=32GB \
  --storage-type=SSD

# Set root password
gcloud sql users set-password postgres \
  --instance=acp-postgres \
  --password="$DB_PW"

# Create database
gcloud sql databases create acp --instance=acp-postgres

# Get private IP
DB_IP=$(gcloud sql instances describe acp-postgres \
  --format='value(ipAddresses[0].ipAddress)')
echo "DB IP: $DB_IP"
```

---

## Step 6 — Memorystore Redis 7

```bash
gcloud redis instances create acp-redis \
  --size=1 --region=$REGION \
  --redis-version=redis_7_0 \
  --network=acp-vpc \
  --connect-mode=PRIVATE_SERVICE_ACCESS \
  --auth-enabled \
  --transit-encryption-mode=SERVER_AUTHENTICATION

REDIS_IP=$(gcloud redis instances describe acp-redis --region=$REGION \
  --format='value(host)')
REDIS_AUTH=$(gcloud redis instances get-auth-string acp-redis --region=$REGION)
echo "Redis: $REDIS_IP"

# Save auth to Secret Manager
echo -n "$REDIS_AUTH" | gcloud secrets create acp-redis-auth --data-file=-
```

---

## Step 7 — Compute Engine VM

```bash
gcloud compute instances create acp-vm \
  --zone=$ZONE \
  --machine-type=e2-small \
  --image-family=ubuntu-2204-lts --image-project=ubuntu-os-cloud \
  --network=acp-vpc --subnet=acp-subnet \
  --tags=acp-app \
  --service-account=$SA \
  --scopes=cloud-platform \
  --metadata=enable-oslogin=TRUE \
  --boot-disk-size=30GB
```

SSH via IAP and deploy:

```bash
gcloud compute ssh acp-vm --zone=$ZONE --tunnel-through-iap
```

Inside the VM:
```bash
# Install Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $(whoami)
sudo systemctl enable --now docker

# Re-login for docker group
exit
gcloud compute ssh acp-vm --zone=$ZONE --tunnel-through-iap

# Fetch secrets (VM has access via SA)
DB_PW=$(gcloud secrets versions access latest --secret=acp-db-password)
SECRET_KEY=$(gcloud secrets versions access latest --secret=acp-dashboard-secret-key)
API_KEY=$(gcloud secrets versions access latest --secret=acp-api-key)
REDIS_AUTH=$(gcloud secrets versions access latest --secret=acp-redis-auth)

DB_IP=<from-step-5>
REDIS_IP=<from-step-6>

sudo tee /etc/acp.env > /dev/null <<ENV
ACP_DATABASE_URL=postgresql://postgres:${DB_PW}@${DB_IP}:5432/acp?sslmode=require
ACP_REDIS_URL=rediss://:${REDIS_AUTH}@${REDIS_IP}:6378/0
ACP_DASHBOARD_SECRET_KEY=${SECRET_KEY}
ACP_API_KEY=${API_KEY}
ACP_MAX_AGENTS=20
ACP_ENABLE_HEARTBEAT_BUFFER=true
ACP_ADMIN_EMAILS=admin@yourcompany.com
ENVIRONMENT=production
ENV

docker run -d --name acp-dashboard --restart unless-stopped \
  -p 3000:3000 \
  --env-file /etc/acp.env \
  acpgovernance/acp:latest
```

---

## Step 8 — Cloud Load Balancer + Google-managed SSL

```bash
# Static public IP
gcloud compute addresses create acp-lb-ip --global

# Backend service pointing at the VM
gcloud compute instance-groups unmanaged create acp-ig --zone=$ZONE
gcloud compute instance-groups unmanaged add-instances acp-ig --zone=$ZONE --instances=acp-vm
gcloud compute instance-groups unmanaged set-named-ports acp-ig --zone=$ZONE --named-ports=http:3000

gcloud compute health-checks create http acp-health \
  --port=3000 --request-path=/health

gcloud compute backend-services create acp-backend \
  --protocol=HTTP --port-name=http \
  --health-checks=acp-health --global

gcloud compute backend-services add-backend acp-backend \
  --instance-group=acp-ig --instance-group-zone=$ZONE --global

# URL map
gcloud compute url-maps create acp-url-map --default-service=acp-backend

# Managed SSL cert
gcloud compute ssl-certificates create acp-ssl \
  --domains=$DOMAIN --global

# HTTPS target proxy
gcloud compute target-https-proxies create acp-https-proxy \
  --url-map=acp-url-map --ssl-certificates=acp-ssl

# Forwarding rule
gcloud compute forwarding-rules create acp-https \
  --address=acp-lb-ip --global \
  --target-https-proxy=acp-https-proxy --ports=443
```

Point DNS:
```bash
LB_IP=$(gcloud compute addresses describe acp-lb-ip --global --format='value(address)')
echo "Create A record: $DOMAIN → $LB_IP"
```

Wait ~10 min for Google-managed cert to provision (requires DNS A record to be resolvable).

---

## Step 9 — Verify

```bash
curl https://$DOMAIN/health
# {"status": "healthy"}

curl https://$DOMAIN/api/license
# {"valid": true, "tier": "PRO (Embedded)", "max_agents": 20, "controls_enabled": 35}
```

---

## Terraform alternative

```bash
cd deploy/terraform/gcp
cp terraform.tfvars.example terraform.tfvars
# Edit: project_id, region, zone, domain, admin_email

terraform init
terraform plan
terraform apply
```

The Terraform module in `deploy/terraform/gcp/main.tf` provisions steps 2-8 automatically.

---

## Troubleshooting

**Cloud SQL: "failed to connect to IP"**
- Check VPC peering: `gcloud services vpc-peerings list --network=acp-vpc`
- Verify private service access range exists

**Managed SSL cert stuck in PROVISIONING**
- DNS A record must be live and resolvable from Google's validators
- Wait up to 60 min after DNS propagation
- Check: `gcloud compute ssl-certificates describe acp-ssl --global`

**Memorystore AUTH failures**
- Redis Memorystore uses port 6378 (not 6379) for TLS connections
- Use `rediss://` (double-s) scheme in `ACP_REDIS_URL`

**VM can't reach Secret Manager**
- SA needs `roles/secretmanager.secretAccessor`
- VM must be created with `--scopes=cloud-platform`

See [troubleshooting.md](troubleshooting.md) for more.
