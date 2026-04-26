# ACP Governance Platform — Client Installation Guide

> Version 0.4.0 | April 2026 | 33 active controls (Q1-Q36) | 8 verified frameworks

---

## Prerequisites

| Requirement | Minimum |
|-------------|---------|
| **OS** | Ubuntu 22.04+ / RHEL 9+ / Amazon Linux 2023 / any Docker-compatible Linux |
| **RAM** | 4 GB (8 GB recommended) |
| **Disk** | 20 GB free |
| **Docker** | 24.0+ with Compose V2 |
| **Network** | Outbound HTTPS to `license.acpgovernance.com` (license validation) |
| **Ports** | 3000 (dashboard), 80/443 (if using nginx) |

---

## Quick Start (5 commands)

```bash
# 1. Clone the repository
git clone https://github.com/mahi80/rbi.git && cd rbi/deploy/one-click

# 2. Run interactive setup (generates .env with random secrets)
chmod +x setup.sh && ./setup.sh

# 3. Open the dashboard
#    http://YOUR_SERVER_IP:3000

# 4. Activate license from the UI
#    Go to sidebar → License → paste your license key → Activate

# 5. Start onboarding agents
#    pip install acp-sdk
#    acp-scan /path/to/your/agent
```

Done. The platform is running with PostgreSQL, Redis, Langfuse, and the ACP dashboard.

---

## Manual Step-by-Step Installation

### Step 1: Install Docker

```bash
# Ubuntu/Debian
sudo apt update && sudo apt install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update && sudo apt install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin

# Add your user to docker group
sudo usermod -aG docker $USER
newgrp docker

# Verify
docker --version
docker compose version
```

### Step 2: Get the code

```bash
git clone https://github.com/mahi80/rbi.git
cd rbi/deploy/one-click
```

### Step 3: Configure environment

```bash
cp .env.template .env
```

Edit `.env` and set these values:

```env
# REQUIRED — change all CHANGE_ME values
POSTGRES_PASSWORD=<generate: openssl rand -hex 16>
ACP_API_KEY=<generate: openssl rand -hex 32>
ACP_DASHBOARD_SECRET_KEY=<generate: openssl rand -hex 32>

# Your domain (or server IP for testing)
DOMAIN=acp.yourclient.com
ADMIN_EMAIL=admin@yourclient.com

# Leave license blank — activate from UI after first login
# ACP_LICENSE_KEY=
```

### Step 4: Build and start services

```bash
# Build the ACP image (takes ~3 minutes first time)
docker compose build acp

# Start database and cache first
docker compose up -d postgres redis
sleep 10

# Start the platform + observability
docker compose up -d acp langfuse

# Check health
docker compose ps
```

Wait until all services show `healthy`:

```
NAME              STATUS                   PORTS
acp-postgres      Up (healthy)             127.0.0.1:5432->5432/tcp
acp-redis         Up (healthy)             127.0.0.1:6379->6379/tcp
acp-platform      Up (healthy)             0.0.0.0:3000->3000/tcp
acp-langfuse      Up (healthy)             0.0.0.0:3100->3000/tcp
```

### Step 5: Access the dashboard

Open in a browser:

```
http://YOUR_SERVER_IP:3000
```

The dashboard starts in **Embedded PRO** mode (50 agents, 33 controls) — no license key required for initial access.

### Step 6: Activate your license (from the UI)

1. Log in to the dashboard
2. Go to sidebar **License** page
3. Paste your enterprise license key in the input field
4. Click **Activate**
5. The page shows your tier, agent limit, and expiry

The license key is persisted in the database. It survives container restarts — no need to set `ACP_LICENSE_KEY` in the `.env` file.

---

## SSL / HTTPS Setup

### Option A: Let's Encrypt (automatic)

```bash
# Set in .env
DOMAIN=acp.yourclient.com
SSL_ENABLED=true
ADMIN_EMAIL=admin@yourclient.com

# Run certbot
docker run --rm -p 80:80 \
  -v "$(pwd)/certdata:/etc/letsencrypt" \
  certbot/certbot certonly --standalone \
  --agree-tos --non-interactive \
  --email admin@yourclient.com -d acp.yourclient.com

# Start nginx with SSL
docker compose --profile with-nginx up -d nginx
```

Dashboard is now at `https://acp.yourclient.com`

### Option B: Client-provided certificate

Place your certificate files:
```bash
mkdir -p certdata/live/acp.yourclient.com
cp your-cert.pem certdata/live/acp.yourclient.com/fullchain.pem
cp your-key.pem  certdata/live/acp.yourclient.com/privkey.pem
```

Edit `nginx/nginx.conf` to match your domain, then:
```bash
docker compose --profile with-nginx up -d nginx
```

---

## Authentication Setup

### Google OAuth

1. Go to [Google Cloud Console](https://console.cloud.google.com/apis/credentials)
2. Create OAuth 2.0 Client ID (Web application)
3. Set Authorized redirect URI: `https://YOUR_DOMAIN/auth/callback`
4. Add to `.env`:
```env
GOOGLE_CLIENT_ID=977267...your-client-id
GOOGLE_CLIENT_SECRET=GOCSPX-...your-secret
OAUTH_REDIRECT_BASE=https://acp.yourclient.com
ACP_ADMIN_EMAILS=admin@yourclient.com
ALLOWED_EMAILS=user1@yourclient.com,user2@yourclient.com
```
5. Restart: `docker compose restart acp`

### Microsoft / Azure AD

```env
MICROSOFT_CLIENT_ID=your-azure-app-id
MICROSOFT_CLIENT_SECRET=your-secret
MICROSOFT_TENANT_ID=your-tenant-id
OAUTH_REDIRECT_BASE=https://acp.yourclient.com
```

### OIDC (Okta, Auth0, Keycloak)

```env
OIDC_CLIENT_ID=your-client-id
OIDC_CLIENT_SECRET=your-secret
OIDC_DISCOVERY_URL=https://your-idp.com/.well-known/openid-configuration
OAUTH_REDIRECT_BASE=https://acp.yourclient.com
```

---

## Environment Variable Reference

### Required

| Variable | Description | Example |
|----------|-------------|---------|
| `POSTGRES_PASSWORD` | Database password | Random hex (auto-generated by setup.sh) |
| `ACP_API_KEY` | API authentication key | Random hex |
| `ACP_DASHBOARD_SECRET_KEY` | Session encryption key | Random hex (min 32 chars) |

### Networking

| Variable | Default | Description |
|----------|---------|-------------|
| `DOMAIN` | `localhost` | Public domain for the dashboard |
| `SSL_ENABLED` | `false` | Enable HTTPS with Let's Encrypt |
| `ACP_CORS_ORIGINS` | `*` | Allowed CORS origins |

### License

| Variable | Default | Description |
|----------|---------|-------------|
| `ACP_LICENSE_KEY` | *(empty)* | Enterprise license key. Leave blank to activate from UI |
| `ACP_LICENSE_SERVER` | `https://license.acpgovernance.com` | License validation server |

### Auth

| Variable | Description |
|----------|-------------|
| `GOOGLE_CLIENT_ID` | Google OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth secret |
| `OAUTH_REDIRECT_BASE` | Post-login redirect URL (must match your domain) |
| `ACP_ADMIN_EMAILS` | Comma-separated admin email addresses |
| `ALLOWED_EMAILS` | Comma-separated allowed login emails |

### Observability

| Variable | Default | Description |
|----------|---------|-------------|
| `LANGFUSE_SECRET_KEY` | `sk-lf-local` | Langfuse encryption key |
| `LANGFUSE_PUBLIC_KEY` | `pk-lf-local` | Langfuse public key |
| `LANGFUSE_SALT` | auto | Langfuse salt |

---

## Service Architecture

```
                         ┌─────────────────────┐
                         │     nginx (443)      │  SSL termination
                         └──────────┬──────────┘
                                    │
              ┌─────────────────────┼──────────────────────┐
              │                     │                      │
    ┌─────────▼─────────┐ ┌────────▼────────┐ ┌──────────▼──────────┐
    │  ACP Dashboard    │ │  License Server │ │     Langfuse        │
    │  (port 3000)      │ │  (port 4000)    │ │  (port 3100)        │
    │  FastAPI + React  │ │  RSA-4096 keys  │ │  Observability      │
    └────────┬──────────┘ └─────────────────┘ └─────────────────────┘
             │
     ┌───────┼───────┐
     │               │
┌────▼────┐   ┌──────▼──────┐
│PostgreSQL│   │    Redis    │
│ (5432)   │   │   (6379)    │
└──────────┘   └─────────────┘
```

All services run inside a single Docker Compose stack. The ACP container runs dashboard + license server + license admin via supervisord.

---

## Managing the Platform

```bash
cd rbi/deploy/one-click

# Check status
docker compose ps

# View logs
docker compose logs -f acp          # Dashboard logs
docker compose logs -f acp 2>&1 | grep License   # License activity

# Restart after .env changes
docker compose restart acp

# Stop everything
docker compose down

# Stop and remove data (WARNING: deletes database)
docker compose down -v

# Update to latest version
git pull origin main
docker compose build acp
docker compose up -d acp

# Enable monitoring (Prometheus + Grafana)
docker compose --profile monitoring up -d
# Grafana: http://YOUR_IP:3001 (admin / admin)
```

---

## Connecting Agents

After the dashboard is running and license is activated:

```bash
# Install the SDK on the machine where your agent runs
pip install acp-sdk

# Scan your agent code
acp-scan /path/to/your/agent --output report.json

# Apply governance (injects govern() calls + Dockerfile patches)
acp-apply report.json --bu "your-team" --budget 5.0

# Or onboard via the dashboard UI:
#   Sidebar → Onboard Agent → follow the 4-step wizard
```

The agent communicates with the dashboard via outbound HTTPS heartbeats every 10 seconds. No VPN or inbound firewall rules needed.

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Dashboard not loading | `docker compose logs acp` — check for DB connection errors |
| License activation fails | Ensure outbound HTTPS to `license.acpgovernance.com` is allowed |
| OAuth redirect error | Check `OAUTH_REDIRECT_BASE` matches your actual domain (with https://) |
| Container keeps restarting | `docker compose logs acp` — usually missing `POSTGRES_PASSWORD` or DB unreachable |
| Port 3000 already in use | Change port mapping in docker-compose.yml: `"8080:3000"` |
| SSL certificate error | Run certbot again: `docker run --rm -p 80:80 -v ./certdata:/etc/letsencrypt certbot/certbot renew` |
| Database migration error | `docker exec acp-platform alembic -c /app/acp-dashboard/alembic.ini upgrade head` |

---

## Support

- Repository: https://github.com/mahi80/rbi
- License keys: kmsb80@gmail.com
- Documentation: `docs/` folder in the repository
