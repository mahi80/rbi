# On-Premises / Air-Gap Installation Guide

> Deploy ACP Governance Platform on your own hardware, private cloud, or fully air-gapped environment.
> Uses: bare-metal Linux + Docker Compose + self-signed or corporate CA SSL.

---

## Why on-prem?

- Banking / defense / regulated workloads that can't use public cloud
- Data residency compliance (data never leaves premises)
- No outbound internet required (fully air-gapped)
- Corporate CA trust (your own PKI for SSL)

---

## Architecture

```
               Corporate network / private VLAN
                        │
              ┌─────────▼─────────┐
              │   nginx / HAProxy │ ← Corporate CA cert
              │   (443)           │
              └─────────┬─────────┘
                        │ 10.50.0.0/24 (example)
         ┌──────────────┼──────────────┐
         │              │              │
    ┌────▼────┐    ┌────▼────┐    ┌───▼─────┐
    │  Host 1 │    │  Host 2 │    │  Host 3 │
    │  ACP App│    │Postgres │    │  Redis  │
    │  :3000  │    │  :5432  │    │  :6379  │
    └─────────┘    └─────────┘    └─────────┘
    (or all three on a single host for simpler setups)
```

Two deployment modes:

1. **Single host** (recommended for testing, <100 agents): everything in Docker Compose on one VM
2. **Distributed** (recommended for prod, >100 agents): separate hosts for app, DB, Redis

This guide covers both.

---

## Prerequisites

| Requirement | Minimum | Recommended |
|---|---|---|
| OS | Ubuntu 22.04 / RHEL 9 / Rocky 9 / Debian 12 | Ubuntu 22.04 LTS |
| CPU | 2 vCPU | 4 vCPU |
| RAM | 4 GB | 8 GB |
| Disk | 30 GB | 100 GB (grows with audit logs) |
| Docker | 24.0+ | 24.0+ with Compose V2 |
| Network | Internal DNS, private VLAN | + corporate CA |

### Air-gap additional

- ACP delivery package (`acp-delivery-v0.4.0-CLIENT.tar.gz`) containing:
  - `acp-dashboard.tar` (Docker image tarball, ~800MB)
  - `postgres-16.tar` (official image)
  - `redis-7.tar` (official image)
  - `acp-sdk-binary.whl` (Cython-compiled Python wheel)
  - `license-CLIENT.txt` (optional)

---

## Step 1 — Install Docker (one-time)

### Online (normal):
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo systemctl enable --now docker
sudo usermod -aG docker $(whoami)
newgrp docker
```

### Air-gap:
Download the Docker `.deb` packages from a connected machine, copy to your air-gap host:
```bash
# On connected machine
cd /tmp && apt-get download docker.io containerd runc
scp *.deb airgap-host:/tmp/

# On air-gap host
sudo dpkg -i /tmp/*.deb
sudo systemctl enable --now docker
```

---

## Step 2 — Load ACP images

### Connected (pull from registry):
```bash
docker pull acpgovernance/acp:latest
docker pull postgres:16-alpine
docker pull redis:7-alpine
```

### Air-gap (load from tarballs):
```bash
tar xzf acp-delivery-v0.4.0-CLIENT.tar.gz
docker load < acp-dashboard.tar
docker load < postgres-16.tar
docker load < redis-7.tar

# Verify
docker images | grep -E "acp|postgres|redis"
```

---

## Step 3 — Generate secrets

```bash
mkdir -p /opt/acp && cd /opt/acp

DB_PW=$(openssl rand -base64 24 | tr -d '=/+')
REDIS_PW=$(openssl rand -hex 32)
SECRET_KEY=$(openssl rand -hex 32)
API_KEY=$(openssl rand -hex 32)

cat > .env <<EOF
POSTGRES_PASSWORD=${DB_PW}
REDIS_PASSWORD=${REDIS_PW}
ACP_DASHBOARD_SECRET_KEY=${SECRET_KEY}
ACP_API_KEY=${API_KEY}
ACP_MAX_AGENTS=20
ENVIRONMENT=production
DOMAIN=dashboard.internal.corp   # your internal hostname
ADMIN_EMAIL=admin@corp.com
ACP_ADMIN_EMAILS=admin@corp.com,ops@corp.com
EOF

chmod 600 .env
```

---

## Step 4 — Docker Compose stack

```bash
cat > /opt/acp/docker-compose.yml <<'YAML'
services:
  postgres:
    image: postgres:16-alpine
    container_name: acp-postgres
    restart: unless-stopped
    environment:
      POSTGRES_USER: acpadmin
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: acp
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U acpadmin"]
      interval: 5s
      retries: 10
    networks:
      - acp

  redis:
    image: redis:7-alpine
    container_name: acp-redis
    restart: unless-stopped
    command: >
      redis-server --requirepass ${REDIS_PASSWORD}
      --appendonly yes --appendfsync everysec
      --maxmemory 512mb --maxmemory-policy allkeys-lru
    volumes:
      - redisdata:/data
    healthcheck:
      test: ["CMD", "redis-cli", "-a", "${REDIS_PASSWORD}", "ping"]
      interval: 5s
      retries: 10
    networks:
      - acp

  acp:
    image: acpgovernance/acp:latest
    container_name: acp-dashboard
    restart: unless-stopped
    depends_on:
      postgres: { condition: service_healthy }
      redis:    { condition: service_healthy }
    environment:
      ACP_DATABASE_URL: postgresql://acpadmin:${POSTGRES_PASSWORD}@postgres:5432/acp
      ACP_REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379/0
      ACP_DASHBOARD_SECRET_KEY: ${ACP_DASHBOARD_SECRET_KEY}
      ACP_API_KEY: ${ACP_API_KEY}
      ACP_MAX_AGENTS: ${ACP_MAX_AGENTS}
      ACP_ENABLE_HEARTBEAT_BUFFER: "true"
      ACP_HEARTBEAT_FLUSH_SEC: "30"
      ACP_ADMIN_EMAILS: ${ACP_ADMIN_EMAILS}
      ENVIRONMENT: ${ENVIRONMENT}
      ACP_AUTH_MODE: basic   # no OAuth for on-prem default; enable SAML/OIDC per corporate IdP
    ports:
      - "3000:3000"
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:3000/health"]
      interval: 10s
      retries: 10
      start_period: 30s
    networks:
      - acp

networks:
  acp:
    driver: bridge

volumes:
  pgdata:
  redisdata:
YAML

docker compose --env-file .env up -d

# Wait for health
sleep 20
docker compose ps
```

Expect all 3 services `healthy`.

---

## Step 5 — SSL certificate (corporate CA or self-signed)

### Option A: Corporate CA cert (recommended for prod)

Your PKI team provides `dashboard.internal.corp.crt` and `dashboard.internal.corp.key`.

```bash
sudo mkdir -p /etc/ssl/acp
sudo cp dashboard.internal.corp.crt /etc/ssl/acp/fullchain.pem
sudo cp dashboard.internal.corp.key /etc/ssl/acp/privkey.pem
sudo chmod 600 /etc/ssl/acp/privkey.pem
```

### Option B: Self-signed (testing only)

```bash
sudo mkdir -p /etc/ssl/acp
cd /etc/ssl/acp
sudo openssl req -x509 -nodes -newkey rsa:4096 -days 3650 \
  -keyout privkey.pem -out fullchain.pem \
  -subj "/CN=dashboard.internal.corp/O=Company/C=US" \
  -addext "subjectAltName=DNS:dashboard.internal.corp,IP:10.50.0.10"
```

Users will need to trust this cert manually.

---

## Step 6 — nginx reverse proxy with SSL

```bash
sudo apt install -y nginx  # or dnf install nginx on RHEL/Rocky

sudo tee /etc/nginx/sites-available/acp > /dev/null <<'NGINX'
server {
    listen 80;
    server_name dashboard.internal.corp;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name dashboard.internal.corp;

    ssl_certificate     /etc/ssl/acp/fullchain.pem;
    ssl_certificate_key /etc/ssl/acp/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    add_header Strict-Transport-Security "max-age=31536000" always;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 300s;
    }

    location /ws {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 86400s;
    }
}
NGINX

sudo ln -sf /etc/nginx/sites-available/acp /etc/nginx/sites-enabled/acp
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

---

## Step 7 — DNS entry

Ask your network/DNS team to add:
```
dashboard.internal.corp.   IN  A   10.50.0.10   # IP of this host
```

Or update `/etc/hosts` on test machines for initial validation.

---

## Step 8 — License activation

### Embedded PRO (20 agents, no license server needed)
Already set via `ACP_MAX_AGENTS=20` in `.env`. Nothing else to do — the dashboard treats this as PRO tier automatically.

Verify:
```bash
curl -k https://dashboard.internal.corp/api/license
# {"valid": true, "tier": "PRO (Embedded)", "max_agents": 20, "controls_enabled": 35, ...}
```

### ENTERPRISE key (if air-gap has restricted outbound HTTPS)
See [20-agent-license.md](20-agent-license.md) — you'll need to:
1. Get key from `kmsb80@gmail.com`
2. Add `ACP_LICENSE_KEY=...` to `.env`
3. `docker compose restart acp`

For fully air-gapped (no outbound HTTPS at all), **stick with Embedded PRO**.

---

## Step 9 — Corporate SSO (SAML / OIDC / LDAP)

Edit `.env` and add based on your IdP:

### SAML (ADFS, Okta, Ping)
```bash
ACP_AUTH_MODE=saml
SAML_METADATA_URL=https://idp.corp/metadata.xml
SAML_ENTITY_ID=acp-dashboard
SAML_ACS_URL=https://dashboard.internal.corp/saml/acs
```

### OIDC (Keycloak, Auth0)
```bash
ACP_AUTH_MODE=oidc
OIDC_CLIENT_ID=acp-dashboard
OIDC_CLIENT_SECRET=<from-idp>
OIDC_DISCOVERY_URL=https://keycloak.corp/realms/corp/.well-known/openid-configuration
```

Then `docker compose up -d --force-recreate acp`.

See [`../enterprise-deployment/08-sso-integration.md`](../enterprise-deployment/08-sso-integration.md) for full SSO config.

---

## Step 10 — Install SDK on agent machines

The ACP SDK runs on the machines where your agents execute.

### Connected:
```bash
pip install acp-sdk
```

### Air-gap (from delivery package):
```bash
pip install acp-sdk-binary.whl
# Verifies via: python -c "from acp import govern; print('OK')"
```

On each agent machine, set:
```bash
export ACP_DASHBOARD_URL=https://dashboard.internal.corp
export ACP_API_KEY=<same-as-dashboard-env>
# Add corporate CA to trust store if using self-signed cert
export REQUESTS_CA_BUNDLE=/etc/ssl/certs/corporate-ca.crt
```

---

## Step 11 — Backup strategy (you own this)

No managed backups. You need to schedule:

### PostgreSQL daily dump:
```bash
# /etc/cron.daily/acp-pg-backup
sudo tee /etc/cron.daily/acp-pg-backup > /dev/null <<'BACKUP'
#!/bin/bash
DATE=$(date +%Y%m%d)
docker exec acp-postgres pg_dump -U acpadmin acp | gzip > /backups/acp-db-$DATE.sql.gz
find /backups -name "acp-db-*.sql.gz" -mtime +30 -delete
BACKUP
sudo chmod +x /etc/cron.daily/acp-pg-backup
```

### Redis AOF (already configured)
AOF file at `redisdata` volume with `appendfsync everysec` — recovers automatically on restart.

### Disaster recovery:
- Document RTO (Recovery Time Objective): typically 1 hour
- Document RPO (Recovery Point Objective): 24 hours (daily backup)
- Test restore quarterly: `docker exec -i acp-postgres psql -U acpadmin acp < backup.sql`

---

## Step 12 — Verify

```bash
# Health
curl -k https://dashboard.internal.corp/health
# {"status": "healthy"}

# Detailed health
curl -k https://dashboard.internal.corp/health/detailed
# Full subsystem status

# License
curl -k https://dashboard.internal.corp/api/license
# {"valid": true, "tier": "PRO (Embedded)", "max_agents": 20, ...}
```

Access the dashboard at `https://dashboard.internal.corp` in a browser.

---

## Operations

### View logs
```bash
docker compose logs -f acp
docker compose logs -f postgres
docker compose logs -f redis
```

### Restart
```bash
docker compose restart acp
```

### Upgrade
When a new delivery arrives:
```bash
tar xzf acp-delivery-v0.5.0-CLIENT.tar.gz
docker load < acp-dashboard.tar
docker compose up -d --force-recreate acp
```

### Monitor resources
```bash
docker stats
df -h /opt/acp /var/lib/docker
```

---

## Troubleshooting

**Dashboard won't start — "Waiting for PostgreSQL..."**
- Check DB is healthy: `docker compose ps`
- Check DB logs: `docker compose logs postgres`
- Verify `POSTGRES_PASSWORD` matches across services

**"Redis connection refused"**
- Verify Redis password in `.env` matches what's used in `ACP_REDIS_URL`
- Check Redis is running: `docker compose ps`

**SSL cert warnings in browser**
- Expected with self-signed certs — users need to import the cert or click through
- For production, get a corporate CA-signed cert

**Agent can't connect to dashboard**
- Firewall rule needed: allow agent machine → dashboard port 443
- Verify DNS resolves: `nslookup dashboard.internal.corp` from agent machine
- Check API key matches in agent's env and dashboard's env

See [troubleshooting.md](troubleshooting.md) for more.
