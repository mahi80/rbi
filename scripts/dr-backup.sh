#!/usr/bin/env bash
#
# dr-backup.sh — nightly pg_dump from primary to DR Blob Storage.
#
# Installed as a cron on vm-mirofish. Runs at 02:00 IST daily.
# Keeps 30 days of rolling dumps in the pg-dumps container on the DR
# storage account; Azure Blob lifecycle policy prunes older copies.
#
# Cron install:
#   sudo ./dr-backup.sh --install
# Cron uninstall:
#   sudo ./dr-backup.sh --uninstall
# Manual run (test):
#   sudo ./dr-backup.sh --run

set -euo pipefail

ENV_FILE="${ENV_FILE:-/root/acp-google.env}"

# Set these to your DR Terraform outputs:
DR_STORAGE="${DR_STORAGE:-REPLACE_WITH_acpdrbackupsXXXXXX}"
DR_STORAGE_CONNECTION="${DR_STORAGE_CONNECTION:-}"   # set if using SAS/conn-string instead of AZ CLI

CRON_MARKER="# ACP DR nightly pg_dump (managed by dr-backup.sh)"
CRON_LINE="0 20 * * * root /usr/local/bin/dr-backup.sh --run >> /var/log/acp-dr-backup.log 2>&1   $CRON_MARKER"
# 20:00 UTC = 01:30 IST — primary window is during low-activity hours

run_backup() {
  local pg_url
  pg_url=$(grep -E '^ACP_DATABASE_URL=' "$ENV_FILE" | cut -d'=' -f2- | tr -d '"')
  if [[ -z "$pg_url" ]]; then
    echo "[dr-backup] ERROR: no ACP_DATABASE_URL in $ENV_FILE"
    exit 1
  fi

  local ts
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  local tmpfile
  tmpfile=$(mktemp --suffix=.sql.gz)

  echo "[dr-backup] $ts starting pg_dump..."

  # Use pg_dump inside the acp-postgres container if available (same
  # major version as source). Fall back to host pg_dump if installed.
  if docker ps --format '{{.Names}}' | grep -qw acp-postgres; then
    docker exec acp-postgres sh -c "pg_dump \"$pg_url\" | gzip" > "$tmpfile"
  else
    pg_dump "$pg_url" | gzip > "$tmpfile"
  fi

  local size
  size=$(stat -c%s "$tmpfile")
  echo "[dr-backup] dump size: $size bytes"

  # Upload to Blob. Prefer managed-identity / az login session; fall back
  # to storage connection string if DR_STORAGE_CONNECTION is set.
  if [[ -n "$DR_STORAGE_CONNECTION" ]]; then
    az storage blob upload \
      --container-name pg-dumps \
      --name "nightly-$ts.sql.gz" \
      --file "$tmpfile" \
      --connection-string "$DR_STORAGE_CONNECTION" \
      --output none
  else
    az storage blob upload \
      --account-name "$DR_STORAGE" \
      --container-name pg-dumps \
      --name "nightly-$ts.sql.gz" \
      --file "$tmpfile" \
      --auth-mode login \
      --output none
  fi

  rm -f "$tmpfile"
  echo "[dr-backup] ✓ uploaded nightly-$ts.sql.gz"
}

install_cron() {
  # Copy self to /usr/local/bin and install cron.
  cp -f "$0" /usr/local/bin/dr-backup.sh
  chmod +x /usr/local/bin/dr-backup.sh
  # Remove any prior ACP DR cron lines, then append fresh.
  (crontab -l 2>/dev/null | grep -v "$CRON_MARKER"; echo "$CRON_LINE") | crontab -
  echo "[dr-backup] ✓ cron installed: $CRON_LINE"
  echo "[dr-backup]   log: /var/log/acp-dr-backup.log"
}

uninstall_cron() {
  crontab -l 2>/dev/null | grep -v "$CRON_MARKER" | crontab -
  rm -f /usr/local/bin/dr-backup.sh
  echo "[dr-backup] ✓ cron removed."
}

case "${1:-}" in
  --install)   install_cron ;;
  --uninstall) uninstall_cron ;;
  --run)       run_backup ;;
  *) echo "Usage: $0 {--install|--uninstall|--run}"; exit 1 ;;
esac
