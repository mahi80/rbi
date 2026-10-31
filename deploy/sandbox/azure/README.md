# AEGIS sandbox on Azure

A self-contained twin of "one slice of a bank's stack" so every claim in the CISO
assessment can be shown without a bank. Proof plan (scenario ↔ claim):
the AEGIS sandbox proof plan in [`mahi80/BlueDefence`](https://github.com/mahi80/BlueDefence) (`docs/plans/aegis-sandbox-proof-plan.md`).

**What it builds:** a dedicated resource group (`rg-aegis-sandbox`) with a VNet; Log Analytics
+ **Microsoft Sentinel** (the alert hub); **Front Door Standard + WAF** in front of an OWASP
Juice Shop target; a **SOC VM** running the ACP dashboard (built from this repo) + the AEGIS
SOC service; an **attack-runner VM** (nuclei/ZAP); Sentinel analytics rules that turn WAF, CEF
(Zscaler/CrowdStrike/Imperva/F5) and Sophos events into `SecurityAlert` rows; **Logic App
playbooks** as the enforcement "hands" (shadow); a storage account as the bank-side bucket for
dataset exports + receipts; and optionally a **Defender for Servers** plan and an **F5 BIG-IP VE**.

Everything is outbound-only (no inbound except SSH + the dashboard port, locked to your IP),
evening auto-shutdown on every VM, and `terraform destroy` takes it all with it.

## 0. Prerequisites

- Terraform ≥ 1.5, Azure CLI, `az login` on the sandbox subscription (ideally a separate one —
  Defender for Servers, if you enable it, bills subscription-wide).
- An SSH keypair and your current public IP (`curl -s https://ifconfig.me`).
- A **read-only** GitHub PAT for `mahi80/rbi` (the SOC VM clones + builds the dashboard image).
- An Anthropic API key (or a GPU VM for the self-hosted Gemma backend — not covered here).

## 1. Provision

```bash
cd deploy/sandbox/azure
cat > sandbox.auto.tfvars <<EOF
subscription_id = "<sub>"
tenant_id       = "<tenant>"
admin_cidr      = "<your.ip>/32"
ssh_public_key  = "ssh-ed25519 AAAA... you@host"
# enable_f5                     = true   # +F5 BIG-IP VE (BYOL trial key), live WAF block
# enable_defender_for_servers   = true   # +EDR alerts (subscription-wide billing)
# teams_webhook_url             = "https://outlook.office.com/webhook/..."  # see the hands fire
EOF

terraform init
terraform apply
```

`terraform validate` must run here (the registry is unreachable from the build container).
Outputs: the three VM IPs, the **Front Door hostname** (attack this, never the target IP),
the workspace id, the Sentinel-reader credentials, the playbook URLs, and `aegis_env` — the
ready-to-paste SOC env file.

## 2. Stand up the SOC VM

```bash
SOC=$(terraform output -raw soc_vm_public_ip)
scp scripts/bootstrap-soc.sh azureuser@$SOC:/tmp/
ssh azureuser@$SOC 'sudo GH_TOKEN=<read-only PAT> bash /tmp/bootstrap-soc.sh'   # clone→build→dashboard→venv
terraform output -raw aegis_env | ssh azureuser@$SOC 'sudo tee /etc/aegis/aegis.env >/dev/null'
ssh azureuser@$SOC 'sudo nano /etc/aegis/aegis.env'   # fill ANTHROPIC_API_KEY, ACP_API_KEY (printed by bootstrap), AEGIS_DATASET_SALT
ssh azureuser@$SOC 'sudo systemctl enable --now aegis && journalctl -u aegis -f'
```

The dashboard is at `http://<SOC>:3000` (your IP only). The SOC service polls Sentinel every
`AEGIS_POLL_SECONDS`, runs each alert through the governed swarm, and files HITL cards as
dashboard approvals. Smoke test without systemd: `… python -m aegis.service --once`.

## 3. Vendor feeds (wire as each trial lands — all optional, all additive)

| Vendor | How it reaches AEGIS | What to do |
|---|---|---|
| **Front Door WAF** | native → AzureDiagnostics → `${prefix}-waf` rule | nothing — on from `apply` |
| **Defender for Servers** | native → `SecurityAlert` | `enable_defender_for_servers=true` |
| **Sophos Central** | content-hub connector → custom table → `${prefix}-sophos` rule | `scripts/content-hub.sh … install`, wire the Sophos API connector in the portal, confirm the table name, enable the rule |
| **Zscaler / CrowdStrike / Imperva / F5** | appliance sends CEF to the SOC VM `:514` → AMA → `CommonSecurityLog` → `${prefix}-cef` rule | point the vendor's syslog/NSS/SIEM-connector at the SOC VM private IP, facility `local4` |

`scripts/content-hub.sh <sub> <rg> <workspace> list` shows what the catalogue offers for each
of the six before you install.

## 4. Run the scenarios

```bash
RUN=$(terraform output -raw runner_vm_public_ip); FD=$(terraform output -raw frontdoor_hostname)
scp scripts/scenario.sh azureuser@$RUN:/opt/aegis/
ssh azureuser@$RUN "/opt/aegis/scenario.sh $FD all"     # nuclei + ZAP + a rate burst, at the Front Door
```

`scenario.sh` only drives the two off-the-shelf scanners already on the runner and a plain
rate test — it authors no payloads. Then watch alerts land (`SecurityAlert | where TimeGenerated
> ago(15m)` in Sentinel Logs) and the service pick them up (`journalctl -u aegis -f`). Walk the
rest of the claims with the proof plan (S3–S10): Atomic Red Team for the EDR alert, the eval
fixtures for fraud/injection, an `isolate` recommendation for the HITL + two-person demo.

## 5. Shadow window + dataset

- Enforcement starts in shadow (`AEGIS_ENFORCEMENT_MODE=shadow`): every would-be action is a
  receipt. Compare against analyst decisions: `python -m aegis.shadow report --dashboard`.
- Flip `throttle`/`challenge` live first once the 1.5 thresholds are met (n≥20, reviewed≥10,
  14 days, 95% agreement, 0 failures). `block`/`isolate` stay HITL.
- Dataset: `python -m aegis.dataset export --dashboard --out <dir>` → the storage account (the
  SOC VM's managed identity is a Blob Data Contributor). This is the 3.3 data path, on a twin.

## 6. Cost & teardown

~USD 300–500/month with evening shutdown; `terraform destroy` removes everything. Keep
Defender for Servers off unless you're on a throwaway subscription. The Sentinel-reader SP
secret expires in 90 days (the sandbox is a 6-week exercise).

## Files

| File | What |
|---|---|
| `main.tf` | RG, VNet/subnets/NSGs, Log Analytics + Sentinel, Defender connector, Sentinel-reader SP, CEF DCR, storage |
| `waf.tf` | Front Door + WAF policy (rate-limit, SQLi/XSS/traversal rules, the AEGIS blocklist rule) + diagnostics |
| `sentinel.tf` + `kql/` | analytics rules that turn WAF / CEF / Sophos events into `SecurityAlert` with entities |
| `playbooks.tf` | one Logic App HTTP-trigger playbook per AEGIS action type (+ `.undo`), optional Teams post |
| `vms.tf` | SOC / target / runner VMs, AMA + CEF DCR association, auto-shutdown, optional F5 BIG-IP VE |
| `outputs.tf` | IPs, Front Door hostname, Sentinel creds, playbook URLs, the paste-ready `aegis_env` |
| `cloud-init/` | first-boot config for each VM (rsyslog CEF landing zone, Juice Shop, scanners) |
| `scripts/` | `bootstrap-soc.sh` (clone→build→dashboard→venv), `content-hub.sh`, `scenario.sh` |
