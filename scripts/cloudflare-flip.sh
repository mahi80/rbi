#!/usr/bin/env bash
#
# cloudflare-flip.sh — flip Cloudflare LB pool origins between primary and DR.
#
# Companion to deploy/dr/cloudflare-lb.md. Flips the `enabled` flag on
# each (primary, dr) origin pair so the LB sends traffic to the active
# side.
#
# Usage:
#   export CF_TOKEN="<cloudflare api token>"
#   export CF_ACCOUNT="<cloudflare account id>"
#   ./cloudflare-flip.sh to-dr         # enable DR origins, disable primary
#   ./cloudflare-flip.sh to-primary    # inverse
#   ./cloudflare-flip.sh status        # just show current state

set -euo pipefail

MODE="${1:-}"
case "$MODE" in
  to-dr|to-primary|status) ;;
  *) echo "Usage: $0 {to-dr|to-primary|status}"; exit 1 ;;
esac

: "${CF_TOKEN:?set CF_TOKEN env var to a Cloudflare API token with Zone LB Edit scope}"
: "${CF_ACCOUNT:?set CF_ACCOUNT env var to your Cloudflare account id}"

# Pool IDs — populate after creating pools per cloudflare-lb.md. Set
# CF_POOL_DASHBOARD, CF_POOL_LOAN, CF_POOL_LICENSE env vars OR edit
# the defaults below.
POOLS=(
  "pool-dashboard:${CF_POOL_DASHBOARD:-}"
  "pool-loan:${CF_POOL_LOAN:-}"
  "pool-license:${CF_POOL_LICENSE:-}"
)

api() {
  curl -s -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" "$@"
}

for entry in "${POOLS[@]}"; do
  name="${entry%%:*}"
  pool_id="${entry##*:}"
  if [[ -z "$pool_id" ]]; then
    echo "[skip] $name — pool id not set"
    continue
  fi

  curr=$(api "https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools/$pool_id")

  if [[ "$MODE" == "status" ]]; then
    echo "[$name]"
    echo "$curr" | jq -r '.result.origins[] | "  \(.name): enabled=\(.enabled)  addr=\(.address)"'
    continue
  fi

  case "$MODE" in
    to-dr)
      new_origins=$(echo "$curr" | jq '.result.origins | map(
        if   .name == "primary" then .enabled = false
        elif .name == "dr"      then .enabled = true
        else . end)')
      ;;
    to-primary)
      new_origins=$(echo "$curr" | jq '.result.origins | map(
        if   .name == "primary" then .enabled = true
        elif .name == "dr"      then .enabled = false
        else . end)')
      ;;
  esac

  resp=$(api -X PATCH "https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools/$pool_id" \
    -d "{\"origins\": $new_origins}")

  if [[ "$(echo "$resp" | jq -r '.success')" != "true" ]]; then
    echo "[ERROR] $name flip failed:"
    echo "$resp" | jq -r '.errors'
    exit 2
  fi

  echo "[$name] ✓ flipped to $MODE"
  echo "$resp" | jq -r '.result.origins[] | "  \(.name): enabled=\(.enabled)"'
done

echo ""
echo "Cloudflare health checks fire every 60s — allow ~2 min for traffic to fully shift."
