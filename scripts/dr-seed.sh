#!/usr/bin/env bash
#
# dr-seed.sh — one-time seed of DR Key Vault + Blob Storage.
#
# Runs on primary (vm-mirofish). Copies:
#   - /root/acp-google.env values     → DR Key Vault (one secret per env line)
#   - /var/lib/docker/volumes/bd58.../_data/private.pem  → DR Key Vault as secret `license-private-key`
#   - /root/acp-google.env tarball    → Blob Storage (backup of the raw file)
#   - latest pg_dump                  → Blob Storage as seed
#
# Usage (from primary vm-mirofish):
#   ./dr-seed.sh \
#     --dr-sub 4fe20df0-cc99-44c1-83a8-ad9c1afc2eba \
#     --dr-kv acp-dr-kv-XXXXXX \
#     --dr-storage acpdrbackupsXXXXXX
#
# Requires:
#   az login (to a principal with Key Vault Secret Officer + Storage Blob
#             Data Contributor on the DR Key Vault + Storage Account)
#   /root/acp-google.env readable (run as root)
#   pg_dump in PATH (installed on vm-mirofish per docker exec path)

set -euo pipefail

DR_SUB=""
DR_KV=""
DR_STORAGE=""

usage() {
  echo "Usage: $0 --dr-sub <sub-id> --dr-kv <key-vault-name> --dr-storage <storage-account>"
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dr-sub)     DR_SUB="$2"; shift 2 ;;
    --dr-kv)      DR_KV="$2"; shift 2 ;;
    --dr-storage) DR_STORAGE="$2"; shift 2 ;;
    *) echo "Unknown arg: $1"; usage ;;
  esac
done

[[ -z "$DR_SUB" || -z "$DR_KV" || -z "$DR_STORAGE" ]] && usage

ENV_FILE="${ENV_FILE:-/root/acp-google.env}"
LICENSE_VOL="${LICENSE_VOL:-bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234}"

echo "[seed] Switching to DR subscription: $DR_SUB"
az account set --subscription "$DR_SUB"

# ── 1. Push env file values into Key Vault ───────────────────────────
#
# Each `KEY=VALUE` line becomes a Key Vault secret named `env-<key>`
# (prefixed so we can list them later without ambiguity).

if [[ ! -r "$ENV_FILE" ]]; then
  echo "[seed] ERROR: cannot read $ENV_FILE"
  exit 2
fi

echo "[seed] Loading env values from $ENV_FILE into Key Vault $DR_KV..."
seeded=0
skipped=0
while IFS='=' read -r key value; do
  # Skip blanks and comments
  [[ -z "$key" || "$key" =~ ^# ]] && continue
  # Strip surrounding whitespace
  key="$(echo -n "$key" | tr -d '[:space:]')"
  # Azure Key Vault secret names: letters, digits, dashes only.
  safe_key="env-$(echo -n "$key" | tr '_' '-' | tr '[:upper:]' '[:lower:]')"
  # Skip zero-length values — Key Vault rejects them.
  if [[ -z "$value" ]]; then
    skipped=$((skipped+1))
    continue
  fi
  az keyvault secret set \
    --vault-name "$DR_KV" \
    --name "$safe_key" \
    --value "$value" \
    --output none
  seeded=$((seeded+1))
done < "$ENV_FILE"
echo "[seed] Env secrets uploaded: $seeded (skipped $skipped empties)"

# ── 2. Push license private key into Key Vault ───────────────────────

LICENSE_PEM="/var/lib/docker/volumes/${LICENSE_VOL}/_data/private.pem"
if [[ -r "$LICENSE_PEM" ]]; then
  echo "[seed] Uploading license-private-key from $LICENSE_PEM..."
  az keyvault secret set \
    --vault-name "$DR_KV" \
    --name "license-private-key" \
    --file "$LICENSE_PEM" \
    --encoding "base64" \
    --output none
  echo "[seed] license-private-key stored."
else
  echo "[seed] WARN: license PEM not found at $LICENSE_PEM — skip."
  echo "[seed]       Run this script as root OR set LICENSE_VOL env var."
fi

# ── 3. Snapshot env file tarball into Blob Storage (belt-and-suspenders) ─

echo "[seed] Uploading env-file tarball to blob storage..."
TMP_TARBALL=$(mktemp --suffix=.tar.gz)
tar -czf "$TMP_TARBALL" -C "$(dirname "$ENV_FILE")" "$(basename "$ENV_FILE")"
az storage blob upload \
  --account-name "$DR_STORAGE" \
  --container-name license-keys \
  --name "env-file-snapshot-$(date -u +%Y%m%dT%H%M%SZ).tar.gz" \
  --file "$TMP_TARBALL" \
  --auth-mode login \
  --output none
rm -f "$TMP_TARBALL"

# ── 4. Initial PG dump → Blob ────────────────────────────────────────

# Pull ACP_DATABASE_URL out of env file for the dump.
PG_URL=$(grep -E '^ACP_DATABASE_URL=' "$ENV_FILE" | cut -d'=' -f2- | tr -d '"')
if [[ -n "$PG_URL" ]]; then
  echo "[seed] Running seed pg_dump..."
  TMP_DUMP=$(mktemp --suffix=.sql.gz)
  # pg_dump needs a connection string. postgresql:// or postgres:// both OK.
  docker exec acp-postgres sh -c "pg_dump \"$PG_URL\" | gzip" > "$TMP_DUMP" 2>/dev/null || {
    # Fallback: use a bare pg_dump binary on host (may not exist)
    pg_dump "$PG_URL" | gzip > "$TMP_DUMP"
  }

  az storage blob upload \
    --account-name "$DR_STORAGE" \
    --container-name pg-dumps \
    --name "seed-$(date -u +%Y%m%dT%H%M%SZ).sql.gz" \
    --file "$TMP_DUMP" \
    --auth-mode login \
    --output none
  rm -f "$TMP_DUMP"
  echo "[seed] Seed pg_dump uploaded."
else
  echo "[seed] WARN: no ACP_DATABASE_URL — skipped PG dump."
fi

echo ""
echo "[seed] ✓ DR seed complete."
echo "       Next: install nightly cron on primary with: $0 --install-cron"
