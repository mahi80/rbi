# 20-Agent Unlimited Lifetime License Setup

ACP ships to clients with a **20-agent PRO license, unlimited lifetime, 32 active controls**.

There are two ways to activate this — pick based on your environment.

---

## Option A: Embedded PRO mode (recommended for clients)

**Best when:**
- Air-gapped / no outbound internet
- Simpler (no license server dependency)
- No expiry concerns

**Setup:**

Add these environment variables to your deployment:
```bash
ACP_LICENSE_KEY=              # leave empty
ACP_MAX_AGENTS=20             # cap at 20 agents
ACP_DASHBOARD_URL=https://dashboard.yourcompany.com   # your own dashboard
```

That's it. No license server calls, no expiry, no phone-home. The SDK and dashboard both recognize this as a valid PRO deployment.

**What the client gets:**
- 20 agents (hard cap)
- 32 active governance controls
- No expiry
- All features (evolution, MCP gateway, red team, dashboard, swarm)
- Works fully offline

**Limitations:**
- Cannot be upgraded to unlimited agents without a new license key
- Cannot exceed 20 agents (attempting to register a 21st returns HTTP 403)

---

## Option B: Custom ENTERPRISE license key

**Best when:**
- Client has outbound internet
- You want cryptographic binding to the client's org fingerprint
- Anti-piracy / non-transferability matters
- Professional services / billable deployment

**Setup:**

### Step 1 — Generate the license key (admin side)

Email `kmsb80@gmail.com` with:
- **Customer name**: e.g. "HDFC-Securities"
- **Max agents**: 20
- **Expiry days**: 36500 (100 years = effectively unlimited)
- **Tier**: ENTERPRISE
- **Features**: all_controls, evolution, mcp_gateway, red_team, dashboard_full, swarm, on_prem

Or if you have admin access to the license server:
```bash
curl -X POST "https://license.acpgovernance.com/api/v1/licenses/generate" \
  -H "Content-Type: application/json" \
  -H "X-Admin-Key: $ACP_ADMIN_KEY" \
  -d '{
    "customer": "HDFC-Securities",
    "tier": "ENTERPRISE",
    "max_agents": 20,
    "expiry_days": 36500,
    "features": ["all_controls", "evolution", "mcp_gateway", "red_team", "dashboard_full", "swarm", "on_prem"]
  }'
```

Response:
```json
{
  "license_key": "eyJ2IjoxLCJuIjoiZm5IV2RqMktWRzU5dmkzWCIsIm...",
  "license_id": "ACP-ENT-HDFC-abc123",
  "expires_at": "2126-04-17T00:00:00Z"
}
```

### Step 2 — Activate on the client dashboard

**Via UI (recommended):**
1. Deploy the dashboard (see your cloud guide)
2. Sign in with admin credentials
3. Sidebar → **License**
4. Paste license key → Click **Activate**
5. Done. Key is persisted in the database (survives container restart)

**Via environment variable:**
```bash
ACP_LICENSE_KEY=eyJ2IjoxLCJuIjoiZm5IV2RqMktWRzU5dmkzWCIsIm...
ACP_LICENSE_SERVER=https://license.acpgovernance.com   # default
```

### Step 3 — Verify

```bash
curl https://dashboard.yourcompany.com/api/license
# Response:
# {
#   "valid": true,
#   "tier": "ENTERPRISE",
#   "customer": "HDFC-Securities",
#   "max_agents": 20,
#   "agents_used": 0,
#   "days_remaining": 36499,
#   "features": ["all_controls", "evolution", ...]
# }
```

---

## How it works under the hood

### Embedded PRO mode
- `ACPGuard` checks `ACP_LICENSE_KEY` env var → empty
- Falls back to "PRO (Embedded)" tier: `{valid: true, max_agents: 20 (via ACP_MAX_AGENTS), controls_enabled: 32, days_remaining: 9999}`
- No network calls, no expiry checks
- Code path: `acp-dashboard/app.py` → `_validate_license_with_server()` → embedded-PRO branch

### ENTERPRISE key mode
- License key is RSA-4096 signed + AES-256-GCM encrypted + HMAC-SHA512 tamper-checked
- On dashboard startup, background thread (`license-cron`) calls `POST /api/v1/licenses/validate` every 24 hours
- Bound to org fingerprint (SHA256 of hostname + MAC + IP prefix) on first validation
- 3-day offline grace period if license server unreachable
- Fully described in [`../enterprise-deployment/05-licensing.md`](../enterprise-deployment/05-licensing.md)

---

## When to upgrade from 20 → more agents

If the client grows beyond 20 agents:

1. Email `kmsb80@gmail.com` for a new license key with higher `max_agents`
2. Go to dashboard → License → paste new key → Activate
3. Zero downtime (key replacement is hot-swappable)

---

## Security notes

- **Don't check license keys into git.** Use:
  - AWS Secrets Manager / Systems Manager Parameter Store
  - Azure Key Vault
  - GCP Secret Manager
  - Kubernetes Secret
- **Rotate keys every 12 months** even with 100-year expiry (security hygiene)
- **Revoke keys immediately** if compromised: `POST /api/v1/licenses/{id}/revoke`

---

## Summary

| Option | Setup | Internet | Org binding | Best for |
|---|---|---|---|---|
| **A: Embedded PRO** | `ACP_MAX_AGENTS=20` | Not needed | None | Air-gap, simple, offline |
| **B: ENTERPRISE key** | Paste key in UI | Required | Cryptographic | Enterprise, audit, anti-piracy |

Both give you 20 agents, 32 controls, unlimited lifetime.
