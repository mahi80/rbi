# Cloudflare Load Balancer — setup + failover for ACP DR

Cloudflare Load Balancer (~$5/mo starter plan) handles health-checked
failover for the two public ACP domains. On origin failure, 30-second
automatic failover. No DNS TTL to wait for.

## Scope

Two pools, two load balancers:

| LB hostname | Pool | Upstream port | What it serves |
|---|---|---|---|
| `dashboard.acpgovernance.com` | `pool-dashboard` | 443 (nginx → :8080) | ACP governance dashboard + operator UI |
| `license.acpgovernance.com`   | `pool-license`   | 443 (nginx → :4000) | SDK license validation (monolithic with dashboard) |

**Not in Cloudflare LB**:
- `loan.acpgovernance.com` — loan app is optional demo infrastructure;
  customers bring their own agents. Keep its DNS record as a direct
  A-record to primary only. If you later decide to DR loan app, add a
  third pool using the same pattern.

## Pool origins

Both pools share the same two origins (dashboard + license are in the
same monolithic `acp-google` container). Only the Cloudflare monitor
path differs.

| Pool | Origin `primary` | Origin `dr` |
|---|---|---|
| `pool-dashboard` | `20.219.134.205` (vm-mirofish, Azure Central India) | `<DR VM public IP>` (terraform output `dr_vm_public_ip`) |
| `pool-license`   | `20.219.134.205` (same VM, different upstream port via nginx) | `<DR VM public IP>` (same VM, different upstream port via nginx) |

Weights: primary = `1` enabled, DR = `1` **disabled by default** (cold
standby). `cloudflare-flip.sh` toggles the enabled flags on activation.

## Monitors

| Pool | Path | Expected codes |
|---|---|---|
| `pool-dashboard` | `GET /api/health` | 200 |
| `pool-license`   | `GET /api/v1/public-key` | 200 |

(Both: HTTPS, 60s interval, 5s timeout, 2 retries, no redirect follow.)

## Provisioning via Cloudflare API

Prereq: Cloudflare API token with `Zone.Load Balancers.Edit` + `Zone.DNS.Edit`.

```bash
export CF_TOKEN="<your-cloudflare-api-token>"
export CF_ZONE="<acpgovernance.com zone ID>"
export CF_ACCOUNT="<your cloudflare account ID>"

# 1. Monitor for dashboard pool (expects /api/health)
MON_DASH=$(curl -sX POST https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/monitors \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "type": "https",
    "description": "ACP dashboard health",
    "method": "GET", "path": "/api/health",
    "expected_codes": "200",
    "interval": 60, "retries": 2, "timeout": 5,
    "follow_redirects": false
  }' | jq -r '.result.id')

# 2. Monitor for license pool (expects /api/v1/public-key)
MON_LIC=$(curl -sX POST https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/monitors \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "type": "https",
    "description": "ACP license server health",
    "method": "GET", "path": "/api/v1/public-key",
    "expected_codes": "200",
    "interval": 60, "retries": 2, "timeout": 5,
    "follow_redirects": false
  }' | jq -r '.result.id')

# 3. pool-dashboard
POOL_DASH=$(curl -sX POST https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d "{
    \"name\": \"pool-dashboard\",
    \"description\": \"ACP dashboard primary + DR\",
    \"monitor\": \"$MON_DASH\",
    \"enabled\": true, \"minimum_origins\": 1,
    \"origins\": [
      { \"name\": \"primary\", \"address\": \"20.219.134.205\", \"enabled\": true,  \"weight\": 1 },
      { \"name\": \"dr\",      \"address\": \"<DR VM IP>\",    \"enabled\": false, \"weight\": 1 }
    ]
  }" | jq -r '.result.id')
echo "export CF_POOL_DASHBOARD=$POOL_DASH"

# 4. pool-license
POOL_LIC=$(curl -sX POST https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT/load_balancers/pools \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d "{
    \"name\": \"pool-license\",
    \"description\": \"ACP license server primary + DR (monolithic w/ dashboard)\",
    \"monitor\": \"$MON_LIC\",
    \"enabled\": true, \"minimum_origins\": 1,
    \"origins\": [
      { \"name\": \"primary\", \"address\": \"20.219.134.205\", \"enabled\": true,  \"weight\": 1 },
      { \"name\": \"dr\",      \"address\": \"<DR VM IP>\",    \"enabled\": false, \"weight\": 1 }
    ]
  }" | jq -r '.result.id')
echo "export CF_POOL_LICENSE=$POOL_LIC"

# 5. Load balancers
for lb in dashboard license; do
  pool_var="POOL_$(echo $lb | tr '[:lower:]' '[:upper:]')"
  curl -sX POST https://api.cloudflare.com/client/v4/zones/$CF_ZONE/load_balancers \
    -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
    -d "{
      \"name\": \"$lb.acpgovernance.com\",
      \"default_pools\": [\"${!pool_var}\"],
      \"fallback_pool\": \"${!pool_var}\",
      \"proxied\": true, \"steering_policy\": \"off\"
    }" | jq '.result.name'
done
```

Save the exported `CF_POOL_DASHBOARD` and `CF_POOL_LICENSE` env vars —
`scripts/cloudflare-flip.sh` reads them.

## Activation flip

On DR activation, enable the DR origin and disable primary in both
pools:

```bash
export CF_TOKEN=...
export CF_ACCOUNT=...
export CF_POOL_DASHBOARD=...
export CF_POOL_LICENSE=...
./scripts/cloudflare-flip.sh to-dr
```

Cloudflare health-check cadence is 60 seconds; allow ~2 minutes for
full traffic shift.

## Fallback without Cloudflare LB ($5/mo saved)

If budget becomes an issue, drop the LB and do a manual DNS flip at
activation time:

```bash
# Change A record for dashboard.acpgovernance.com to DR VM:
curl -sX PATCH "https://api.cloudflare.com/client/v4/zones/$CF_ZONE/dns_records/<dashboard-record-id>" \
  -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  -d '{"type":"A","name":"dashboard.acpgovernance.com","content":"<DR VM IP>","ttl":60}'
# Repeat for license.acpgovernance.com
```

Loses the automatic 30-second failover but saves $5/mo. Trade-off for a
test-mode platform.
