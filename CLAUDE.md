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

## Monthly Azure Cost: ~$400/mo
- vm-mirofish (B4ms): ~$120
- acp-monitoring (B2s): ~$30
- acp-postgres-db (Flexible): ~$200
- AI agent dev infra (pay-per-use): ~$50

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
