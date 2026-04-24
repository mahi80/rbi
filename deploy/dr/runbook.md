# DR Activation Runbook

**When to open this document**: primary platform is down (`dashboard.acpgovernance.com`
not responding after `az vm start`), OR you want to do a planned failover
to test DR readiness.

**Estimated time to working DR**: 25-30 minutes end-to-end.

---

## Preconditions (verify before activating)

- [ ] Terraform provisioned `deploy/dr/` infra in the AEGIS RG (one-time)
- [ ] `scripts/dr-seed.sh` was run at least once to populate Key Vault + Blob
- [ ] `scripts/dr-backup.sh --install` is running nightly on primary
- [ ] AWS license DR EC2 in us-west-2 is up (from `aws-license-dr.md`)
- [ ] Cloudflare LB pools + monitors are created (from `cloudflare-lb.md`)
- [ ] You have `CF_TOKEN` and `CF_ACCOUNT` for Cloudflare API
- [ ] You have SSH key for DR VM + DR EC2
- [ ] **v52 mascot secrets** in Key Vault (optional — see note below):
      - `env-groq-api-key` — enables SLM-generated alerts + chat answers
      - `env-ai-assistant-enabled` = `true`
      If either is missing the dashboard still starts; `/ai/*` endpoints
      fall back to rule-based responses (no crash, reduced UX).

Time to check all of this before an incident — not during one.

### Note on v52 mascot (AEGIS conversational assistant)

The mascot's push-alerts + conversational chat are **enabled automatically**
on DR when `env-groq-api-key` and `env-ai-assistant-enabled=true` are in the
same Key Vault as the other `env-*` secrets — `dr-activate.sh` pulls any key
prefixed `env-` into the container env-file.

If the Groq key is not present, `/ai/monitor` returns rule-based alerts and
`/ai/ask` returns heuristic / canned responses — the dashboard itself is
unaffected. To add them one-time:

```bash
az keyvault secret set --vault-name $DR_KV --name env-groq-api-key     --value gsk_xxx
az keyvault secret set --vault-name $DR_KV --name env-ai-assistant-enabled --value true
```

---

## Phase 1 — Start DR Azure VM (~3 min)

From your laptop, authenticated to the DR tenant:

```bash
az account set --subscription 4fe20df0-cc99-44c1-83a8-ad9c1afc2eba
az vm start -g AEGIS -n vm-dr-mirofish
# Wait ~90s for SSH to become reachable
```

Verify:

```bash
PUBLIC_IP=$(az vm show -g AEGIS -n vm-dr-mirofish -d --query publicIps -o tsv)
echo "DR VM at $PUBLIC_IP"
ssh -o StrictHostKeyChecking=no azureuser@$PUBLIC_IP "cat ~/.dr-bootstrap-complete && echo READY"
# Expect: READY
```

## Phase 2 — Run the activation script on DR VM (~15 min)

SSH into the DR VM and run:

```bash
ssh azureuser@$PUBLIC_IP
cd ~/rbi-git/scripts
sudo DR_KV=acp-dr-kv-XXXXXX DR_STORAGE=acpdrbackupsXXXXXX ./dr-activate.sh
```

(Replace `XXXXXX` with the actual names from `terraform output`.)

What it does:
1. Pulls env secrets from Key Vault → writes `/root/acp-dr.env`
2. Pulls license private key from Key Vault → new docker volume
3. Downloads latest pg_dump from Blob Storage
4. Starts the managed PG Flexible Server via `az postgres flexible-server start`
5. Restores the latest pg_dump from Blob Storage into the managed DR Postgres
6. Starts Redis container (stateless cache) + `acp-google` container (monolithic dashboard + license server)
7. Optionally starts loan-app compose stack (only if demo coverage is desired)
8. Prints the public IP and waits for health checks to pass

Watch for the `=== DR ACTIVE ===` line at the end.

## Phase 3 — Flip Cloudflare LB to DR origins (~1 min)

Two pools flip: `pool-dashboard` + `pool-license`. Loan app is not in
a Cloudflare LB pool.

From your laptop:

```bash
export CF_TOKEN="<your-token>"
export CF_ACCOUNT="<your-account-id>"
export CF_POOL_DASHBOARD="<from-cloudflare-lb.md-output>"
export CF_POOL_LICENSE="<from-cloudflare-lb.md-output>"
./scripts/cloudflare-flip.sh to-dr
```

Cloudflare's health-check interval is 60 seconds; within ~2 minutes,
both domains should route to DR origins.

Verify externally:

```bash
curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w "dashboard=%{http_code}\n"
curl -sk https://license.acpgovernance.com/api/v1/public-key -o /dev/null -w "license=%{http_code}\n"
# Both should return 200
```

## Phase 4 — Verify business-critical flows (~5 min)

Quick smoke tests:

- [ ] `https://dashboard.acpgovernance.com` loads; agent list shows at least one agent
- [ ] `/ai-policy` shows the seeded policy
- [ ] `/mcp-trust` responds
- [ ] Heartbeats from existing agents still authenticating (check `/api/agents`
  — `last_heartbeat` should advance within 30 seconds)
- [ ] License validation still works: `curl https://license.acpgovernance.com/api/v1/public-key`
  returns a PEM-format public key

If any of these fail, inspect:

```bash
ssh azureuser@$PUBLIC_IP "sudo docker logs acp-google --tail 100"
```

## Phase 5 — Communicate (~5 min)

- Post to Slack / ops channel: "ACP DR active — dashboard at DR VM (West India)"
- Update status page if you have one
- Email affected customers if this is a long outage

---

## Rollback when primary is recovered

1. Bring primary back up: `az vm start -g RG-ACP-DASHBOARD -n vm-mirofish`
2. Make sure primary has the LATEST pg_dump from DR — take one from DR and
   restore to primary's DB (reverse direction of the normal backup):

   ```bash
   # On DR VM:
   docker exec acp-postgres pg_dump -U acpadmin acp | gzip > /tmp/dr-final.sql.gz
   scp /tmp/dr-final.sql.gz azureuser@<primary-vm>:/tmp/

   # On primary VM:
   gunzip -c /tmp/dr-final.sql.gz | docker exec -i acp-postgres psql -U acpadmin acp
   ```

3. Flip Cloudflare LB back:

   ```bash
   ./scripts/cloudflare-flip.sh to-primary
   ```

4. Verify primary is serving all three domains.
5. Stop the DR VM:

   ```bash
   az vm deallocate -g AEGIS -n vm-dr-mirofish
   ```

---

## Failure-mode contingency

| Failure | Recovery |
|---|---|
| Key Vault access denied | VM managed identity policy dropped — re-apply via `terraform apply` |
| Blob pg_dump is corrupt | Roll back to previous day's dump: `az storage blob list --container pg-dumps --account-name $DR_STORAGE` |
| Docker image not pre-pulled (cloud-init failed) | `docker pull acpgovernance/acp:scope-d-v49` manually before re-running activate |
| Cloudflare API rejects flip | Use Cloudflare dashboard UI directly — edit the pool origin, enable DR |
| AWS license DR also down | Agents will retry validation; extended outage requires rebuilding from primary backup |
| DR VM OOM (B2s too small during active DR) | `az vm resize -g AEGIS -n vm-dr-mirofish --size Standard_B4ms` (needs VM stop/start) |

Keep this runbook on your phone, not just on the primary server that may be down.
