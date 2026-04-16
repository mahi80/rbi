# Licensing Guide

How ACP licensing works — tiers, activation, renewal, and what happens on expiry.

---

## Tiers

| | FREE | PRO ($499/mo) | ENTERPRISE ($2,999/mo) |
|---|---|---|---|
| **Agents** | 5 | 50 | Unlimited |
| **Controls** | 10 (Q1-Q10) | 32 active | 32 active |
| **Business Units** | 1 | 3 | Unlimited |
| **Evolution (RLHF)** | No | Yes | Yes |
| **Swarm governance** | No | No | Yes |
| **Dashboard** | Basic (5 tabs) | Full (11 tabs) | Full + white-label |
| **MCP Gateway** | No | Yes | Yes |
| **On-prem / air-gap** | No | No | Yes |
| **Red teaming** | No | Yes | Yes |
| **Support** | Community | Email (48h) | Dedicated (4h SLA) |

## Activation

### Step 1: Get Your License Key

Contact sales@acp-governance.dev or your ACP account manager. You'll receive:
- A license key: `ACP-PRO-HIND-50A-20270401-abc123...`
- A public key file (for offline validation)

### Step 2: Set the Key

Add to your `.env` file:

```bash
ACP_LICENSE_KEY=ACP-PRO-HIND-50A-20270401-abc123...
```

### Step 3: Restart ACP

```bash
docker compose restart
# Or: python app.py
```

On startup, ACP calls the license server to validate. You'll see:

```
[License] Valid: PRO | 50 agents | 364 days remaining
```

## Live License Server

The ACP License Server is deployed and running on AWS:

| Service | URL | Status |
|---------|-----|--------|
| License Server API | `https://license.acpgovernance.com` | Running (RSA-4096 + AES-256 + HMAC-SHA512) |
| Admin Dashboard | `https://admin.acpgovernance.com` | Running (Google OAuth, admin only) |
| Static IP | `acpgovernance.com` (Elastic IP) | Permanent |

**Admin dashboard** (https://admin.acpgovernance.com):
- Google OAuth: only `kmsb80@gmail.com` can access
- Onboard new customers, generate license keys
- View all customers with usage metrics (agents, cost, heartbeat)
- Revoke, renew, mark churned
- Revenue tracking: total, MRR, per-customer

**Generate a license key:**
```bash
curl -X POST "https://license.acpgovernance.com/api/v1/licenses/generate?admin_key=YOUR_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"customer":"Company-Name","tier":"PRO","max_agents":50,"expiry_days":365}'
```

**Validate a license key (what customer's ACP SDK calls):**
```bash
curl -X POST https://license.acpgovernance.com/api/v1/licenses/validate \
  -H "Content-Type: application/json" \
  -d '{"license_key":"THE_KEY_FROM_GENERATE"}'
```

**Live test results (April 4, 2026):**
```
Generate: ACP-PRO-ABG--7df71ef7 (50 agents, 364 days, PRO tier)
Validate: valid=true, features=[all_controls, evolution, mcp_gateway, red_team]
Heartbeat 42/50: OK, no warnings
Heartbeat 55/50: over_limit=true, warning issued
```

## How Validation Works

```
Your ACP Installation                    ACP License Server (SaaS)
       |                                  https://license.acpgovernance.com
       | On startup:                            |
       | POST /validate {license_key}    ──────>|
       |                                        | Decrypt RSA-4096
       |                                        | Verify HMAC-SHA512
       |                                        | Check expiry
       | <────── {valid, tier, limits, features}|
       |                                        |
       | Cache for 24 hours                     |
       |                                        |
       | Every 24 hours:                        |
       | POST /heartbeat {agent_count}   ──────>|
       |                                        | Track usage
       | <────── {valid, warnings}              |
       |                                        |
       | If server unreachable:                 |
       | Use cached response (7-day grace)      |
```

## Encryption

Your license key is protected by three layers:

| Layer | Algorithm | What It Does |
|-------|-----------|-------------|
| 1 | RSA-4096 | Only ACP vendor can generate keys. You can verify but never forge. |
| 2 | AES-256-GCM | Key contents encrypted. Even with the code, you can't read internals. |
| 3 | HMAC-SHA512 | Any tampering detected. Change one byte = entire key invalid. |

This is the same encryption level used by banks and government systems.

## What Happens at Each Limit

### Agent Limit Reached

```
You have PRO (50 agents).
Agent #50 registered: OK
Agent #51 registered: WARNING "Agent limit exceeded: 51/50"

The warning is logged. Agent still works (soft limit).
Persistent overuse triggers notification to your account manager.
```

### Feature Not Available

```python
# PRO user tries swarm (ENTERPRISE only):
from acp.controls.swarm import ACPSwarm
# License check: "Swarm requires ENTERPRISE tier"
# Feature blocked. Agents still work for other features.
```

### License Expiry Timeline

| Day | What Happens |
|-----|-------------|
| 30 days before | Dashboard shows: "License expires in 30 days" |
| 7 days before | Warning banner on every page |
| Day of expiry | Grace period starts (7 days) |
| Day 1-7 grace | Everything works. Banner: "License expired. Contact sales." |
| Day 8 | ACPGuard raises `LicenseExpired` on new sessions |
| | Existing sessions complete normally (no data loss) |
| | Dashboard read-only (can view but not add agents) |
| After renewal | New key in `.env` → restart → everything works again |

### Server Unreachable

| Scenario | What Happens |
|----------|-------------|
| Server down < 24h | Cached validation used. No impact. |
| Server down 1-7 days | Cached validation used. Warning logged. |
| Server down > 7 days | Grace period expires. Same as license expiry. |
| Air-gapped (ENTERPRISE) | Initial activation online, then offline forever. |

## Renewal

1. Contact your account manager or sales@acp-governance.dev
2. Receive new license key
3. Replace in `.env`: `ACP_LICENSE_KEY=new-key-here`
4. Restart: `docker compose restart`
5. Verify: `curl http://localhost:3000/health`

## Offline / Air-Gapped Usage

ENTERPRISE tier only:

1. Activate online once (initial POST to license server)
2. License cached locally
3. Works offline indefinitely (no heartbeat needed)
4. Annual renewal: connect online briefly, re-cache, disconnect

## FAQ

**Q: Can I use the same key on multiple machines?**
A: Depends on your license. Standard: any machine. Machine-bound: specific hardware only.

**Q: What data does the heartbeat send?**
A: Agent count and total cost only. No business data, no queries, no responses.

**Q: Can I downgrade from PRO to FREE?**
A: Yes. Remove the key from `.env`. ACP runs in FREE mode (5 agents, 10 controls).

**Q: What if I need more than 50 agents but not ENTERPRISE?**
A: Contact sales for a custom PRO+ tier with higher agent limits.
