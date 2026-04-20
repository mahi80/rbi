# Azure Installation Guide

> Deploy ACP Governance Platform on Azure in ~60 min.
> Uses: VM + Azure Database for PostgreSQL Flexible Server + Azure Cache for Redis + Application Gateway.

---

## Architecture

```
          Internet
             │
      ┌──────▼──────┐
      │   Azure DNS │
      └──────┬──────┘
             │
  ┌──────────▼──────────┐
  │ Application Gateway │ ← Key Vault SSL cert
  │   + WAF v2         │
  └──────────┬──────────┘
             │ VNet (10.0.0.0/16)
    ┌────────┼────────┐
    │        │        │
┌───▼───┐┌──▼───┐┌───▼───┐
│Zone 1 ││Zone 2││Zone 3 │
└───┬───┘└──┬───┘└───┬───┘
    │       │        │
┌───▼───────┴────────▼───┐
│ VM (ACP Dashboard)     │  subnet-app, NSG-app
│ Docker: acpgovernance/acp:latest
└───┬────────────┬───────┘
    │            │
┌───▼────┐  ┌────▼──────┐
│ Postgres│  │Azure Cache│
│ Flex SRV│  │ for Redis │
└────────┘  └───────────┘
```

---

## Prerequisites

| Tool | Install | Verify |
|---|---|---|
| Azure CLI | https://learn.microsoft.com/cli/azure/ | `az --version` |
| Docker | https://docs.docker.com/get-docker/ | `docker --version` |
| Terraform (optional) | https://terraform.io | `terraform version` |

**Azure subscription requirements:**
- Owner or Contributor role
- Quota: 2 vCPU (Burstable or Standard), 32GB PostgreSQL storage

**Estimated monthly cost (small prod):** ~$180
- VM B2s: ~$30
- PostgreSQL Flex B1ms: ~$25
- Azure Cache for Redis C0: ~$15
- Application Gateway: ~$100
- Data transfer + storage: ~$10

Cheaper (~$75): skip App Gateway, use Azure Front Door ($35) or direct nginx on VM.

---

## Step 1 — Login + variables

```bash
az login
export SUBSCRIPTION=$(az account show --query id -o tsv)
export RG=acp-prod-rg
export LOCATION=centralindia  # or eastus, westeurope, etc.
export DOMAIN=dashboard.yourcompany.com
export ADMIN_EMAIL=admin@yourcompany.com

az group create -n $RG -l $LOCATION
```

---

## Step 2 — Service Principal (for Terraform / CI/CD)

Skip if deploying manually with `az` CLI.

```bash
# Create Service Principal scoped to the resource group
az ad sp create-for-rbac \
  --name acp-deploy-sp \
  --role Contributor \
  --scopes /subscriptions/$SUBSCRIPTION/resourceGroups/$RG

# Output:
# {
#   "appId": "xxxx",
#   "displayName": "acp-deploy-sp",
#   "password": "yyyy",
#   "tenant": "zzzz"
# }

# Save for Terraform:
export ARM_CLIENT_ID=<appId>
export ARM_CLIENT_SECRET=<password>
export ARM_TENANT_ID=<tenant>
export ARM_SUBSCRIPTION_ID=$SUBSCRIPTION
```

---

## Step 3 — Key Vault (for secrets)

```bash
az keyvault create -n acp-kv-$RANDOM -g $RG -l $LOCATION --enable-rbac-authorization
KV=$(az keyvault list -g $RG --query '[0].name' -o tsv)

# Grant yourself access
ME=$(az ad signed-in-user show --query id -o tsv)
az role assignment create --assignee $ME --role "Key Vault Administrator" \
  --scope /subscriptions/$SUBSCRIPTION/resourceGroups/$RG/providers/Microsoft.KeyVault/vaults/$KV

# Generate + store secrets
az keyvault secret set --vault-name $KV --name "db-password" --value "$(openssl rand -base64 24 | tr -d '=/+')"
az keyvault secret set --vault-name $KV --name "redis-password" --value "$(openssl rand -hex 32)"
az keyvault secret set --vault-name $KV --name "dashboard-secret-key" --value "$(openssl rand -hex 32)"
az keyvault secret set --vault-name $KV --name "api-key" --value "$(openssl rand -hex 32)"
```

---

## Step 4 — VNet + subnets + NSGs

```bash
az network vnet create -g $RG -n acp-vnet --address-prefix 10.0.0.0/16 -l $LOCATION
az network vnet subnet create -g $RG --vnet-name acp-vnet -n subnet-app --address-prefix 10.0.1.0/24
az network vnet subnet create -g $RG --vnet-name acp-vnet -n subnet-db --address-prefix 10.0.2.0/24 \
  --delegations Microsoft.DBforPostgreSQL/flexibleServers
az network vnet subnet create -g $RG --vnet-name acp-vnet -n subnet-gw --address-prefix 10.0.3.0/24

# Network security group for app
az network nsg create -g $RG -n nsg-app
az network nsg rule create -g $RG --nsg-name nsg-app -n allow-app-port --priority 100 \
  --destination-port-ranges 3000 --direction Inbound --access Allow --protocol Tcp
az network vnet subnet update -g $RG --vnet-name acp-vnet -n subnet-app --network-security-group nsg-app
```

---

## Step 5 — PostgreSQL Flexible Server

```bash
DB_PASSWORD=$(az keyvault secret show --vault-name $KV --name db-password --query value -o tsv)

az postgres flexible-server create \
  -g $RG -n acp-postgres-$RANDOM \
  -l $LOCATION \
  --version 16 \
  --admin-user acpadmin \
  --admin-password "$DB_PASSWORD" \
  --sku-name Standard_B1ms \
  --tier Burstable \
  --storage-size 32 \
  --backup-retention 7 \
  --vnet acp-vnet --subnet subnet-db \
  --database-name acp \
  --public-access Disabled

DB_HOST=$(az postgres flexible-server list -g $RG --query '[0].fullyQualifiedDomainName' -o tsv)
echo "DB host: $DB_HOST"
```

For testing on smaller budget: `--sku-name Standard_B1ms --tier Burstable` ($25/mo)
For production: `--sku-name Standard_D2ds_v5 --tier GeneralPurpose` ($150/mo)

---

## Step 6 — Azure Cache for Redis

```bash
REDIS_PW=$(az keyvault secret show --vault-name $KV --name redis-password --query value -o tsv)
# Azure-managed Redis generates its own auth key; we use that
az redis create -g $RG -n acp-redis-$RANDOM -l $LOCATION \
  --sku Basic --vm-size c0 \
  --enable-non-ssl-port false

REDIS_HOST=$(az redis list -g $RG --query '[0].hostName' -o tsv)
REDIS_KEY=$(az redis list-keys -g $RG -n $(az redis list -g $RG --query '[0].name' -o tsv) --query primaryKey -o tsv)
echo "Redis host: $REDIS_HOST"
```

Save Redis access key:
```bash
az keyvault secret set --vault-name $KV --name "redis-key" --value "$REDIS_KEY"
```

---

## Step 7 — VM with Managed Identity

```bash
# Create VM with system-assigned managed identity
az vm create -g $RG -n acp-vm \
  --image Ubuntu2204 \
  --size Standard_B2s \
  --vnet-name acp-vnet --subnet subnet-app \
  --admin-username azureuser \
  --ssh-key-values ~/.ssh/id_rsa.pub \
  --assign-identity \
  --public-ip-sku Standard

# Grant the VM's managed identity access to Key Vault
VM_MI=$(az vm show -g $RG -n acp-vm --query identity.principalId -o tsv)
az role assignment create --assignee $VM_MI --role "Key Vault Secrets User" \
  --scope /subscriptions/$SUBSCRIPTION/resourceGroups/$RG/providers/Microsoft.KeyVault/vaults/$KV

VM_IP=$(az vm show -g $RG -n acp-vm --show-details --query publicIps -o tsv)
echo "VM IP: $VM_IP"
```

### Install Docker + deploy ACP

```bash
ssh azureuser@$VM_IP <<'EOF'
# Install Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker azureuser
sudo systemctl enable --now docker

# Install Azure CLI (for Key Vault access)
curl -sL https://aka.ms/InstallAzureCLIDeb | sudo bash

# Login to Azure with managed identity
az login --identity
EOF
```

Now on the VM, fetch secrets and deploy:
```bash
# (Run on the VM)
KV=<your-kv-name>
DB_PW=$(az keyvault secret show --vault-name $KV --name db-password --query value -o tsv)
REDIS_KEY=$(az keyvault secret show --vault-name $KV --name redis-key --query value -o tsv)
SECRET_KEY=$(az keyvault secret show --vault-name $KV --name dashboard-secret-key --query value -o tsv)
API_KEY=$(az keyvault secret show --vault-name $KV --name api-key --query value -o tsv)

sudo mkdir -p /etc/acp
sudo tee /etc/acp/.env > /dev/null <<ENV
ACP_DATABASE_URL=postgresql://acpadmin:${DB_PW}@<DB_HOST>:5432/acp?sslmode=require
ACP_REDIS_URL=rediss://:${REDIS_KEY}@<REDIS_HOST>:6380/0
ACP_DASHBOARD_SECRET_KEY=${SECRET_KEY}
ACP_API_KEY=${API_KEY}
ACP_MAX_AGENTS=20
ACP_ENABLE_HEARTBEAT_BUFFER=true
ACP_ADMIN_EMAILS=admin@yourcompany.com
ENVIRONMENT=production
ENV

docker run -d --name acp-dashboard --restart unless-stopped \
  -p 3000:3000 \
  --env-file /etc/acp/.env \
  acpgovernance/acp:latest
```

---

## Step 8 — Application Gateway + SSL

### Option A: Application Gateway (recommended for WAF)

```bash
# Public IP
az network public-ip create -g $RG -n acp-pip --sku Standard --allocation-method Static

# App Gateway
az network application-gateway create \
  -g $RG -n acp-appgw \
  --capacity 1 --sku WAF_v2 \
  --vnet-name acp-vnet --subnet subnet-gw \
  --public-ip-address acp-pip \
  --servers $VM_IP \
  --http-settings-port 3000 \
  --http-settings-protocol Http \
  --priority 1000

# Upload SSL cert to Key Vault, then attach to App Gateway
az keyvault certificate import --vault-name $KV --name acp-ssl --file /path/to/cert.pfx --password "<pfx-password>"

# Link cert to gateway (Azure CLI for this is complex; use portal for first-time setup)
# See: https://learn.microsoft.com/azure/application-gateway/tutorial-ssl-cli
```

Point DNS `dashboard.yourcompany.com` CNAME → `<app-gateway-public-ip>`.

### Option B: Simpler nginx on VM with Let's Encrypt

```bash
# On the VM
sudo apt install -y nginx certbot python3-certbot-nginx
sudo certbot --nginx -d dashboard.yourcompany.com --non-interactive --agree-tos --email admin@yourcompany.com

# nginx config proxies to :3000
sudo tee /etc/nginx/sites-available/acp > /dev/null <<NGINX
server {
    listen 443 ssl;
    server_name dashboard.yourcompany.com;
    ssl_certificate /etc/letsencrypt/live/dashboard.yourcompany.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/dashboard.yourcompany.com/privkey.pem;
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Proto https;
    }
}
NGINX
sudo ln -s /etc/nginx/sites-available/acp /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

---

## Step 9 — Verify

```bash
curl https://dashboard.yourcompany.com/health
# {"status": "healthy", ...}

curl https://dashboard.yourcompany.com/api/license
# {"valid": true, "tier": "PRO (Embedded)", "max_agents": 20, "controls_enabled": 35, ...}
```

---

## Terraform alternative

```bash
cd deploy/terraform/azure
cp terraform.tfvars.example terraform.tfvars
# Edit: subscription_id, tenant_id, resource_group, location, domain

terraform init
terraform plan
terraform apply
```

The Terraform module in `deploy/terraform/azure/main.tf` provisions all infrastructure. You still deploy the Docker container (step 7) after.

---

## Troubleshooting

See [troubleshooting.md](troubleshooting.md) for:
- PostgreSQL Flex subnet delegation errors
- Redis SSL connection errors
- Key Vault RBAC access denied
- Managed Identity not propagating
- App Gateway health probe failures
