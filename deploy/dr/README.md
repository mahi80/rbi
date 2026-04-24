# ACP Disaster Recovery — Cold DR in Azure West India

**Created**: 2026-04-24 (post-v49 demo prep)
**Posture**: Cold DR (idle ~$14/mo; ~30 min to active on activation)

---

## Topology

```
                   Cloudflare Load Balancer  (health-checked, 30s failover)
                  ╱                          ╲
        ┌────────┴───────┐            ┌──────┴──────────────┐
        │ PRIMARY        │            │ DR (cold)            │
        │ Azure Central  │            │ Azure West India     │
        │ India          │            │ sub: 4fe20df0…       │
        │ RG-ACP-DASHBOARD            │ RG: AEGIS            │
        │ vm-mirofish    │            │ vm-dr-mirofish       │
        │ B2s, running   │            │ B2s, stopped until   │
        │                │            │   DR activation      │
        └────────────────┘            └──────────────────────┘
                  ╲                          ╱
                   ╲                        ╱
              ┌─────┴────────────────────────┴────┐
              │ AWS License Server — active/active │
              │  us-east-1 (primary) 34.233.166.175│
              │  us-west-2 (DR replica)            │
              │  Route 53 health-check failover    │
              └────────────────────────────────────┘
```

## What lives where on primary (source of truth for DR)

| Asset | Location | Backup target |
|---|---|---|
| Platform code | `github.com/mahi80/rbi:main` | Public git — no backup needed |
| Docker images | `acpgovernance/acp:scope-d-v49` on Docker Hub | Public registry — no backup needed |
| PG data | Azure Flexible Server `acp-postgres-db` (Central India) | **Nightly `pg_dump` → DR Blob Storage** |
| License RSA-4096 private key | Docker volume `bd58588...` on vm-mirofish + AWS EC2 us-east-1 | **One-time copy → DR Key Vault + us-west-2 EC2** |
| Env file | `/root/acp-google.env` on vm-mirofish | **One-time + on change → DR Key Vault** |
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
| Azure Blob Storage (PG dumps + license keys) | ~$1 | ~$1 |
| Azure Key Vault (env + secrets) | ~$0 (free tier) | ~$0 |
| Azure VM (stopped/deallocated) | ~$1 (disk only) | ~$15 (B2s running) |
| AWS us-west-2 t3.micro (warm replica) | ~$7 | ~$7 |
| Cloudflare Load Balancer | ~$5 | ~$5 |
| **Total** | **~$14** | **~$28** |
