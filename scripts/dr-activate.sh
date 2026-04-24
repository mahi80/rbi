#!/usr/bin/env bash
#
# dr-activate.sh — one-command DR activation.
#
# Runs ON the DR VM (vm-dr-mirofish) after SSH-ing in. Performs:
#   1. Pulls latest env secrets from Key Vault → writes /root/acp-dr.env
#   2. Pulls license private key from Key Vault → writes to new docker volume
#   3. Downloads the most recent pg_dump from Blob Storage
#   4. Starts containers: Postgres (container), Redis (container), acp-google, loan stack
#   5. Restores pg_dump into the running Postgres container
#   6. Waits for healthchecks
#   7. Prints the IP that Cloudflare LB should failover to
#
# Prerequisites:
#   - DR VM is running (`az vm start -g AEGIS -n vm-dr-mirofish`)
#   - VM has a system-assigned managed identity with GET access to Key Vault
#     and Storage Blob Data Reader on the backup storage account
#   - cloud-init has completed (check /home/azureuser/.dr-bootstrap-complete)

set -euo pipefail

DR_KV="${DR_KV:-acp-dr-kv-XXXXXX}"
DR_STORAGE="${DR_STORAGE:-acpdrbackupsXXXXXX}"
DR_IMAGE="${DR_IMAGE:-acpgovernance/acp:scope-d-v49}"

log()  { echo "[$(date -u +%H:%M:%S)] $*"; }

log "=== DR ACTIVATION START ==="

if [[ ! -f /home/azureuser/.dr-bootstrap-complete ]]; then
  log "FATAL: cloud-init bootstrap incomplete. Run sudo cloud-init status to inspect."
  exit 2
fi

# ── 1. Managed identity login ────────────────────────────────────────

log "[1/7] Logging into Azure via managed identity..."
az login --identity >/dev/null
az account show --query "{sub:id, tenant:tenantId}" -o tsv

# ── 2. Pull env secrets from Key Vault ───────────────────────────────

log "[2/7] Pulling env secrets from Key Vault $DR_KV..."
ENV_OUT=/root/acp-dr.env
: > "$ENV_OUT"
mapfile -t secrets < <(az keyvault secret list --vault-name "$DR_KV" --query "[?starts_with(name,'env-')].name" -o tsv)
for s in "${secrets[@]}"; do
  # env-my-key → MY_KEY
  key=$(echo "${s#env-}" | tr '-' '_' | tr '[:lower:]' '[:upper:]')
  val=$(az keyvault secret show --vault-name "$DR_KV" --name "$s" --query value -o tsv)
  printf '%s=%s\n' "$key" "$val" >> "$ENV_OUT"
done
log "     ✓ $(wc -l < "$ENV_OUT") secrets written to $ENV_OUT"

# ── 3. Restore license private key into docker volume ────────────────

log "[3/7] Restoring license private key into new docker volume..."
LIC_VOL=acp-dr-license-keys
docker volume create "$LIC_VOL" >/dev/null
LIC_PATH=$(docker volume inspect "$LIC_VOL" --format '{{.Mountpoint}}')
az keyvault secret show \
  --vault-name "$DR_KV" --name license-private-key \
  --query value -o tsv | base64 -d > "$LIC_PATH/private.pem"
chmod 600 "$LIC_PATH/private.pem"
log "     ✓ key restored ($(stat -c%s "$LIC_PATH/private.pem") bytes)"

# ── 4. Download latest pg_dump ───────────────────────────────────────

log "[4/7] Downloading latest pg_dump from $DR_STORAGE..."
LATEST=$(az storage blob list \
  --account-name "$DR_STORAGE" --container-name pg-dumps \
  --auth-mode login \
  --query "sort_by([], &properties.lastModified)[-1].name" -o tsv)
[[ -z "$LATEST" ]] && { log "FATAL: no pg_dump found in pg-dumps container"; exit 3; }
log "     latest: $LATEST"
DUMP_PATH=/tmp/dr-restore.sql.gz
az storage blob download \
  --account-name "$DR_STORAGE" --container-name pg-dumps \
  --name "$LATEST" --file "$DUMP_PATH" --auth-mode login --output none

# ── 5. Start Postgres + Redis containers (fresh, DR-local) ────────────

log "[5/7] Starting Postgres + Redis containers (DR-local)..."
docker network inspect acp-net >/dev/null 2>&1 || docker network create acp-net

docker rm -f acp-postgres 2>/dev/null || true
docker rm -f acp-redis    2>/dev/null || true

docker run -d --name acp-postgres --network acp-net --restart unless-stopped \
  -e POSTGRES_USER=acpadmin \
  -e POSTGRES_PASSWORD=dr-temp-pass-change-me \
  -e POSTGRES_DB=acp \
  -v acp-dr-pgdata:/var/lib/postgresql/data \
  postgres:16-alpine

docker run -d --name acp-redis --network acp-net --restart unless-stopped \
  -v acp-dr-redisdata:/data \
  redis:7-alpine

# Wait for Postgres to accept connections.
for i in {1..30}; do
  if docker exec acp-postgres pg_isready -U acpadmin >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

# ── 6. Restore pg_dump ───────────────────────────────────────────────

log "[6/7] Restoring pg_dump into DR Postgres..."
gunzip -c "$DUMP_PATH" | docker exec -i acp-postgres psql -U acpadmin -d acp
log "     ✓ restore complete"

# Patch ACP_DATABASE_URL in the env file so app points at the DR-local
# Postgres container instead of the primary Azure Flexible server.
sed -i 's|^ACP_DATABASE_URL=.*|ACP_DATABASE_URL=postgresql://acpadmin:dr-temp-pass-change-me@acp-postgres:5432/acp|' "$ENV_OUT"
# Same for Redis.
sed -i 's|^ACP_REDIS_URL=.*|ACP_REDIS_URL=redis://acp-redis:6379/0|' "$ENV_OUT"

# ── 7. Start acp-google + loan stack ─────────────────────────────────

log "[7/7] Starting acp-google container..."
docker rm -f acp-google 2>/dev/null || true
docker run -d --name acp-google --restart unless-stopped --network acp-net \
  -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
  -v "$LIC_VOL":/app/acp-license-server/keys \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --env-file "$ENV_OUT" \
  "$DR_IMAGE"

# Loan app compose stack.
systemctl start docker-compose-loan.service || true

sleep 25
log "=== HEALTH CHECKS ==="
docker ps --format '{{.Names}}: {{.Status}}' | head -10
curl -sk http://localhost:8080/api/health -o /dev/null -w "dashboard health=%{http_code}\n" || true

PIP=$(curl -s https://ipinfo.io/ip)
log ""
log "=== DR ACTIVE ==="
log "Public IP: $PIP"
log ""
log "NEXT: Flip Cloudflare LB origin to $PIP (or run scripts/cloudflare-flip.sh)"
log "      Then verify dashboard.acpgovernance.com resolves to DR."
