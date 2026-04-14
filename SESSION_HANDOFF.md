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
| **`main`** | Stable, deployed |
| **`feat/governance-map`** | main + governance map + EvoAgentX + scanner fixes (22 commits) |
| **`feat/evolution-ui`** | main + evolution engine |

---

## What Was Built (Session 6 — April 14-15, 2026)

### Governance Map (React Flow)
- `/governance-map` page with interactive agent topology graph
- Agent nodes: framework, tier, budget bar, control icons, action buttons
- Pause/Stop/Kill/Resume/De-escalate on every agent
- Detail drawer: cost/approval/control alerts, full governance config
- Sub-agent popup: audit logs, triggered controls, traces
- Grid layout (standalone) + dagre (connected workflows)
- BU/Tier/Status dropdown filters + search

### Sticky Escalation + De-escalate
- Sticky statuses (escalated/killed/stopped/paused) not overridable by heartbeats
- CIO de-escalate endpoint: POST /api/agents/{id}/deescalate

### Scanner (10 Frameworks)
- EvoAgentX support: 24 nodes, 29 edges detected
- False positive fix: asyncio.run() no longer triggers bedrock
- Scan quality validation warnings

### ACP Apply (Deployment Generator)
- Auto-generates Dockerfile patches + K8s manifests
- Full deployment-ready package from acp_apply.py

### EvoAgentX Adapter
- acp-sdk/acp/adapters/evoagentx.py
- Auto-detection in govern() + acp_protect()

### Loan Origination Deployment (AKS)
- 22-agent EvoAgentX workflow deployed to Azure AKS
- Frontend: http://20.10.235.153:8000
- GPT-5.2 (Azure OpenAI) working — $0.004/application
- Form submit triggers workflow end-to-end
- 19 troubleshooting issues resolved and documented

---

## Live Deployments

| Service | URL |
|---------|-----|
| ACP Dashboard | https://dashboard.acpgovernance.com |
| Grafana | https://monitor.acpgovernance.com |
| Langfuse | https://langfuse.acpgovernance.com |
| License Server | https://license.acpgovernance.com |
| Loan App | http://20.10.235.153:8000 |
| Loan API Docs | http://20.10.235.153:8000/docs |

---

## NEXT SESSION — MUST DO

### Priority 1: Full 22-Agent Pipeline
LeadQualification runs but stops on validation errors (optional fields are None). Fix:
- Make all agent prompt fields optional or provide defaults
- Test full 5-phase execution across all 22 agents
- Verify ACP heartbeats during execution

### Priority 2: Merge feat/governance-map to main
22 commits. Run test suite, merge to main, deploy.

### Priority 3: Claude Opus on Azure AI Foundry
Deployment exists but API format differs from Azure OpenAI. Need Foundry SDK or correct REST path.

### Priority 4: ACP Apply E2E Test
Test acp_apply.py on a fresh repo — should produce govern() + Dockerfile + K8s manifests.

### Priority 5: Frontend Live Updates
WebSocket for real-time agent pipeline progress during loan processing.

---

## Test Commands
```bash
cd acp-sdk && python -m pytest tests/ -v
python scripts/e2e_healthcheck.py
python scripts/api_connectivity_check.py
python scripts/banking_demo_agent.py
kubectl get pods -n loan-underwriting
curl http://20.10.235.153:8000/api/v1/health
```

---

## Credentials
See: `~/.claude/projects/.../memory/reference_credentials.md`

---

*Owner: Mahendra (kmsb80@gmail.com) | ACP v0.4.0 | April 15, 2026*
