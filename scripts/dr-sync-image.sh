#!/usr/bin/env bash
#
# dr-sync-image.sh — push the current prod acp-google image to Azure Blob
# so a DR activation can `docker load` it without needing a Docker Hub /
# ACR push step.
#
# Runs ON vm-mirofish after a successful prod swap. Saves the image
# referenced by `acp-google` container, gzips it, uploads to the
# prod-images blob container alongside pg-dumps.
#
# Two blobs are written per run:
#   - acp-monolith-prod-stable.tar.gz   — floating "latest known-good"
#   - acp-monolith-<tag>.tar.gz         — versioned archive (e.g. v52.22)
#
# dr-activate.sh pulls acp-monolith-prod-stable.tar.gz on activation,
# keeping DR at parity with whatever prod last swapped to.
#
# Run manually after every `docker run ... acp-google`:
#   sudo ./dr-sync-image.sh
# Or pair with a post-swap hook in your deploy playbook.
#
# Prerequisites:
#   - Azure CLI logged in (managed identity or `az login`)
#   - DR_STORAGE env set (or hardcode your acpdrbackups account below)
#   - Storage Blob Data Contributor role on the storage account

set -euo pipefail

DR_STORAGE="${DR_STORAGE:-REPLACE_WITH_acpdrbackupsXXXXXX}"
CONTAINER="${CONTAINER:-prod-images}"
CONTAINER_NAME="${CONTAINER_NAME:-acp-google}"
STABLE_BLOB="acp-monolith-prod-stable.tar.gz"

log() { echo "[$(date -u +%H:%M:%S)] $*"; }

# ── 0. Skip cleanly when DR is intentionally torn down ─────────────────
#
# DR was decommissioned 2026-04-29 (acpdrbackups31845 storage account
# deleted with the rest of the DR stack). Without these guards the
# script fires on every prod swap and pollutes the deploy log with
# az-CLI errors. The guards exit 0 so acp-deploy.sh treats the step as
# a successful no-op rather than a failed sync. Re-enable by recreating
# the storage account via `cd deploy/dr && terraform apply`.
if [[ "$DR_STORAGE" == REPLACE_WITH_* ]] || [[ -z "$DR_STORAGE" ]]; then
  log "DR_STORAGE not configured (placeholder or empty). Skipping DR image sync."
  log "  Set DR_STORAGE=<storage-account> in your env once DR is re-provisioned."
  exit 0
fi

# Probe the storage account. `az storage account show` returns 0 only
# when the account exists in the current subscription/tenant.
if ! az storage account show --name "$DR_STORAGE" --query name -o tsv >/dev/null 2>&1; then
  log "DR storage account '$DR_STORAGE' not found in current subscription."
  log "  DR is currently torn down — skipping image sync (no-op)."
  log "  Re-provision via 'cd deploy/dr && terraform apply' + push image to fresh ACR."
  exit 0
fi

# ── 1. Resolve the image tag currently backing acp-google ────────────
if ! sudo -n docker ps --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
  log "FATAL: container '${CONTAINER_NAME}' is not running; nothing to sync"
  exit 2
fi

IMAGE=$(sudo -n docker inspect "$CONTAINER_NAME" --format '{{.Config.Image}}')
TAG=$(echo "$IMAGE" | awk -F: '{print $NF}')
log "[1/4] Current prod image: $IMAGE  (tag: $TAG)"

# Sanity — ensure the image really exists locally (not just a digest)
if ! sudo -n docker image inspect "$IMAGE" >/dev/null 2>&1; then
  log "FATAL: image $IMAGE not present on this daemon"
  exit 3
fi

# ── 2. Create blob container if needed ──────────────────────────────
log "[2/4] Ensuring blob container '$CONTAINER' exists on $DR_STORAGE..."
az storage container create \
  --account-name "$DR_STORAGE" --name "$CONTAINER" \
  --auth-mode login --output none 2>/dev/null || true

# ── 3. docker save | gzip | stream to blob ──────────────────────────
VERSIONED_BLOB="acp-monolith-${TAG}.tar.gz"
TMP_TAR=$(mktemp --suffix=.tar.gz)
trap 'rm -f "$TMP_TAR"' EXIT

log "[3/4] Saving + gzipping $IMAGE → $TMP_TAR (this takes 1-2 min)..."
sudo -n docker save "$IMAGE" | gzip -1 > "$TMP_TAR"
SIZE_MB=$(stat -c %s "$TMP_TAR" 2>/dev/null || stat -f %z "$TMP_TAR")
SIZE_MB=$(( SIZE_MB / 1048576 ))
log "     ✓ $TMP_TAR (${SIZE_MB} MB)"

log "[4/4] Uploading to blob://${DR_STORAGE}/${CONTAINER}/${VERSIONED_BLOB} and /${STABLE_BLOB}..."
az storage blob upload --overwrite \
  --account-name "$DR_STORAGE" --container-name "$CONTAINER" \
  --name "$VERSIONED_BLOB" --file "$TMP_TAR" \
  --auth-mode login --output none

az storage blob upload --overwrite \
  --account-name "$DR_STORAGE" --container-name "$CONTAINER" \
  --name "$STABLE_BLOB" --file "$TMP_TAR" \
  --auth-mode login --output none

log "=== SYNCED ==="
log "DR activation will load $STABLE_BLOB on next run."
log "Versioned archive at $VERSIONED_BLOB for rollback."
