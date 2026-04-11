# MUST DO — Before Client Delivery

## 1. BUILD BINARY-HARDENED SDK WHEEL

**Status: NOT DONE**
**Priority: CRITICAL**
**Why: Client must NOT receive source code for guard, licensing, integrity, swarm**

```bash
# Build the binary-hardened wheel (compiles to .so/.pyd)
bash deploy/sdk/build-binary.sh

# Output: dist/acp_sdk-0.1.0-py3-none-any.whl (with compiled binaries)
```

**What gets compiled to native binary (unreadable):**
- `acp/guard.py` → `.so` (24 control pipeline — cannot be bypassed)
- `acp/licensing.py` → `.so` (license validation — cannot be patched)
- `acp/integrity.py` → `.so` (tamper detection)
- `acp/controls/swarm.py` → `.so` (multi-agent budget controls)

**After build:** Remove `.py` source files from the wheel. Client gets only `.so` binaries.

**Test:** Install the binary wheel in a fresh venv, run `govern()`, confirm all 24 controls work.

---

## 2. REMOVE SOURCE CODE FROM CLIENT REPO

Before sharing `mahi80/rbi` with client, create a client-specific repo WITHOUT:
- [ ] `acp-license-server/` (license generation — stays internal)
- [ ] `.py` source for guard, licensing, integrity, swarm (replaced by binary `.so/.pyd`)
- [ ] Any internal credentials, API keys, or deployment secrets
- [ ] `CLAUDE.md` (internal context)
- [ ] This file (`MUST_DO_BEFORE_CLIENT_DELIVERY.md`)

---

## 3. TEST BINARY WHEEL END-TO-END

- [ ] Install binary wheel: `pip install dist/acp_sdk-*.whl`
- [ ] Run `govern()` — all 24 controls active
- [ ] Run scanner: `acp-scan` detects framework
- [ ] Run apply: `acp-apply` inserts governance
- [ ] License validation works with binary licensing module
- [ ] SQL injection blocked
- [ ] Content scanner works
- [ ] 85 tests pass with binary wheel

---

## 4. PYTHON VERSION + VIRTUAL ENVIRONMENT

**Status: DOCUMENT FOR CLIENT**
**Priority: HIGH**

**Supported Python versions:**
- Python 3.10 (minimum)
- Python 3.11 (recommended for production)
- Python 3.12 (recommended — used in Docker images)
- Python 3.13+ (compatible but not tested in production)

**Virtual environment setup (include in client onboarding):**
```bash
# Create venv
python3.12 -m venv .venv
source .venv/bin/activate    # Linux/Mac
.venv\Scripts\activate       # Windows

# Install SDK
pip install acp_sdk-0.1.0-py3-none-any.whl

# Verify
python -c "from acp import govern; print('ACP SDK ready')"
```

**Docker base image:** `python:3.12-slim` (all Dockerfiles use this)

**Client checklist:**
- [ ] Confirm client's Python version is 3.10+
- [ ] Confirm client uses venv or conda (not system Python)
- [ ] Binary wheel (.so) is built for client's Python version (e.g., cpython-312)
- [ ] If client uses Python 3.10 or 3.11, rebuild binary wheel targeting that version

---

## 5. INFRASTRUCTURE SIZING GUIDE

### Minimum Requirements (Must Run Smoothly)

| Component | Minimum | Purpose |
|-----------|---------|---------|
| **CPU** | 2 vCPU | Dashboard API + governance pipeline |
| **RAM** | 4 GB | FastAPI + React + SDK controls in memory |
| **Disk** | 20 GB | PostgreSQL data + Docker images + logs |
| **PostgreSQL** | 2 vCPU, 4 GB RAM, 32 GB storage | 18-20 tables, audit logs, trace spans |
| **Redis** | 1 GB | Session state, heartbeat cache, loop counters |
| **Python** | 3.10+ (3.12 recommended) | SDK runtime |
| **Network** | Outbound HTTPS to license.acpgovernance.com | Daily license validation |

### Sizing by Agent Count

| Scale | Agents | Dashboard VM | PostgreSQL | Redis | Monthly Cost |
|-------|--------|-------------|-----------|-------|-------------|
| **Pilot** | 1-5 | 2 vCPU / 4 GB | db.t3.micro / B1ms | 1 GB Basic | **~$30/mo** |
| **Small** | 5-25 | 2 vCPU / 8 GB | db.t3.small / B2s | 2 GB Standard | **~$80/mo** |
| **Medium** | 25-50 | 4 vCPU / 16 GB | db.t3.medium / GP_D2s_v3 | 4 GB Standard | **~$180/mo** |
| **Large** | 50-100 | 8 vCPU / 32 GB | db.r6g.large / GP_D4s_v3 | 8 GB Premium | **~$400/mo** |
| **Enterprise** | 100-500 | 16 vCPU / 64 GB (multi-node) | db.r6g.xlarge + Read Replica | 16 GB Cluster | **~$1,200/mo** |

### What Scales With Agent Count

| Resource | What grows | Why |
|----------|-----------|-----|
| **PostgreSQL storage** | +1 GB per agent per month | Audit logs (every tool call), trace spans (every LLM call) |
| **PostgreSQL CPU** | +0.1 vCPU per 10 agents | Heartbeat writes every 10s per agent |
| **Redis memory** | +50 MB per agent | Session state, cost accumulators, loop counters |
| **Dashboard CPU** | +0.1 vCPU per 10 agents | API requests, WebSocket connections |
| **Network** | +1 KB/s per agent | Heartbeat + audit + trace batches |

### What Does NOT Scale (Fixed Cost)

| Resource | Size | Why fixed |
|----------|------|-----------|
| React frontend | ~5 MB static | Served once, cached by browser |
| SDK binary | ~2 MB wheel | Installed once on agent |
| Compliance engine | Minimal CPU | 6 frameworks scored on heartbeat |
| Content scanner | Minimal CPU | 40 regex patterns, microsecond per check |
| License validation | 1 call/day | Daily phone-home only |

### Azure Sizing (Terraform variables)

```hcl
# Pilot (1-5 agents)
db_ha_enabled  = false
database_type  = "flexible"
# Uses B_Standard_B1ms automatically

# Production (25+ agents)
db_ha_enabled  = true
database_type  = "flexible"
# Upgrades to GP_Standard_D2s_v3 + Zone-Redundant automatically
```

### AWS Sizing (Terraform variables)

```hcl
# Pilot (1-5 agents)
db_ha_enabled  = false
# Uses db.t3.micro automatically

# Production (25+ agents)
db_ha_enabled  = true
# Upgrades to db.t3.medium + Multi-AZ automatically
```

### Database Retention & Cleanup

| Table | Growth rate | Recommended retention | Cleanup |
|-------|-----------|----------------------|---------|
| `audit_log` | ~100 rows/agent/day | 90 days | Cron: DELETE WHERE created_at < NOW() - INTERVAL '90 days' |
| `trace_spans` | ~50 rows/agent/day | 30 days | Cron: DELETE WHERE started_at < NOW() - INTERVAL '30 days' |
| `compliance_scores` | ~10 rows/agent/day | 365 days | Annual archive |
| `drift_snapshots` | ~5 rows/agent/day | 180 days | Semi-annual archive |
| `evolution_runs` | ~1 row/agent/month | Forever | No cleanup needed |
| All other tables | Minimal | Forever | No cleanup needed |

---

## 6. VERIFY LICENSE ANTI-TAMPERING

- [ ] Binary licensing module rejects expired keys
- [ ] Binary licensing module rejects wrong org fingerprint
- [ ] Cannot monkey-patch `is_valid()` to return True
- [ ] Daily phone-home works from binary module
