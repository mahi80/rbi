# Troubleshooting — Installation Issues

Common errors and fixes, organized by layer.

---

## Docker container issues

### "ACP_DATABASE_URL is required"
**Cause:** Env var not set or malformed.
**Fix:** Check `.env` file or `--env-file` path. Format: `postgresql://user:password@host:5432/dbname?sslmode=require`

### Container keeps restarting
```bash
docker logs acp-dashboard --tail 50
```
Common reasons:
- DB unreachable → check network, security groups, firewall rules
- Invalid `ACP_DASHBOARD_SECRET_KEY` (must be at least 32 chars)
- Missing `ACP_API_KEY`

### "Port 3000 already in use"
**Fix:** Stop the other process or change port mapping: `-p 8080:3000`

---

## PostgreSQL issues

### AWS RDS: connection timeout
- Verify security group allows port 5432 from app's security group
- Check RDS is in same VPC as app
- Verify subnet group has at least 2 AZs

### Azure Flex: "subnet must be delegated"
**Fix:**
```bash
az network vnet subnet update -g $RG --vnet-name acp-vnet -n subnet-db \
  --delegations Microsoft.DBforPostgreSQL/flexibleServers
```

### GCP Cloud SQL: "failed to connect to private IP"
**Fix:** VPC Peering must exist.
```bash
gcloud services vpc-peerings list --network=acp-vpc
# Should list servicenetworking.googleapis.com

# If missing:
gcloud compute addresses create google-managed-services-acp-vpc \
  --global --purpose=VPC_PEERING --prefix-length=16 --network=acp-vpc
gcloud services vpc-peerings connect \
  --service=servicenetworking.googleapis.com \
  --ranges=google-managed-services-acp-vpc --network=acp-vpc
```

### SSL connection error
**Fix:** Add `?sslmode=require` to `ACP_DATABASE_URL`. Or if managed service forces SSL: `?sslmode=require&sslrootcert=/path/to/rds-ca.pem`.

### "password authentication failed"
- Check password in Secrets Manager / Key Vault / Secret Manager matches what you set
- Escape special characters in URL: `@` → `%40`, `:` → `%3A`, etc.

---

## Redis issues

### AWS ElastiCache: "NOAUTH authentication required"
**Fix:** Include auth token in URL:
```
redis://:PASSWORD@host:6379/0     # non-TLS (not recommended)
rediss://:PASSWORD@host:6379/0    # TLS (recommended — double s)
```

### Azure Cache for Redis: SSL error
- Default port for TLS is **6380** (not 6379)
- URL format: `rediss://:<access-key>@<hostname>:6380/0`

### GCP Memorystore: connection refused
- TLS port is **6378** (not 6379 or 6380)
- Must use `rediss://` scheme
- Check `connect_mode=PRIVATE_SERVICE_ACCESS` and VPC peering exists

### Redis memory full
```bash
docker exec acp-redis redis-cli -a PASSWORD info memory
```
If `used_memory > maxmemory`, either:
- Increase maxmemory: `--maxmemory 1gb`
- Check eviction policy: `--maxmemory-policy allkeys-lru`

---

## Load balancer / SSL

### AWS ALB: 502 Bad Gateway
- Target group health check failing — check `/health` returns 200 directly on the instance
- Security group: ALB SG must allow port 3000 from ALB SG → App SG
- Instance health: `aws elbv2 describe-target-health --target-group-arn <arn>`

### Azure App Gateway: 502 / unhealthy
- Backend health probe — verify `/health` returns 200
- Check NSG: App Gateway subnet must be able to reach VM subnet on port 3000
- Known issue: App Gateway needs its own subnet (cannot share with VMs)

### GCP LB: managed SSL stuck in PROVISIONING
**Fix:** Google-managed certs require the domain's DNS A record to resolve to the LB IP **before** provisioning can complete.
```bash
gcloud compute ssl-certificates describe acp-ssl --global
# Wait for "ACTIVE" status. Can take up to 60 min after DNS propagates.
```

### Self-signed cert: browser warning
- Expected. Import the cert manually or use a corporate CA.
- For Chrome/Firefox: visit `chrome://settings/certificates` → Import

---

## License / activation

### "License Invalid" on dashboard UI
Possible causes:
1. **ACP_LICENSE_KEY set but key is bound to different org fingerprint**
   - Fix: Clear the env var to fall back to Embedded PRO, or unbind via admin panel
2. **License server unreachable** (enterprise mode only)
   - Check outbound HTTPS to `license.acpgovernance.com` is allowed
3. **License expired**
   - Request a new key

### "FREE tier" showing instead of PRO (20 agents)
**Cause:** `ACP_MAX_AGENTS` not set or is empty.
**Fix:** Add to env: `ACP_MAX_AGENTS=20`

### License didn't persist across restart
**Cause:** Activated via UI but DB wasn't writable or migration 014 didn't run.
**Fix:** Check `platform_settings` table exists:
```sql
SELECT * FROM platform_settings WHERE key = 'license_key';
```
If missing: `alembic upgrade head` inside the container.

---

## Authentication / SSO

### Google OAuth: "redirect_uri_mismatch"
**Fix:** In Google Cloud Console → OAuth 2.0 Client → Authorized redirect URIs, add **exactly**: `https://yourdomain.com/auth/callback`

### SAML: "invalid signature"
- Ensure IdP's public cert matches what's in `SAML_METADATA_URL`
- Check clock skew on server (must be within 5 min of IdP)

### OIDC: "unsupported_grant_type"
- OIDC provider must support Authorization Code flow
- Check discovery URL returns valid metadata: `curl $OIDC_DISCOVERY_URL`

---

## Heartbeat buffer / scalability

### "Redis: Connection refused" in logs but Redis is running
**Cause:** Redis IP changed after container restart.
**Fix:** Redis and app must be on same Docker network, or use container name:
```
ACP_REDIS_URL=redis://:PASSWORD@acp-redis:6379/0   # DNS-resolvable within Docker network
```

### Heartbeats buffered but never flushed to DB
Check `/health/detailed`:
```bash
curl https://dashboard.yourcompany.com/health/detailed | jq
```
- `background_threads.heartbeat_flush` should be `true`
- If false: check container logs for startup errors in `hb-flush` thread
- Restart container

### Heartbeat buffer memory growing
- Normal if many agents; check `maxmemory` on Redis
- Each heartbeat takes ~1KB; 1000 agents × 1KB × 60s TTL = 60MB. Set `maxmemory 512mb` as safe ceiling.

---

## Agent side (SDK)

### `govern()` import fails
```bash
python -c "from acp import govern; print('OK')"
```
- If `ModuleNotFoundError: No module named 'acp'`: `pip install acp-sdk` not run
- If `ImportError: cannot import name`: wrong Python version (need 3.10+)

### Agent not appearing on dashboard
Check agent logs — should see:
```
[ACP] Agent registered with dashboard
[ACP] Heartbeat sent to dashboard
```
If not:
- `ACP_DASHBOARD_URL` wrong
- `ACP_API_KEY` mismatch
- Network block (firewall)

### SSL verification failed (corporate CA)
```bash
export REQUESTS_CA_BUNDLE=/etc/ssl/certs/corporate-ca.crt
# or
export ACP_VERIFY_SSL=false   # testing only
```

---

## General health check

When in doubt, always run:
```bash
curl https://dashboard.yourcompany.com/health/detailed | jq
```

This endpoint shows:
- PostgreSQL connectivity + latency
- Redis connectivity + memory usage + heartbeat buffer size
- License validity + tier
- Background threads active/dead
- Agent count

If any check is `down` or `degraded`, that's your starting point.

---

## Getting help

1. Check the specific cloud guide ([aws.md](aws.md) / [azure.md](azure.md) / [gcp.md](gcp.md) / [on-prem.md](on-prem.md))
2. Check [env-vars.md](env-vars.md) for variable documentation
3. Check `docs/enterprise-deployment/` for deeper dives
4. Email `kmsb80@gmail.com` with:
   - Your cloud (AWS/Azure/GCP/on-prem)
   - Error from `/health/detailed`
   - Container logs (`docker logs acp-dashboard --tail 100`)
   - What step of the install guide you're on
