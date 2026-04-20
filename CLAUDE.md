# ACP Governance Platform — Session Context

## Primary Repository
- **Repo**: `mahi80/rbi` (private) — the **only** repo for all ACP work
- **Branch**: `main` — 187 pytest, 8 frameworks verified, Scope D complete
- **Public repo `mahi80/AgentControl`**: being deleted, will rebuild after credit card agent is done

## Architecture
- `acp-sdk/` — 32 active governance controls (Q1-Q35 with 5 reserved slots: Q6, Q20, Q25, Q26, Q27), 9 protocol adapters (LangGraph, CrewAI, MCP, A2A, Azure, Bedrock, Databricks, Copilot, OpenAI), Terraform scanner
- `acp-dashboard/` — FastAPI backend + React 19 frontend (32 pages, 0 TS errors)
- `acp-license-server/` — License generation (RSA-4096), NOT shared with clients
- `acp-evolve/` — Genetic algorithm evolution (on feat/evolution-ui branch, not merged)
- `scripts/verify_acp_integration.py` — Scope D verifier (8 frameworks end-to-end)
- `.github/workflows/acp-verifier.yml` — CI gate (pytest + 8-framework matrix)

## Live Deployments (current as of April 16, 2026)
- **ACP Dashboard**: `https://dashboard.acpgovernance.com` (vm-mirofish, 20.219.134.205, B4ms, Scope D code deployed)
- **Monitoring**: `https://monitor.acpgovernance.com` (acp-monitoring, 168.62.160.14, B2s — Grafana + Langfuse + Prometheus)
- **License Server**: `https://license.acpgovernance.com` (AWS EC2, 34.233.166.175)
- **Database**: `acp-postgres-db.postgres.database.azure.com` (Azure PostgreSQL Flexible, Central India)

## Deleted (April 16, 2026)
- Loan AKS cluster + all loan infrastructure (rg-loan-underwriting-dev) — code preserved at `rawathemant246/Loan-origination-Agents:acp/govern-`
- NiveshAI standalone VM (20.116.221.81) — NiveshAI API still runs as Docker container on vm-mirofish:5001
- FacilitationServer, cvbuilder-vm-prod, acp-platform-vm, JobCrawler, devbhoomi, soemticsearch, tf-ds-win11
- Old duplicate PostgreSQL (acp-dashboard-db in cv_builder RG)
- NiveshAI demo web app (rg-niveshai-demo)
- Databricks workspace (itc-bd-ne-adb in Itc_Bigdata)

## Deleted (April 17, 2026 — test-mode cost optimization)
- vm-acp-dashboard (B2ms, duplicate unused VM) — saved ~$60/mo
- acp-monitoring (B2s, standalone monitoring VM) — saved ~$30/mo (Grafana can be re-added as container on vm-mirofish when needed)

## Monthly Azure Cost: ~$50/mo (test-mode, down from $525/mo)
- vm-mirofish (B2s, downgraded from B4ms; auto-shutdown 9pm IST daily): ~$15
- PostgreSQL now containerized on vm-mirofish (was managed B1ms, saved $25/mo)
- Redis container on vm-mirofish (acp-redis, hardened with password + AOF)
- AI agent dev infra (pay-per-use): ~$30
- Storage + backups + IPs: ~$5
- Azure managed PostgreSQL (acp-postgres-db): DEPRECATED — stuck in Updating state Apr 20, will delete when unstuck

**Production capacity recovery (30 min):**
- Upgrade vm-mirofish B2s → B4ms: `az vm resize -g RG-ACP-DASHBOARD -n vm-mirofish --size Standard_B4ms`
- Upgrade PostgreSQL B1ms → D2ds_v5: `az postgres flexible-server update -g RG-ACP-DASHBOARD -n acp-postgres-db --sku-name Standard_D2ds_v5 --tier GeneralPurpose --yes`
- Disable auto-shutdown: `az vm auto-shutdown -g RG-ACP-DASHBOARD -n vm-mirofish --off`

## Key Facts
- 32 active governance controls across Q1-Q35 (5 reserved empty slots)
- 8 verified frameworks: LangGraph, Azure Agent, Bedrock, Databricks, Copilot, MCP, CrewAI, OpenAI
- Terraform scanner: aws_lambda_function patched, Cloud Run/ECS/Container Apps detected
- 6 compliance frameworks: EU AI Act, GDPR, OWASP, RBI FREE-AI, NIST AI RMF, UK AI
- License: ENTERPRISE tier, 10,000 agents, 360 days remaining
- Heartbeat: agent pushes OUTBOUND HTTPS every 10s, no VPN/peering needed
- Scope D audit: `docs/scope-d-audit.md`
- Owner: Mahendra (kmsb80@gmail.com)

## Next: Credit Card Agent
- User will build in a separate new repo (LangGraph Supervisor pattern)
- ACP governance via `govern()` or onboarding portal at dashboard.acpgovernance.com
- License validated, dashboard deployed with Scope D code, ready to receive heartbeats
