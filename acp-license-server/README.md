# ACP License Server

Enterprise licensing microservice with RSA-4096 + AES-256-GCM + HMAC-SHA512 encryption, org fingerprint binding, and daily validation.

## Architecture

```
Admin Dashboard (port 4001)          SDK (customer's agent)
  admin.acpgovernance.com              govern(agent, license_key="...")
         |                                      |
         v                                      v
  License Server (port 4000)  <------>  POST /api/v1/licenses/validate
  license.acpgovernance.com              + org_fingerprint binding
         |                               + daily phone-home (24h)
         v
  PostgreSQL (licenses + usage)
```

## Anti-Sharing Protection

Licenses are **bound on first use**. When a customer first validates their license key, the server records a unique **org fingerprint** (SHA256 of hostname + MAC + IP prefix + OS). Any subsequent validation from a different environment is rejected.

```
Customer A validates → server records fingerprint_A
Customer B steals key → fingerprint_B != fingerprint_A → REJECTED
```

| Protection | How It Works |
|------------|-------------|
| Org Fingerprint | SHA256 of hostname + MAC + IP + OS per deployment |
| First-Use Binding | Server locks license to first org that validates |
| Daily Phone-Home | SDK revalidates every 24h, degrades to FREE on failure |
| 3-Day Grace | Offline tolerance before license fails |
| Per-License Agent Count | Agents counted by BU, not globally |
| Machine Audit Trail | All machine IDs that used a license are tracked |
| Admin Unbind | Re-bind license to new customer via admin dashboard |

## Quick Start

### Local Development

```bash
cd acp-license-server
pip install -r requirements.txt

export ACP_LICENSE_SECRET="your-super-secret-key"
export ACP_ADMIN_KEY="your-admin-api-key"

python app.py
# License server running on http://localhost:4000
```

### Docker

```bash
docker build -t acp-license-server .
docker run -p 4000:4000 \
  -e ACP_LICENSE_SECRET="your-super-secret-key" \
  -e ACP_ADMIN_KEY="your-admin-api-key" \
  -e ACP_LICENSE_DB_URL="postgresql://user:pass@db:5432/acp_licenses" \
  -v acp-keys:/app/keys \
  acp-license-server
```

### Admin Dashboard

```bash
export GOOGLE_CLIENT_ID="your-google-client-id"
export GOOGLE_CLIENT_SECRET="your-google-client-secret"
export ACP_ADMIN_EMAIL="kmsb80@gmail.com"

python admin_dashboard.py
# Admin dashboard on http://localhost:4001
```

## API Endpoints

### Generate License (Admin Only)

```bash
curl -X POST http://localhost:4000/api/v1/licenses/generate \
  -H "Authorization: Bearer YOUR_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "customer": "Jindal Stainless",
    "tier": "ENTERPRISE",
    "max_agents": 200,
    "allowed_bus": ["jindal", "manufacturing", "quality"],
    "contact_email": "cdo@jindalstainless.com",
    "expiry_days": 365
  }'
```

Response:
```json
{
  "license_id": "ACP-ENT-JIND-7df71ef7",
  "license_key": "eyJ2IjoxLCJuIjoi...",
  "tier": "ENTERPRISE",
  "max_agents": 200,
  "expiry": "2027-04-10T00:00:00"
}
```

### Validate License (SDK calls this)

```bash
curl -X POST http://localhost:4000/api/v1/licenses/validate \
  -H "Content-Type: application/json" \
  -d '{
    "license_key": "eyJ2IjoxLCJuIjoi...",
    "machine_id": "abc123def456",
    "org_fingerprint": "a1b2c3d4e5f6..."
  }'
```

Response (success):
```json
{
  "valid": true,
  "license_id": "ACP-ENT-JIND-7df71ef7",
  "customer": "Jindal Stainless",
  "tier": "ENTERPRISE",
  "max_agents": 200,
  "allowed_bus": ["jindal", "manufacturing", "quality"],
  "days_remaining": 364
}
```

Response (sharing detected):
```json
{
  "valid": false,
  "error": "License is bound to a different organization. Contact admin@acpgovernance.com to transfer."
}
```

### Usage Heartbeat (SDK sends daily)

```bash
curl -X POST http://localhost:4000/api/v1/licenses/heartbeat \
  -H "Content-Type: application/json" \
  -d '{
    "license_key": "eyJ2IjoxLCJuIjoi...",
    "agent_count": 42,
    "total_cost_usd": 150.25,
    "machine_id": "abc123def456",
    "org_fingerprint": "a1b2c3d4e5f6..."
  }'
```

### Revoke License (Admin Only)

```bash
curl -X POST http://localhost:4000/api/v1/licenses/ACP-ENT-JIND-7df71ef7/revoke \
  -H "Authorization: Bearer YOUR_ADMIN_KEY"
```

### Unbind Org Fingerprint (Admin Only)

Re-bind a license to a new customer (e.g., customer migrated to new infrastructure):

```bash
curl -X POST http://localhost:4000/api/v1/licenses/ACP-ENT-JIND-7df71ef7/unbind \
  -H "Authorization: Bearer YOUR_ADMIN_KEY"
```

### Check License Status (Admin Only)

```bash
curl http://localhost:4000/api/v1/licenses/ACP-ENT-JIND-7df71ef7/status \
  -H "Authorization: Bearer YOUR_ADMIN_KEY"
```

### List All Customers (Admin Only)

```bash
curl http://localhost:4000/api/v1/admin/customers \
  -H "Authorization: Bearer YOUR_ADMIN_KEY"
```

### Get Public Key (Public)

```bash
curl http://localhost:4000/api/v1/public-key
```

## Tier Definitions

| Tier | Max Agents | Controls | Features | Price |
|------|-----------|----------|----------|-------|
| FREE | 5 | 10 | basic_controls | Free |
| PRO | 50 | 24 | all_controls, evolution, mcp_gateway, red_team | $499/mo |
| ENTERPRISE | Unlimited | 24 | All PRO + swarm, on_prem, white_label, custom_adapters | $2,999/mo |

## Cryptography

Three-layer protection on every license key:

1. **RSA-4096 Signing** — Only the server (private key) can generate licenses. Anyone (public key) can verify.
2. **AES-256-GCM Encryption** — License payload is encrypted. Cannot be read without `ACP_LICENSE_SECRET`.
3. **HMAC-SHA512 Integrity** — Any tampering with the encrypted blob is detected.

Keys are auto-generated on first run and stored in `/keys/`. Mount this as a Docker volume to persist across restarts.

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ACP_LICENSE_SECRET` | Yes | — | Server-side secret for AES + HMAC (change in production) |
| `ACP_ADMIN_KEY` | Yes | random | Admin API key for license generation/revocation |
| `ACP_LICENSE_DB_URL` | No | `sqlite:///licenses.db` | Database URL (PostgreSQL for production) |
| `ACP_LICENSE_PORT` | No | `4000` | Server port |
| `GOOGLE_CLIENT_ID` | No | — | Google OAuth for admin dashboard |
| `GOOGLE_CLIENT_SECRET` | No | — | Google OAuth for admin dashboard |
| `ACP_ADMIN_EMAIL` | No | `kmsb80@gmail.com` | Admin email allowed to access dashboard |

## SDK Integration

The SDK handles license validation automatically when `govern()` is called:

```python
from acp import govern

# License key + server URL from env vars or args
agent = govern(agent, "my-agent",
    license_key="ACP-ENT-JIND-...",  # or set ACP_LICENSE_KEY env var
    bu="jindal",
    budget=3.0,
)

# What happens automatically:
# 1. SDK generates org fingerprint (hostname + MAC + IP + OS)
# 2. Validates with license server (sends fingerprint)
# 3. Server binds license to this org on first use
# 4. Starts daily revalidation thread (every 24h)
# 5. If validation fails → degrades to FREE tier (5 agents, 10 controls)
# 6. 3-day offline grace period if server unreachable
```

## File Structure

```
acp-license-server/
  app.py              License server (FastAPI, port 4000)
  admin_dashboard.py   Admin dashboard (HTMX, port 4001, Google OAuth)
  crypto.py            RSA-4096 + AES-256-GCM + HMAC-SHA512 encryption
  requirements.txt     Python dependencies
  Dockerfile           Docker build
  keys/                RSA key pair (auto-generated, mount as volume)
  deploy/              Deployment configs
```

## Live Deployment

| Service | URL |
|---------|-----|
| License Server | https://license.acpgovernance.com |
| Admin Dashboard | https://admin.acpgovernance.com |
