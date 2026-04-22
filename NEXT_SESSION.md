# Next session — resume handoff (post-v23, 2026-04-22)

Quick-resume brief for whoever (or whatever) picks up this work next. Drop this at the top of the next Claude session:

---

## 🔁 Copy-paste resume prompt

```
Resume context: ACP Governance Platform, worktree at
C:\Users\msb80\Documents\itc\project_rbi, GitHub mahi80/rbi:main.

Live: acpgovernance/acp:scope-d-v23 on vm-mirofish (Azure RG-ACP-DASHBOARD,
subscription 3a72be92-287b-4f1e-840a-5e3e71100139). Dashboard at
https://dashboard.acpgovernance.com. License server at
https://license.acpgovernance.com (AWS us-east-1 i-0f6b6bf1876ea59c2,
EIP 34.233.166.175). Alembic head = 022. 278 SDK tests pass.

1 real agent: lending-loan-processing-disbursement
(agent_lending_loan_processing_disbursement_3aacaf, LEN-LOA-01, langgraph).

Read in this order:
  1. NEXT_SESSION.md — THIS FILE, source of truth for what's outstanding
  2. docs/controls/depth-audit-2026-04-22.md — Phase C control scorecard
  3. docs/controls/matrix-auto.md — auto-generated compliance matrix
  4. README.md — v18 mermaid topology + onboarding flow
  5. C:\Users\msb80\.claude\projects\C--Users-msb80-Documents-itc-project-rbi\memory\MEMORY.md

Deploy pattern: git push origin main → az vm run-command to pull+build
acpgovernance/acp:scope-d-v{N+1} → stop/rm/run acp-google with same
mounts + env-file + network + new tag. Full command in "Deploy runbook"
section below.

Infra credentials (copy into your working scratchpad):
  - Azure PG: postgresql://acpadmin:46e1d5c76f8ed6c7a2d3db917fe91509@
    acp-postgres-db.postgres.database.azure.com:5432/acp?sslmode=require
  - Azure Redis: value in /root/acp-google.env on vm-mirofish
    (ACP_REDIS_URL, rediss:// + port 6380)
  - ACP_API_KEY: rotated off the demo value; current in
    /root/acp-google.env (prefix acp-b06d95e43d...)
  - License-server RSA-4096 key: mounted at
    /app/acp-license-server/keys/private.pem inside acp-google container

Before you start: run a live smoke:
  curl -sk https://dashboard.acpgovernance.com/api/health
    → expect 200
  az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish
    --command-id RunShellScript
    --scripts "docker ps --filter name=acp-google --format '{{.Image}}'"
    → expect acpgovernance/acp:scope-d-v23
```

---

## Where we finished

**Last image**: `acpgovernance/acp:scope-d-v23` (commit `466ea1e` on `main`).
**Session shipped**: v19 through v23 across 12 commits, 68 new tests (278 total, all green).

### Recently closed in this session
- **Phase A (v19)**: canary logging → logger.info; Reports signature-diagnostics panel + `/api/reports/log`; DPIA frontend reload flow
- **Phase B (v20)**: `ACPSandboxMiddleware` (ASGI) for sandbox_probe short-circuit + run-id audit tagging; state-aware SSE probe driver (`SANDBOX_MODE=sse`)
- **Phase C (v21/v22)**: Q14 Fairness 4/5ths enforce, Q21 StateManager persistent checkpoints + RTO/RPO, Q25 PII audit emit, Q26 DataResidency audit emit, Q27 IncidentManager paging + `report_from_exception()`
- **Verification sweep (v22.1)**: `logging.basicConfig` so named loggers surface in docker logs; Q21 volume-mount caveat in SDK README
- **Follow-ups bundle (v23)**: APScheduler Redis-SETNX dedup across workers, reprobe handler → React context, control `_meta` attribute + registry, auto-generated cross-framework compliance matrix doc, control-name normalization at toggle endpoint + sandbox probe filter, Q14/Q25/Q26/Q29 auto-wired to IncidentManager

---

## Outstanding (not blocking customer demo, but the natural next sprint)

### 1. Deeper behavioural tests — promote 25 FUNCTIONAL controls to SOLID
**Effort**: ~4 days
**Why**: Phase C smoke tests (28 in `test_p2_controls.py`) cover happy-path + one block path per control. SOLID tier needs multi-scenario coverage: edge cases, state transitions, concurrent fires, adversarial inputs.
**Entry point**: `acp-sdk/tests/test_p2_controls.py` — extend each Q-test from 2-3 cases to ~6-8.
**Target tier distribution after**: 35 SOLID, 0 FUNCTIONAL.
**How to pick first**: the Q-controls most likely to be audited first — Q25 PII, Q29 Injection, Q31 Memory Governance, Q35 Data Flow — have the least deep test coverage today.

### 2. Semantic-embedding policy classification (Step 2 of the 13-step flow)
**Effort**: ~1-2 days
**Why**: Current `PolicyLLM` converts plain-English policies into regex patterns. Regex trips false positives on things like *"we outperform every competitor"* when the rule is *"no competitor mentions."* A vector-embedding classifier catches intent, not substring.
**Entry point**: `acp-sdk/acp/controls/policy_llm.py` — add an `embedding_classify(text, policy_embedding, threshold)` method.
**Needs**: a vector DB. Recommended: pgvector extension on the existing `acp-postgres-db` Azure Flexible PG — already has 32GB of storage headroom, no new infra.
**Fallback**: if pgvector isn't an option, `faiss-cpu` in-memory indexed from startup.

### 3. Full DinD sandbox rebuild mode
**Effort**: ~3 hrs
**Why**: Current `SANDBOX_MODE` defaults to `audit_log` (fastest). `SANDBOX_MODE=docker` and `SANDBOX_MODE=sse` exist and work. The v2 design calls for a THIRD mode — `SANDBOX_MODE=rebuild` — that fetches the customer's `acp/govern-{code}` branch, builds a fresh image, runs it in a throwaway container, probes it, tears down. True per-PR isolation instead of hitting the live agent.
**Entry point**: add `_invoke_via_rebuild()` in `acp-dashboard/sandbox_runner.py` alongside the existing `_invoke_via_sse` / `_invoke_via_docker` / `_invoke_via_audit_log`. Requires `git clone` + `docker build` + `docker run` + health probe via the existing DinD pipeline.
**Gotcha**: build time is 3-5 min per probe cycle, so cap at once-per-CI or once-per-deploy rather than per-probe-run.

### 4. Simulation3D orbs (`SimulationScene.tsx` — currently dead code)
**Effort**: ~1 day
**Why**: During the Phase B recon we discovered `acp-dashboard/frontend/src/components/simulation/SimulationScene.tsx` defines a 3D canvas with `ControlRings` / `AgentOrb` / `ParticleStream` but **no page imports it**. The Simulation page (`Simulation3D.tsx`) renders `CreditCardPipeline` (2D) instead. The 3D scene was built earlier but never wired in.
**Entry point**: `acp-dashboard/frontend/src/pages/Simulation3D.tsx` — add a `<SimulationScene />` render path when a toggle says "3D view." Wire the ControlOrb onClick to the new `ReprobeProvider` context from v23.
**Rendered demo value**: this is what the sales deck shows. Worth landing before any real customer demo.

### 5. Real `{FRAMEWORK}_CANARY_TARGET_URL` env vars for the 8 non-LangGraph frameworks
**Effort**: trivial once the agents exist, but blocked on having them
**Why**: Phase 3N shipped skip-only canaries for CrewAI/OpenAI/MCP/A2A/Azure/Bedrock/Databricks/Copilot. They graceful-skip with `not_registered` today. When a customer registers a real agent for any of these frameworks, set e.g. `CREWAI_CANARY_TARGET_URL=https://their-agent.example.com/run` in `/root/acp-google.env` and restart `acp-google` — skip flips to live automatically.
**Nothing to code.** It's an ops task for the first customer in each framework.

---

## Also parked (smaller items from earlier session that are still pending)

| From | Item | Effort |
|---|---|---|
| Phase A carry-over | Full behavioural testing of `/api/reports/verify` with a malformed signature block (currently tested only with flip-byte tamper — what about signature-b64-truncation? empty footer?) | 2 hrs |
| Phase B carry-over | SDK-side metric: reporter should publish a `sandbox_probe_count` counter per heartbeat so dashboard can prove probes don't bill real LLMs | 1 hr |
| Phase C carry-over | 6 of 25 FUNCTIONAL controls are observer-only by debatable design (Q10 DriftDetector, Q17 Experiment, Q22 SLAMonitor, Q27 sub-set) — revisit whether Q10 should block on critical drift | 3 hrs |
| v23 carry-over | Control-name normalization is mirrored in both `acp-sdk/acp/controls/_meta.py` (canonical) and `acp-dashboard/control_names.py` (mirror). Replace mirror with direct SDK import once dashboard adds acp-sdk as a requirements.txt dependency | 30 min |
| v23 carry-over | `scripts/build_control_matrix.py` should be CI-automated so `matrix-auto.md` is regenerated on every `_meta.py` commit | 30 min (GitHub Action) |

---

## Deploy runbook (copy-paste per tag bump)

```bash
# 1. Push your changes
git push origin HEAD:main

# 2. Build + run the new image on vm-mirofish
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript --scripts "bash -c '
  sudo -u azureuser -i bash -c \"cd /home/azureuser/rbi-git && git pull --ff-only origin main\";
  cd /home/azureuser/rbi-git/acp-dashboard && docker build -t acpgovernance/acp:scope-d-v<N+1> . 2>&1 | tail -3;
  docker stop acp-google 2>/dev/null; docker rm acp-google 2>/dev/null;
  docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    -v /var/run/docker.sock:/var/run/docker.sock \
    --env-file /root/acp-google.env \
    acpgovernance/acp:scope-d-v<N+1>;
  docker network connect loan-origination-agents_loan-network acp-google;
  sleep 25;
  docker ps --filter name=acp-google --format \"{{.Image}} | {{.Status}}\";
  curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w \"health=%{http_code}\\n\"
'"
```

### Deploy gotchas

1. **Alembic duplicate-revision halts upgrade** — run `python scripts/deploy_check.py` locally first (catches this).
2. **VM auto-shutdown** — disabled as of v18 (`az vm auto-shutdown -g RG-ACP-DASHBOARD -n vm-mirofish --off`). If the VM is ever powered off manually, start it + `docker compose up -d` the loan stack (it has no restart policy).
3. **Container must attach to BOTH networks** — `acp-net` (for acp-postgres/redis/other) + `loan-origination-agents_loan-network` (for loan-app). The `docker network connect` line in the deploy script handles this.
4. **`ACP_API_KEY` rotation** — if you rotate the dashboard's key in `/root/acp-google.env`, you must ALSO update `/home/azureuser/loan-agent/Loan-origination-Agents/.env` + `docker compose up -d --force-recreate app` on the loan stack. Otherwise heartbeats 401.
5. **Node 22 required for frontend build** — multi-stage Dockerfile handles this automatically; local `npm install` outside the image will fail on node<22.

---

## Key file map

### SDK (acp-sdk/)
- `acp/controls/_meta.py` — **source of truth** for Q-number ↔ class ↔ compliance mapping
- `acp/controls/__init__.py` — attaches `_meta` to each control class
- `acp/request_context.py` — sandbox middleware + `enter_request_context()`
- `acp/guard.py:__init__` — auto-instantiates `self._incident_manager` (v23)
- `acp/observability/_audit_emit.py` — `emit_tool_audit()` primitive every control uses
- `tests/test_control_meta.py` — 14 tests guarding the registry invariants
- `tests/test_incident_autowire.py` — 8 tests for Q14/Q25/Q26/Q29 → Q27 auto-paging
- `tests/test_p1_controls.py` — 18 tests for fairness/DR/PII/residency
- `tests/test_p2_controls.py` — 28 smoke tests for Q27-Q35

### Dashboard (acp-dashboard/)
- `app.py` — FastAPI routes, including APScheduler startup at ~line 6100
- `control_names.py` — mirror of SDK's Q-number registry for casing normalization
- `sandbox_runner.py` — 3 modes: `audit_log` (default) / `docker` / `sse`
- `scripts/run_canary.py` — canary orchestrator (triggered by APScheduler)
- `report_signer.py` — RSA-PSS-SHA512 + verify + public-key export
- `dpia_generator.py` — reportlab PDF with 6 Annex IV sections
- `alembic/versions/` — migrations at head `022`
- `frontend/src/components/pipeline/ReprobeContext.tsx` — the v23 React context that replaced the window global

### Ops
- `scripts/build_control_matrix.py` — regenerates `docs/controls/matrix-auto.md`
- `scripts/deploy_check.py` — pre-flight (docker, alembic, pg, redis, terraform)
- `scripts/verify_acp_integration.py` — Scope D 8-framework verifier (inline fixtures)

### Docs
- `README.md` — v18 mermaid topology + onboarding flow
- `docs/controls/depth-audit-2026-04-22.md` — control scorecard
- `docs/controls/matrix-auto.md` — cross-framework compliance mapping (15 KB, regenerable)
- `NEXT_SESSION.md` — this file

---

## Live state snapshot (2026-04-22)

| Component | Status | Version/Config |
|---|---|---|
| Dashboard container | Healthy | `acpgovernance/acp:scope-d-v23` |
| PostgreSQL | Healthy | Azure Flexible B1ms, alembic `022`, 1 agent / 127 audit / 25 canary / 0 reviews / 3 reports / 1 DPIA |
| Redis | Connected | Azure Cache Basic C0, heartbeat buffer active |
| Canary scheduler | Running | Redis-SETNX leader lock held by pid=11; 6h interval |
| License server | Running | AWS t3.micro `i-0f6b6bf1876ea59c2` in us-east-1 |
| DNS | Clean | 3 A records in Route 53 (`dashboard`, `loan`, `license`); `monitor` was deleted this session |

**Monthly burn**: ~$72/mo ACP-attributable (~$64 Azure + ~$8 AWS license server). Non-ACP resources on the shared AWS account are left untouched per prior instruction.

---

## Things NOT to touch without a ticket

- **SageMaker**: fully purged this session (25 notebooks + 6 endpoints + 5 Studio apps + 9 domains deleted). If a new DS team wants to rebuild, see the "Can they? Yes" section of the chat transcript.
- **vm-mirofish auto-shutdown**: off. Re-enable with `az vm auto-shutdown --on --time 2100` only if deploying to a cost-constrained dev environment.
- **Azure PG firewall**: narrowed to just vm-mirofish's IP (`20.219.134.205`). Adding new IPs requires an explicit rule.
- **3 unattached AWS EIPs** (3.93.249.144, 34.197.170.5 tagged Redshift, 52.6.113.98): not ours. User instruction: leave them.
- **Route 53 `pran-poc-key` EC2 instance** (`i-04d480f3f69de50eb`, unnamed t3.micro): not ours — belongs to a colleague.

---

*Session end: 2026-04-22, branch `claude/bold-northcutt-900d69`, HEAD `466ea1e`, working tree clean.*
