# ACP Disaster Recovery — Cold DR in Azure West India

**Created**: 2026-04-24 (post-v49 demo prep)
**Posture**: Cold DR (idle ~$11/mo; ~30 min to active on activation)

---

## Required terraform inputs (no defaults — must be supplied)

After the v58.4 security sweep, the personal-account Azure subscription
and tenant are no longer hardcoded in `variables.tf`. Supply them via
either env vars or a `-var-file`:

```bash
# Option A — env (one-shot)
export TF_VAR_subscription_id="<your-azure-sub-uuid>"
export TF_VAR_tenant_id="<your-azure-tenant-uuid-or-domain>"
terraform plan -chdir=deploy/dr

# Option B — terraform.tfvars (gitignored)
cat > deploy/dr/terraform.tfvars <<EOF
subscription_id = "<your-azure-sub-uuid>"
tenant_id       = "<your-azure-tenant-uuid-or-domain>"
EOF
terraform plan -chdir=deploy/dr
```

`terraform.tfvars` is in `.gitignore` so secrets stay local. Don't
commit it.

---

## ⚠️ Outstanding one-time TODOs

These don't block anything — primary is fully operational — but each
one you tick closes a gap in the DR story.

### 1. Wire `DR_STORAGE` so every prod swap auto-syncs its image to DR Blob

**Status**: deferred (placeholder on vm-mirofish).

`v52.23` introduced `scripts/dr-sync-image.sh` and v53 wired it into a
`/usr/local/bin/acp-deploy.sh` wrapper. The wrapper already runs after
every prod swap; the sync step is gated on the `DR_STORAGE` env var,
which is currently **empty** in `/etc/acp-dr-sync.env`. Until it's set,
DR stays on whatever image last made it to Blob (could be stale).

To turn it on (~60 seconds):

```bash
# 1. From Cloud Shell in the AEGIS portal tab (DR tenant), get the name:
az storage account list -g AEGIS --query "[0].name" -o tsv
# → copy the output, e.g. acpdrbackups7x2k9q

# 2. On vm-mirofish (primary), as root:
sudo sed -i 's|^DR_STORAGE=.*|DR_STORAGE=acpdrbackups7x2k9q|' /etc/acp-dr-sync.env

# 3. Run the initial sync to seed DR Blob with the current prod image:
sudo /usr/local/bin/dr-sync-image.sh
# Uploads acp-monolith-prod-stable.tar.gz + versioned tarball. ~90 sec.
```

From that point on, `sudo /usr/local/bin/acp-deploy.sh <tag>` does
`git pull + docker build + swap + dr-sync` in one command, keeping DR
at parity with main automatically.

### 2. Run `terraform apply` in AEGIS RG (if not already done)

**Status**: unknown — depends on whether Cloud Shell has ever been used
to apply `deploy/dr/azure-dr.tf`.

Required before the DR VM, Key Vault, and Blob Storage exist at all.
The `DR_STORAGE` step above depends on this. See the
"DR bring-up: from code-ready to fully operational (~45 min)" section
further down for the full first-run sequence.

### 3. Seed Key Vault + nightly PG dump cron

**Status**: deferred.

Once `terraform apply` has run and you have the Key Vault + Storage
names from its output:

```bash
# On vm-mirofish:
sudo ./scripts/dr-seed.sh --dr-sub 4fe20df0-cc99-44c1-83a8-ad9c1afc2eba \
  --dr-kv <keyvault-name> --dr-storage <storage-name>
sudo DR_STORAGE=<storage-name> ./scripts/dr-backup.sh --install
```

### 4. Cloudflare LB pools (pool-dashboard + pool-license)

**Status**: deferred. Prerequisite: DR VM public IP from terraform output.

See `cloudflare-lb.md` — two pools, two API snippets, ~10 min in the
Cloudflare dashboard.

### 5. Practice drill once before relying on it in anger

**Status**: deferred (nothing to test until 1-4 are done).

Stop primary briefly, run `dr-activate.sh` on DR VM, flip Cloudflare,
verify both domains respond through DR, flip back, deallocate DR VM.
~25 min end-to-end per `runbook.md`.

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
- `dr-backup.sh` — nightly pg-dump cron on primary vm-mirofish
- `dr-sync-image.sh` — post-swap image mirror to Blob (v52.23+)
- `dr-activate.sh` — one-command DR activation

## DR bring-up: from code-ready to fully operational (~45 min)

The repo ships DR **code** (Terraform, activation script, image-sync,
nightly backup) but each customer install needs to wire the DR tenant
+ primary together once. Run this sequence from a shell that can log
into the DR tenant (`msb80live.onmicrosoft.com` for the acpgovernance
reference install):

```bash
# ── 1. Log into DR tenant + provision infra if missing ────────────
az login --tenant msb80live.onmicrosoft.com
az account set --subscription 4fe20df0-cc99-44c1-83a8-ad9c1afc2eba

# If AEGIS RG doesn't exist yet, apply Terraform:
az group show -n AEGIS || (
  cd deploy/dr
  terraform init
  terraform apply -auto-approve
)

# Capture the names the primary will need to reach:
DR_STORAGE=$(az storage account list -g AEGIS --query "[0].name" -o tsv)
DR_KV=$(az keyvault list -g AEGIS --query "[0].name" -o tsv)
DR_PG=$(az postgres flexible-server list -g AEGIS --query "[0].name" -o tsv)
echo "DR_STORAGE=$DR_STORAGE  DR_KV=$DR_KV  DR_PG=$DR_PG"

# ── 2. Set the mascot secrets (one-time) ──────────────────────────
# Groq API key enables /ai/monitor SLM alerts + /ai/ask chat. Without
# these, mascot degrades to rule-based. Safe either way.
az keyvault secret set --vault-name "$DR_KV" \
  --name env-groq-api-key --value 'gsk_your_current_groq_key'
az keyvault secret set --vault-name "$DR_KV" \
  --name env-ai-assistant-enabled --value true

# ── 3. Mint a SAS token the primary can use to read+write Blob ────
# Scope: storage account, containers prod-images + pg-dumps, 2 years,
# read+write+list permissions. Rotate before expiry.
EXPIRY=$(date -u -d "+2 years" +%Y-%m-%dT%H:%MZ)
SAS=$(az storage account generate-sas --permissions rwlc \
  --account-name "$DR_STORAGE" \
  --services b --resource-types sco \
  --expiry "$EXPIRY" --https-only \
  --output tsv)
CONN_STR="BlobEndpoint=https://${DR_STORAGE}.blob.core.windows.net/;SharedAccessSignature=${SAS}"
echo "$CONN_STR"
# Copy $CONN_STR — you'll paste it on primary in step 4.

# ── 4. Wire primary (vm-mirofish) ─────────────────────────────────
ssh azureuser@20.219.134.205 "
  # Install az CLI (needed by dr-sync-image.sh + dr-backup.sh)
  sudo apt-get update && sudo apt-get install -y azure-cli

  # Persist DR connection info. Edit /etc/environment so cron inherits it.
  sudo tee -a /etc/environment >/dev/null <<EOF
DR_STORAGE=$DR_STORAGE
DR_STORAGE_CONNECTION='$CONN_STR'
EOF

  # Pull latest main + install the backup cron + sync current image once
  cd ~/rbi-git && git fetch && git reset --hard origin/main
  sudo cp scripts/dr-backup.sh scripts/dr-sync-image.sh /usr/local/bin/
  sudo chmod +x /usr/local/bin/dr-backup.sh /usr/local/bin/dr-sync-image.sh

  # Install nightly pg-dump at 20:00 UTC (01:30 IST)
  sudo env DR_STORAGE=$DR_STORAGE DR_STORAGE_CONNECTION='$CONN_STR' \
       /usr/local/bin/dr-backup.sh --install

  # Push the current prod image to Blob so DR activation can load it
  sudo env DR_STORAGE=$DR_STORAGE DR_STORAGE_CONNECTION='$CONN_STR' \
       /usr/local/bin/dr-sync-image.sh
"

# ── 5. Smoke-test a full DR cutover (optional but recommended) ────
# This spins DR up for ~15 min, verifies dashboard, then back down.
az vm start -g AEGIS -n vm-dr-mirofish
PUB_IP=$(az vm show -g AEGIS -n vm-dr-mirofish -d --query publicIps -o tsv)
ssh "azureuser@$PUB_IP" "bash ~/rbi-git/scripts/dr-activate.sh"
curl -sf "https://$PUB_IP/health" && echo "DR dashboard responds"
az vm deallocate -g AEGIS -n vm-dr-mirofish
```

After step 4, every time you **swap prod** to a new monolith image,
run `sudo /usr/local/bin/dr-sync-image.sh` on vm-mirofish (or add it
as a post-swap hook in your deploy playbook). That keeps DR image
parity current without any registry.

### SAS token rotation

The SAS minted in step 3 expires in 2 years. Set a calendar reminder
to regenerate + update `/etc/environment` on vm-mirofish before then;
otherwise nightly pg-dump + image sync silently fail after expiry.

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
