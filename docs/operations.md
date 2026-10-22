# Operating the live ACP system

Runbook for the hosted deployment. Moved out of the root README so the README can describe the
product; the session handoff with the current deploy state is `NEXT_SESSION.md`.

## What runs where

| Component | Where | Notes |
|---|---|---|
| Dashboard (FastAPI + React, monolith image `acpgovernance/acp:<tag>-monolith`) | `vm-mirofish` — Azure `RG-ACP-DASHBOARD`, Standard_B4ms, `20.219.134.205` | https://dashboard.acpgovernance.com |
| PostgreSQL 16 | `acp-postgres` container on `vm-mirofish` | the only source of truth since the 2026-04-26 cutover; the Azure Flexible Server was deleted 2026-04-29 |
| Redis | Azure Cache for Redis (`acp-redis-cache`) | ephemeral: heartbeat buffer, sessions, rate-limit counters |
| License server | AWS EC2 `34.233.166.175` | https://license.acpgovernance.com |
| Loan agent (LEN-LOA-01) | its own VM | https://loan.acpgovernance.com |
| Demo | Azure `vm-acp-demo` (`20.219.132.132`, RG `AEGIS`, auto-shutdown 20:00 IST) | https://vajra.ink |

The standalone monitoring VM and the DR Container Apps stack were torn down in April 2026; the DR
code stays in `deploy/dr/azure-dr.tf` (`terraform apply` + push the image to a fresh ACR to bring it back).

## Wake and check

```bash
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish
az vm show -g RG-ACP-DASHBOARD -n vm-mirofish -d --query "{size:hardwareProfile.vmSize, power:powerState}" -o table
curl -sk https://dashboard.acpgovernance.com/health -o /dev/null -w "health=%{http_code}\n"     # expect 200 within ~90 s
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts 'docker ps --format "{{.Names}} | {{.Image}} | {{.Status}}"' --query "value[0].message" -o tsv
```

## Deploy a new tag

```bash
ssh azureuser@20.219.134.205 "sudo /usr/local/bin/acp-deploy.sh <tag>-monolith"
```

The script pulls, builds, swaps the container, runs `alembic upgrade head`, and health-checks.
Environment lives in `/root/acp-google.env`; **`docker restart` does not reload it — redeploy** after
changing a flag. Before a first deploy into a new environment run `python scripts/deploy_check.py`
(Python version, packages, alembic chain, Postgres / Redis / Docker reachability; `--strict`,
`--json`, `--no-db`).

## Roll back

The previous image stays cached on the VM after every deploy:

```bash
ssh azureuser@20.219.134.205 "sudo /usr/local/bin/acp-deploy.sh <previous-tag>-monolith"
```

## Flags worth knowing

| Flag (in `/root/acp-google.env`) | Default | Effect |
|---|---|---|
| `ACP_THREAT_AUTO_PAUSE` | off | pause an agent when the threat-impact scan matches an advisory to it |
| `ACP_ROGUE_AUTO_PAUSE` | off | pause on CRITICAL rogue verdicts |
| `ACP_ROGUE_AUTO_PAUSE_INFRA` | on | pause on a Q37 `infra_attack` |
| `ACP_THREAT_INTEL_FETCH` | off | daily public advisory fetch |
| `{FRAMEWORK}_CANARY_TARGET_URL` | unset | turns on live canary runs for that framework once a customer agent exists |

Agents on SDK ≥ 0.7.2 stop on the heartbeat 423 that a pause produces; older SDKs only log it.

## Bookmarks

`/` overview · `/agents` · `/approvals` · `/audit` · `/ai-policy` (RBI Rec 14) · `/grievances` (Rec 18) ·
`/bcp-drills` (Rec 21) · `/mcp-trust` (Q36) · `/vulnops` · `/guide.html`
