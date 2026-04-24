# ACP Disaster Recovery — Cold DR in Azure West India

**Created**: 2026-04-24 (post-v49 demo prep)
**Posture**: Cold DR (idle ~$11/mo; ~30 min to active on activation)

---

## Topology

```
            Cloudflare Load Balancer (health-checked, 30s failover)
                  ↓                                   ↓
     ┌────────────┴──────────┐          ┌─────────────┴─────────────┐
     │ PRIMARY                │          │ DR (cold)                  │
     │ Azure Central India    │          │ Azure West India           │
     │ RG-ACP-DASHBOARD       │          │ RG AEGIS (sub 4fe20df0…)   │
     │ vm-mirofish (B2s, on)  │          │ vm-dr-mirofish (B2s, off)  │
     │  └─ acp-google         │          │  └─ acp-google             │
     │     :3000 dashboard    │          │     :3000 dashboard        │
     │     :4000 license      │          │     :4000 license          │
     │     (monolithic)       │          │     (monolithic)           │
     │                        │          │                             │
     │ Azure PG Flexible      │          │ Azure PG Flexible          │
     │  acp-postgres-db       │          │  acp-dr-pg-<suffix>        │
     │  (Central India, on)   │          │  (West India, stopped)     │
     └────────────────────────┘          └────────────────────────────┘
```

Licensing is monolithic with the dashboard — `license.acpgovernance.com`
routes through the same nginx on each VM, but proxies to port 4000
instead of 8080. No separate AWS license-server DR; the AWS EC2 at
`34.233.166.175` is legacy (see `aws-license-dr.md` for reference).

Loan app is optional demo infrastructure — cloud-init clones the
loan-origination-agents repo on both primary and DR with `|| true`,
but `loan.acpgovernance.com` is NOT wired to a Cloudflare LB pool.
Customers bring their own agents.

## What lives where on primary (source of truth for DR)

| Asset | Location | Backup target |
|---|---|---|
| Platform code | `github.com/mahi80/rbi:main` | Public git — no backup needed |
| Docker images | `acpgovernance/acp:scope-d-v49` on Docker Hub | Public registry — no backup needed |
| PG data | Azure Flexible Server `acp-postgres-db` (Central India) | **Nightly `pg_dump` → DR Blob Storage** |
| License RSA-4096 private key | Docker volume `bd58588...` on vm-mirofish (inside acp-google container at `/app/acp-license-server/keys/private.pem`) | **One-time copy → DR Key Vault secret `license-private-key`** |
| Env file | `/root/acp-google.env` on vm-mirofish | **One-time + on change → DR Key Vault (env-* secrets)** |
| Vuln DB | Auto-rebuilt by scheduler | Rebuild on activation (12h cycle) |

## Files in this directory

- `azure-dr.tf` — main Terraform for AEGIS RG (VM, Blob Storage, Key Vault)
- `variables.tf` / `outputs.tf` / `providers.tf` — Terraform plumbing
- `cloud-init.yaml` — DR VM bootstrap (installs Docker, git clone, docker run)
- `aws-license-dr.md` — playbook for replicating AWS license server to us-west-2
- `cloudflare-lb.md` — Cloudflare LB setup + API-based DNS flip script
- `runbook.md` — **START HERE on DR activation day**

## Supporting scripts (in `../scripts/`)

- `dr-seed.sh` — one-time seed of Key Vault + Blob with primary state
- `dr-backup.sh` — nightly cron on primary vm-mirofish
- `dr-activate.sh` — one-command DR activation

## One-time: add AEGIS mascot secrets to DR Key Vault

The v52 mascot's SLM features (push alerts + `/ai/ask` chat + NLP-to-SQL
summaries) are enabled by two env vars. `dr-activate.sh` already pulls
every `env-*` secret from Key Vault into the container's env-file, so
adding them here is all it takes.

If these secrets are absent, the dashboard still starts — `/ai/*` just
falls back to deterministic / rule-based responses. Not a failure mode,
just a reduced UX.

```bash
# The DR sub is a separate tenant (msb80live) from prod. Log into it:
az login --tenant msb80live.onmicrosoft.com
az account set --subscription 4fe20df0-cc99-44c1-83a8-ad9c1afc2eba

# Resolve the KV name (one KV per DR stack, in RG AEGIS).
DR_KV=$(az keyvault list -g AEGIS --query "[0].name" -o tsv)
echo "DR KV: $DR_KV"

# Set the two secrets (swap in your current Groq key).
az keyvault secret set --vault-name "$DR_KV" \
  --name env-groq-api-key --value 'gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'
az keyvault secret set --vault-name "$DR_KV" \
  --name env-ai-assistant-enabled --value true

# Verify both are visible to dr-activate.sh.
az keyvault secret list --vault-name "$DR_KV" \
  --query "[?starts_with(name, 'env-')].name" -o tsv
```

### Rotating the Groq key

Rotate quarterly or any time the key has been exposed. The mascot runs
on **prod** and **DR** — both need the new key or the `/ai/*` path will
drop back to rule-based silently.

```bash
# 1. Generate a new key in the Groq console, copy it to $NEW.
NEW='gsk_newkey_paste_here'

# 2. Update DR Key Vault (assumes you're logged into the DR tenant).
az keyvault secret set --vault-name "$DR_KV" --name env-groq-api-key --value "$NEW"

# 3. Update prod container on vm-mirofish.
#    Requires stop + rm + run because env is fixed at container create time.
ssh azureuser@20.219.134.205 "
  sudo docker inspect acp-google --format '{{range .Config.Env}}{{println .}}{{end}}' \
    | grep -v '^GROQ_API_KEY=' > /tmp/acp-google-env.txt
  echo 'GROQ_API_KEY=$NEW' >> /tmp/acp-google-env.txt
  sudo docker stop acp-google && sudo docker rm acp-google
  sudo docker run -d --name acp-google --restart unless-stopped \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -v \$(sudo docker volume inspect bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234 --format '{{.Mountpoint}}'):/app/acp-license-server/keys \
    --env-file /tmp/acp-google-env.txt \
    --health-cmd='curl -sf http://localhost:3000/health || exit 1' \
    --health-interval=30s --health-timeout=5s --health-retries=3 --health-start-period=20s \
    acpgovernance/acp:v52.7-monolith \
    sh -c 'alembic upgrade head && uvicorn app:app --host 0.0.0.0 --port 3000 --workers 2'
"

# 4. Smoke test.
curl -sX POST https://dashboard.acpgovernance.com/ai/ask \
  -H 'Content-Type: application/json' -d '{"text":"say hi"}' | head -c 200

# 5. Revoke the old key in the Groq console.
```

## Quick orientation

**To provision DR infra (first time)**:
1. `cd deploy/dr/`
2. Open Azure portal Cloud Shell in the AEGIS tab
3. `terraform init && terraform apply` (reads inputs from `variables.tf`)
4. Run `scripts/dr-seed.sh` to copy current primary state into DR Key Vault + Blob
5. Install nightly cron on primary: `scripts/dr-backup.sh` via crontab

**To activate DR (on failure)**:
1. Read `runbook.md`
2. `scripts/dr-activate.sh` — restores PG, starts DR VM, flips Cloudflare DNS
3. Verify `dashboard.acpgovernance.com` and `loan.acpgovernance.com` respond

**To de-activate (primary recovered)**:
1. Flip Cloudflare DNS back to primary
2. Stop DR VM (`az vm deallocate -g AEGIS -n vm-dr-mirofish`)
3. Capture any delta writes from DR window, replay to primary

## Cost breakdown

| Item | Monthly cost (idle) | Monthly cost (during DR) |
|---|---|---|
| Azure Blob Storage (PG dumps + env snapshots) | ~$1 | ~$1 |
| Azure Key Vault (env + license + pg creds) | ~$0 (free tier) | ~$0 |
| Azure VM (stopped/deallocated) | ~$1 (disk only) | ~$15 (B2s running) |
| Azure PG Flexible Server B1ms (stopped, 32GB) | ~$4 (storage only) | ~$15 (running) |
| Cloudflare Load Balancer | ~$5 | ~$5 |
| **Total** | **~$11** | **~$36** |

Licensing continuity: the license server is bundled inside
`acp-google`, so DR of the dashboard IS DR of the license server. No
separate AWS replica needed.
