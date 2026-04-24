# Cloudflare Load Balancer — setup + failover for ACP DR

Cloudflare Load Balancer (~$5/mo starter plan) handles health-checked
failover for all three ACP domains. On origin failure, 30-second
automatic failover. No DNS TTL to wait for.

## Pools + monitors + LBs to create

### Pools (three, one per service type)

| Pool name | Origin #1 (primary) | Origin #2 (DR) | Health check |
|---|---|---|---|
| `pool-dashboard` | `20.219.134.205` (vm-mirofish) | `<DR VM public IP>` (terraform output) | `GET https://dashboard.acpgovernance.com/api/health` expect 200 |
| `pool-loan` | same `20.219.134.205` | same `<DR VM public IP>` | `GET https://loan.acpgovernance.com/` expect 200 |
| `pool-license` | `34.233.166.175` (us-east-1) | `<us-west-2 DR EC2>` | `GET https://license.acpgovernance.com/health` expect 200 |

### Monitor settings (same for all three)

- **Type**: HTTPS
- **Method**: GET
- **Interval**: 60 seconds
- **Timeout**: 5 seconds
- **Retries**: 2
- **Follow redirects**: off
- **Expected codes**: 200

### Load Balancer settings

| LB hostname | Pool | Fallback pool |
|---|---|---|
| `dashboard.acpgovernance.com` | `pool-dashboard` | — |
| `loan.acpgovernance.com` | `pool-loan` | — |
| `license.acpgovernance.com` | `pool-license` | — |

Within each pool, **origins are weighted**:
- Primary: weight `1`, enabled
- DR: weight `1`, **disabled by default** (cold standby)

On activation, enable the DR origin via the Cloudflare API. No TTL wait.

## Create the three LBs via Cloudflare API

Replace the placeholders before running.

```bash
# Prereq: get a Cloudflare API token with Zone:DNS:Edit + Zone:Load Balancers:Edit
export CF_TOKEN="<your-cloudflare-api-token>"
export CF_ZONE="<acpgovernance.com zone ID>"
export CF_ACCOUNT="<your cloudflare account ID>"

# 1. Create monitor
MON_ID=$(curl -sX POST https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/monitors \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "type": "https",
    "description": "ACP health monitor",
    "method": "GET",
    "path": "/api/health",
    "expected_codes": "200",
    "interval": 60,
    "retries": 2,
    "timeout": 5,
    "follow_redirects": false
  }' | jq -r '.result.id')

# 2. Create pool-dashboard
POOL_DASH=$(curl -sX POST https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d "{
    \"name\": \"pool-dashboard\",
    \"description\": \"ACP dashboard primary + DR\",
    \"monitor\": \"$MON_ID\",
    \"enabled\": true,
    \"minimum_origins\": 1,
    \"origins\": [
      { \"name\": \"primary\", \"address\": \"20.219.134.205\", \"enabled\": true,  \"weight\": 1 },
      { \"name\": \"dr\",      \"address\": \"<DR VM IP>\",    \"enabled\": false, \"weight\": 1 }
    ]
  }" | jq -r '.result.id')

# 3. Create LB
curl -sX POST https://api.cloudflare.com/client/v4/zones/$CF_ZONE/load_balancers \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d "{
    \"name\": \"dashboard.acpgovernance.com\",
    \"default_pools\": [\"$POOL_DASH\"],
    \"fallback_pool\": \"$POOL_DASH\",
    \"proxied\": true,
    \"steering_policy\": \"off\"
  }"

# Repeat for pool-loan and pool-license (similar commands — path differs
# for the loan monitor; see the table above).
```

## Failover flip script

On DR activation, you need to **enable the DR origin** and optionally
**disable primary** (otherwise Cloudflare will hunt between them every
60s and keep shifting traffic).

Save as `scripts/cloudflare-flip.sh`:

```bash
#!/usr/bin/env bash
# Usage: cloudflare-flip.sh {to-dr|to-primary}
set -euo pipefail
MODE="${1:-}"
[[ "$MODE" != "to-dr" && "$MODE" != "to-primary" ]] && {
  echo "Usage: $0 {to-dr|to-primary}"; exit 1
}

export CF_TOKEN="${CF_TOKEN:?set CF_TOKEN env var}"
export CF_ACCOUNT="${CF_ACCOUNT:?set CF_ACCOUNT env var}"

# Set these to your pool IDs once after creation.
POOLS=(
  "<pool-dashboard-id>"
  "<pool-loan-id>"
  "<pool-license-id>"
)

for POOL in "${POOLS[@]}"; do
  current=$(curl -s https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools/$POOL \
    -H "Authorization: Bearer $CF_TOKEN")

  if [[ "$MODE" == "to-dr" ]]; then
    new_origins=$(echo "$current" | jq '.result.origins | map(
      if   .name == "primary" then .enabled = false
      elif .name == "dr"      then .enabled = true
      else . end)')
  else
    new_origins=$(echo "$current" | jq '.result.origins | map(
      if   .name == "primary" then .enabled = true
      elif .name == "dr"      then .enabled = false
      else . end)')
  fi

  curl -sX PATCH https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools/$POOL \
    -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
    -d "{\"origins\": $new_origins}" \
    | jq '.result.origins[] | "\(.name): enabled=\(.enabled)"'
done

echo "✓ Cloudflare pools flipped: $MODE"
```

Set `CF_TOKEN`, `CF_ACCOUNT`, and the three pool IDs as env vars or
edit the script. Keep these creds in Azure Key Vault (not in the
committed script).

## Fallback (no Cloudflare LB, DIY)

If Cloudflare LB budget becomes an issue, drop to manual DNS flip:

```bash
# Change dashboard A record to point at DR VM IP:
curl -sX PATCH "https://api.cloudflare.com/client/v4/zones/$CF_ZONE/dns_records/<record-id>" \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d '{"type":"A","name":"dashboard.acpgovernance.com","content":"<DR VM IP>","ttl":60}'
```

Loses the 30-second automatic failover but saves $5/mo.
