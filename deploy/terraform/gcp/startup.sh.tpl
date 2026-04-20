#!/bin/bash
# ACP Dashboard VM startup script — runs once on first boot
set -e

exec > >(tee /var/log/acp-startup.log) 2>&1

echo "=== [1/4] Installing Docker + gcloud CLI ==="
apt-get update
apt-get install -y docker.io jq
systemctl enable --now docker

echo "=== [2/4] Fetching secrets from Secret Manager ==="
DB_PW=$(gcloud secrets versions access latest --secret=acp-db-password)
DASH_SECRET=$(gcloud secrets versions access latest --secret=acp-dashboard-secret-key)
API_KEY=$(gcloud secrets versions access latest --secret=acp-api-key)
REDIS_AUTH=$(gcloud secrets versions access latest --secret=acp-redis-auth)

echo "=== [3/4] Writing /etc/acp.env ==="
cat > /etc/acp.env <<ENV
ACP_DATABASE_URL=postgresql://acpadmin:$${DB_PW}@${db_host}:5432/acp?sslmode=require
ACP_REDIS_URL=rediss://:$${REDIS_AUTH}@${redis_host}:6378/0
ACP_DASHBOARD_SECRET_KEY=$${DASH_SECRET}
ACP_API_KEY=$${API_KEY}
ACP_MAX_AGENTS=${max_agents}
ACP_ENABLE_HEARTBEAT_BUFFER=true
ACP_HEARTBEAT_FLUSH_SEC=30
ACP_ADMIN_EMAILS=${admin_emails}
ACP_DASHBOARD_URL=https://${domain}
ENVIRONMENT=production
ENV

chmod 600 /etc/acp.env

echo "=== [4/4] Starting ACP Dashboard ==="
docker pull acpgovernance/acp:latest
docker run -d --name acp-dashboard --restart unless-stopped \
  -p 3000:3000 \
  --env-file /etc/acp.env \
  acpgovernance/acp:latest

echo "=== DONE ==="
sleep 15
curl -s http://127.0.0.1:3000/health && echo "  ← dashboard healthy"
