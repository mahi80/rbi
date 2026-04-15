# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-15 | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status |
|--------|--------|
| **`main`** | Stable, includes Session 6+7 (merge commit 0b95878) — ready to deploy |
| **`feat/governance-map`** | Merged to main via --no-ff; can be deleted after deploy |
| **`feat/evolution-ui`** | main + evolution engine (needs rebase) |

---

## What Was Built (Session 7 — April 15, 2026)

All 5 Session 6 priorities shipped.

### P1: Loan pipeline validation fix
- `rawathemant246/Loan-origination-Agents` branch `acp/govern-`, commit 97cfe78
- 14 conditional output fields across 11 EvoAgentX agents flipped to `required=False`
- Fields: rejection_reason, missing_documents, inconsistency_flags, credit_flags, discrepancy_flags, seasonality_flags, hidden_debts, required_conditions, bias_flags, fraud_type, tampered_fields, evidence, loan_account_number, first_emi_date
- LeadQualification no longer stops on validation errors when the LLM returns None for success-path fields
- Smoke-tested: all 23 agent factories build their CustomizeAgent schemas cleanly; `python -m compileall src/` green
- **Deferred to Session 8**: full 5-phase execution on AKS (need valid LiteLLM creds + kubectl rollout)

### P4: ACP Apply E2E test
- `acp-sdk/tests/test_acp_apply.py` + `acp-sdk/tests/fixtures/mock_repo/{agent.py,requirements.txt,Dockerfile}`
- 3 new tests: dry-run makes no changes, full apply produces all artifacts, re-apply is idempotent
- Covers scanner report → govern() insertion + .env.acp + requirements patch + Dockerfile patch + k8s/ manifests (4 files)
- acp-sdk pytest: 164 → 167 (all passing, 0.49s)

### P5: Pipeline-progress WebSocket live updates
- Backend (`acp-dashboard/app.py`): heartbeat route emits new `pipeline_progress` event when body has `current_stage` + `completion_pct`; existing heartbeat broadcast unchanged; `/ws` docstring lists new event
- Frontend: new `useAgentWebSocket.ts` hook with exponential-backoff reconnect (500 ms → 30 s cap), invalidates `['agents']` query on heartbeat/alert/registered events, buffers pipeline_progress into `Map<agent_id, {stage, progress}>`
- `GovernanceMap.tsx` shows a Live/Polling tag (wifi/disconnect icon) next to the agent count
- Smoke-tested via preview_start + Vite: hook connects, proxies /ws, falls back gracefully when backend is down; tsc --noEmit clean

### P3: Claude Opus on Azure AI Foundry
- `acp-sdk/acp/adapters/azure_ai.py`: new `_is_claude_deployment()` helper; `get_agent_config()` reads `AZURE_AI_FOUNDRY_ENDPOINT` + `AZURE_AI_FOUNDRY_DEPLOYMENT`, flips `provider/model/endpoint` when both are set and deployment name matches Claude; falls back to Azure OpenAI gpt-4o otherwise
- `acp-sdk/acp/controls/policy_llm.py`: new provider `"azure-foundry"` with `_init_azure_foundry_claude()` (lazy-imports `azure.ai.inference.ChatCompletionsClient` + `AzureKeyCredential`) and `_call_azure_foundry_claude()`; graceful fallback to built-in keywords when SDK missing or env absent
- `acp-sdk/pyproject.toml`: new optional extra `azure-foundry = ["azure-ai-inference>=1.0.0b7", "azure-core>=1.30.0"]`, also folded into `all`
- +4 tests in `test_adapters.py` covering routing, fallback, mixed env, and the claude-detection helper
- acp-sdk pytest: 167 → 171 (all passing, 0.48s)

### P2: Merge feat/governance-map → main
- Merge commit `0b95878` on main via `--no-ff`
- 21 commits landed: 18 from Session 6 + 3 from Session 7 (P4, P5, P3)
- Pushed to origin/main
- **Deploy to `dashboard.acpgovernance.com` and the AKS loan cluster is NOT done this session** — held for explicit user approval

---

## Live Deployments

| Service | URL | Status |
|---------|-----|--------|
| ACP Dashboard | https://dashboard.acpgovernance.com | OLD (Session 5) — needs redeploy to pick up Session 6+7 |
| Grafana | https://monitor.acpgovernance.com | unchanged |
| Langfuse | https://langfuse.acpgovernance.com | unchanged |
| License Server | https://license.acpgovernance.com | unchanged |
| Loan App (AKS) | http://20.10.235.153:8000 | OLD image — Session 7 P1 fix not yet rolled out |
| Loan API Docs | http://20.10.235.153:8000/docs | unchanged |

---

## NEXT SESSION — MUST DO

### Priority 1: Deploy Session 6+7 to production
- Redeploy `acp-dashboard` (frontend + backend) to pick up Governance Map, de-escalate, sticky statuses, EvoAgentX adapter, WebSocket live updates, Azure Foundry adapter
- Verify Governance Map page renders with `Live` tag (not `Polling`) once backend /ws is reachable
- Smoke-test Claude Opus via Foundry (set `AZURE_AI_FOUNDRY_ENDPOINT` + `AZURE_AI_FOUNDRY_DEPLOYMENT` + `AZURE_AI_FOUNDRY_KEY`; run `PolicyLLM(provider="azure-foundry").generate_patterns(...)`)

### Priority 2: Full 5-phase loan pipeline on AKS
- Rebuild loan-agents Docker image from `rawathemant246/Loan-origination-Agents:acp/govern-@97cfe78`
- Push to ACR, `kubectl rollout` in namespace `loan-underwriting`
- Submit a test application through `http://20.10.235.153:8000`
- Verify Phase 1 (LeadQualification → DocumentCollection) runs cleanly (the fix target)
- Then verify Phases 2-5 all the way to Disbursement
- Watch `dashboard.acpgovernance.com/governance-map` for live heartbeats + pipeline_progress events from all 22 agents

### Priority 3: Wire pipeline_progress into AgentNode UI
- `useAgentWebSocket` already exposes `pipelineProgress: Map<agent_id, {stage, progress}>` but `GovernanceMap.tsx` doesn't consume it yet
- Extend `AgentNode.tsx` to render a small progress bar + stage chip when the map contains the node's agent_id
- Instrument the loan-agents heartbeat emitter to include `current_stage` + `completion_pct`

### Priority 4: ACP Apply on a real client repo
- Run `acp-apply` on `clients/niveshai/` or a vendored client project
- Verify the generated `.env.acp`, Dockerfile patch, k8s/ manifests are actually deployable
- Add a CLI test harness in `scripts/` so future regressions are caught before merge

### Priority 5: CI/CD for acp-sdk + acp-dashboard
- GitHub Actions: run pytest on PRs, build Docker images, push to ACR, deploy to staging namespace on merge to main
- Gate deploy on 171+ tests passing and preview_start smoke test

---

## Test Commands
```bash
cd acp-sdk && python -m pytest tests/ -v       # 171 tests, ~0.5s
python scripts/e2e_healthcheck.py               # 53 E2E checks (needs live dashboard)
python scripts/api_connectivity_check.py        # 27 API endpoints (needs live dashboard)
python scripts/banking_demo_agent.py            # 9-framework fleet + 35 controls demo
kubectl get pods -n loan-underwriting
curl http://20.10.235.153:8000/api/v1/health
```

---

## Credentials
See: `~/.claude/projects/.../memory/reference_credentials.md`

---

*Owner: Mahendra (kmsb80@gmail.com) | ACP v0.4.0 | April 15, 2026*
