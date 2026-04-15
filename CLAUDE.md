# ACP Governance Platform — Session Context

## Primary Repository
This (`mahi80/rbi`) is the **main repo** for all work. Do NOT use `mahi80/acp`.

## Branches
- `main` — stable, client-ready (18 tables, 20 pages, 85 tests)
- `feat/evolution-ui` — evolution engine (20 tables, 21 pages, isolated for testing)

## Architecture
- `acp-sdk/` — 32 active governance controls across Q1-Q35 (Q6, Q20, Q25, Q26, Q27 are reserved empty slots), 9 protocol adapters (LangGraph, CrewAI, MCP, A2A, Azure, Bedrock, Databricks, Copilot, OpenAI)
- `acp-dashboard/` — FastAPI backend + React 19 frontend (20-21 pages)
- `acp-license-server/` — License generation (RSA-4096), NOT shared with clients
- `acp-evolve/` — Genetic algorithm evolution (on feat/evolution-ui branch)
- `clients/niveshai/` — Reference implementation (NiveshJAI investment advisor)

## Deployments
- NiveshAI app: `azureuser@20.116.221.81` (niveshai.itcdirect.net)
- ACP Dashboard: `azureuser@20.219.134.205:3000`
- License server: `license.acpgovernance.com` (AWS)

## Key Facts
- 6 compliance frameworks: EU AI Act, GDPR, OWASP, RBI FREE-AI, NIST AI RMF, UK AI
- 77 RBI sub-controls with checklist + auditor export
- SBI license: ACP-ENT-SBI-939cc34f
- Owner: Mahendra (kmsb80@gmail.com)
