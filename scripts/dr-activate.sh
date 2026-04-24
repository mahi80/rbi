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
DR_IMAGE="${DR_IMAGE:-acpgovernance/acp:v52.22-monolith}"
DR_PG_NAME="${DR_PG_NAME:-acp-dr-pg-XXXXXX}"
DR_PG_RG="${DR_PG_RG:-AEGIS}"
# Run loan-app compose stack on DR? Optional demo-only. 0=skip, 1=start.
DR_START_LOAN="${DR_START_LOAN:-0}"

log()  { echo "[$(date -u +%H:%M:%S)] $*"; }

log "=== DR ACTIVATION START ==="

if [[ ! -f /home/azureuser/.dr-bootstrap-complete ]]; then
  log "FATAL: cloud-init bootstrap incomplete. Run sudo cloud-init status to inspect."
  exit 2
fi

# ── 1. Managed identity login ────────────────────────────────────────

log "[1/8] Logging into Azure via managed identity..."
az login --identity >/dev/null
az account show --query "{sub:id, tenant:tenantId}" -o tsv

# ── 2. Pull env secrets from Key Vault ───────────────────────────────

log "[2/8] Pulling env secrets from Key Vault $DR_KV..."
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

log "[3/8] Restoring license private key into new docker volume..."
LIC_VOL=acp-dr-license-keys
docker volume create "$LIC_VOL" >/dev/null
LIC_PATH=$(docker volume inspect "$LIC_VOL" --format '{{.Mountpoint}}')
az keyvault secret show \
  --vault-name "$DR_KV" --name license-private-key \
  --query value -o tsv | base64 -d > "$LIC_PATH/private.pem"
chmod 600 "$LIC_PATH/private.pem"
log "     ✓ key restored ($(stat -c%s "$LIC_PATH/private.pem") bytes)"

# ── 4. Download latest pg_dump ───────────────────────────────────────

log "[4/8] Downloading latest pg_dump from $DR_STORAGE..."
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

# ── 5. Start managed PG Flexible Server + restore dump ───────────────

log "[5/8] Starting managed PG Flexible Server $DR_PG_NAME..."
docker network inspect acp-net >/dev/null 2>&1 || docker network create acp-net

# Start the Flexible Server (was stopped to save idle cost). Azure takes
# ~3-5 minutes to bring it online.
az postgres flexible-server start -g "$DR_PG_RG" -n "$DR_PG_NAME" --output none

# Pull the admin creds from Key Vault.
PG_USER=$(az keyvault secret show --vault-name "$DR_KV" --name pg-admin-username --query value -o tsv)
PG_PASS=$(az keyvault secret show --vault-name "$DR_KV" --name pg-admin-password --query value -o tsv)
PG_FQDN=$(az postgres flexible-server show -g "$DR_PG_RG" -n "$DR_PG_NAME" --query fullyQualifiedDomainName -o tsv)

# Wait for server to accept connections.
log "     waiting for $PG_FQDN to be ready..."
for i in {1..60}; do
  if PGPASSWORD="$PG_PASS" psql "host=$PG_FQDN dbname=postgres user=$PG_USER sslmode=require" -c "SELECT 1" >/dev/null 2>&1; then
    log "     ✓ PG ready after $((i*5))s"
    break
  fi
  sleep 5
done

# Start Redis container (stateless cache — no Azure-managed parity).
docker rm -f acp-redis 2>/dev/null || true
docker run -d --name acp-redis --network acp-net --restart unless-stopped \
  -v acp-dr-redisdata:/data \
  redis:7-alpine

# ── 6. Restore pg_dump into managed PG ───────────────────────────────

log "[6/8] Restoring pg_dump into managed PG $DR_PG_NAME..."
# The managed Flexible Server already has an `acp` database pre-created
# by Terraform. Drop any existing data to ensure clean restore.
PGPASSWORD="$PG_PASS" psql "host=$PG_FQDN dbname=postgres user=$PG_USER sslmode=require" <<SQL
DROP DATABASE IF EXISTS acp;
CREATE DATABASE acp;
SQL

# Stream the gzipped dump into psql.
gunzip -c "$DUMP_PATH" | PGPASSWORD="$PG_PASS" psql \
  "host=$PG_FQDN dbname=acp user=$PG_USER sslmode=require"
log "     ✓ restore complete"

# Patch ACP_DATABASE_URL to point at the managed DR PG (URL-encode any
# special chars in the password via python). Set Redis to local container.
ENCODED_PASS=$(python3 -c "import urllib.parse, sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$PG_PASS")
sed -i "s|^ACP_DATABASE_URL=.*|ACP_DATABASE_URL=postgresql://${PG_USER}:${ENCODED_PASS}@${PG_FQDN}:5432/acp?sslmode=require|" "$ENV_OUT"
sed -i 's|^ACP_REDIS_URL=.*|ACP_REDIS_URL=redis://acp-redis:6379/0|' "$ENV_OUT"

# ── 6b. Load prod image from Blob if not already on this daemon ──────
#
# vm-mirofish's `dr-sync-image.sh` runs after every prod swap and uploads
# the active monolith image as a gzipped tarball to the prod-images
# container (same storage account as pg-dumps). DR here loads it before
# running, so we don't need a Docker Hub or ACR registry between us.

if ! docker image inspect "$DR_IMAGE" >/dev/null 2>&1; then
  log "[6b/8] $DR_IMAGE not on this daemon — loading from Blob..."
  IMG_BLOB="${IMG_BLOB:-acp-monolith-prod-stable.tar.gz}"
  IMG_TAR=/tmp/dr-image.tar.gz
  az storage blob download \
    --account-name "$DR_STORAGE" --container-name prod-images \
    --name "$IMG_BLOB" --file "$IMG_TAR" --auth-mode login --output none || {
      log "FATAL: could not fetch $IMG_BLOB from blob://$DR_STORAGE/prod-images."
      log "       Either run dr-sync-image.sh on primary first, or docker pull."
      exit 4
    }
  log "     loaded blob ($(stat -c %s "$IMG_TAR") bytes); feeding docker load..."
  gunzip -c "$IMG_TAR" | docker load
  rm -f "$IMG_TAR"
else
  log "[6b/8] $DR_IMAGE already present on this daemon — skip blob load."
fi

# ── 7. Start acp-google container ────────────────────────────────────

log "[7/8] Starting acp-google container (dashboard + license monolith)..."
docker rm -f acp-google 2>/dev/null || true
docker run -d --name acp-google --restart unless-stopped --network acp-net \
  -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
  -v "$LIC_VOL":/app/acp-license-server/keys \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --env-file "$ENV_OUT" \
  "$DR_IMAGE"

# ── 8. Optional loan-app compose (demo only) ─────────────────────────

if [[ "$DR_START_LOAN" == "1" ]]; then
  log "[8/8] Starting loan-app compose stack (optional demo)..."
  systemctl start docker-compose-loan.service || true
else
  log "[8/8] Skipping loan-app (DR_START_LOAN=$DR_START_LOAN). Export DR_START_LOAN=1 to include it."
fi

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
