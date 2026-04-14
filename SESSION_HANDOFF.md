# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-14 | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status |
|--------|--------|
| **`main`** | Stable, deployed |
| **`feat/evolution-ui`** | main + evolution engine |

---

## What Was Built (Session 5 — April 14, 2026)

### Q28-Q35 Full Integration
- 8 config dataclasses + 8 _Control wrappers in guard.py
- 20 controls active with defaults, `get_controls_status()` reports all
- All 3 governance presets updated, 6 new default policies, 20 seed data entries

### Frontend (32 Pages, 0 TypeScript Errors)
- Controls.tsx: 35 controls in 5 categories
- OnboardAgent.tsx: 9 Q28-Q35 form fields with defaults
- RegulatoryReports.tsx: BU/Process/Agent filter for auditors
- Build verified, all pages compile clean

### Security
- Fernet encryption (replaced XOR), RBAC, rate limiting, session hardening

### Scanner (9 Frameworks)
- All frameworks detect integration points (was only LangGraph + Databricks)
- Multi-line function call handling fixed
- Variable name extraction from source lines

### Reports
- Q28-Q35 mapped to all 6 frameworks
- 9 new RBI sections (inventory, 77 checklist, vulns, complaints, DLP, performance, controls, incidents)

### Customer Complaints (RBI Rec 18)
- ComplaintModel + `POST/GET/PATCH /api/complaints` + stats

### Licensing
- Embedded PRO: 50 agents, 35 controls, offline
- Tier controls 24 → 35, DB schema fixed, E2E tested

### Infrastructure
- Azure PostgreSQL (`acp-postgres-db.postgres.database.azure.com`, auto-backup)
- Monitoring VM: Prometheus, Grafana, Langfuse, Alertmanager (SSL)
- One-click deployment package, Docker build verified
- NiveshAI: Ollama local LLM

### Testing (244 Total)
- 164 pytest (ALL PASS)
- 53 E2E health checks (ALL PASS)
- 27 API connectivity (ALL PASS)

---

## Live Deployments

| Service | URL |
|---------|-----|
| Dashboard | https://dashboard.acpgovernance.com |
| Grafana | https://monitor.acpgovernance.com |
| Langfuse | https://langfuse.acpgovernance.com |
| License Server | https://license.acpgovernance.com |

---

## NEXT SESSION — MUST DO

### Priority 1: Visual Workflow Editor
React Flow drag-and-drop canvas for multi-agent workflow design. Install `@xyflow/react`. New pages: WorkflowEditor.tsx, AgentNode.tsx, DecisionNode.tsx. Update OnboardAgent.tsx with workflow type selector. Update Processes.tsx with interactive graph.

### Priority 2: Complaints Dashboard Page
Backend API done. Need frontend: list, create, resolve, escalate, stats.

### Priority 3: Helm Umbrella Chart
bitnami/postgresql + redis subcharts, unified values.yaml.

### Priority 4: SDK Binary Obfuscation
Nuitka build, SHA256 integrity manifest.

### Priority 5: CI/CD Pipeline
GitHub Actions: build, test, push Docker, deploy.

---

## Test Commands
```bash
cd acp-sdk && python -m pytest tests/ -v       # 164 tests
python scripts/e2e_healthcheck.py               # 53 tests
python scripts/api_connectivity_check.py        # 27 endpoints
```

---

## Credentials
See: `~/.claude/projects/.../memory/reference_credentials.md`

---

*Owner: Mahendra (kmsb80@gmail.com) | ACP v0.4.0 | April 14, 2026*
