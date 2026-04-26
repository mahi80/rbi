# How to use AEGIS — end-to-end with Q

**For**: operators (BU heads, CIOs, platform admins) using `dashboard.acpgovernance.com`.
**Source of truth (live)**: this page. Q (the chat mascot) reads `acp-dashboard/ai_guide.md` for inline answers, but the full step-by-step is here.
**Last refreshed**: 2026-04-26 (post-v58.5, post-PG cutover).

---

## TL;DR — what AEGIS is, in one diagram

```mermaid
flowchart LR
  subgraph CLIENT["Operator surface (you)"]
    UI[React dashboard<br/>32 pages]
    Q[Q — chat mascot<br/>Watch tab + chat]
  end

  subgraph CTRL["Control plane (vm-mirofish)"]
    API[FastAPI<br/>acp-google container]
    PG[(PostgreSQL<br/>acp-postgres container<br/>local — cutover 2026-04-26)]
    REDIS[(Redis<br/>Azure Cache<br/>leader-locks + rate-limit)]
    OLLAMA[Ollama sidecar<br/>Gemma 3 4B<br/>narration + embeddings]
  end

  subgraph PIPELINE["Onboarding & enforcement (the main loop)"]
    ONB[1. Onboarding form] --> VULN[2. AEGIS vuln scanner<br/>vendored]
    VULN --> BU[3. BU Head approves]
    BU --> CIO[4. CIO approves]
    CIO --> SBX[5. Sandbox<br/>Docker-in-Docker<br/>30 probes]
    SBX --> PATCH[6. govern&#40;&#41; patch<br/>injected as PR]
    PATCH --> PROD[7. Production agent<br/>SDK-wrapped]
  end

  subgraph RUNTIME["Runtime governance (every running agent)"]
    SDK[acp-sdk<br/>33 controls<br/>Q1–Q36]
    HB[Heartbeat every 10s<br/>OUTBOUND HTTPS only]
    AUDIT[(audit_log<br/>192 rows today)]
    RISK[cyber_risk score<br/>0–100, recomputed 5min]
  end

  subgraph QBRAIN["Q's brain (10 detectors, 30s tick)"]
    DETECT[heartbeat_silence<br/>fresh_incident<br/>control_spike<br/>budget_runaway<br/>undeclared_subagent<br/>threat_detection_open<br/>cyber_risk_critical<br/>cyber_risk_jump<br/>threat_intel_pulse<br/>relaxation_opportunity<br/>correlated_pattern]
    EVOLVE[Genetic evolver<br/>RLHF every 6h<br/>operator-gated promote]
    INTEL[Threat intel<br/>OWASP + GitHub<br/>opt-in fetch]
    MEM[Semantic memory<br/>cosine recall<br/>have-we-seen-this]
  end

  UI --> API
  Q --> API
  API <--> PG
  API <--> REDIS
  API --> OLLAMA
  PROD --> SDK
  SDK --> HB
  HB --> API
  API --> AUDIT
  AUDIT --> RISK
  AUDIT --> DETECT
  DETECT --> Q
  EVOLVE --> DETECT
  INTEL --> DETECT
  MEM --> Q
```

---

## The 13 steps, end-to-end

### Step 1 — Organisation → BU → Process

`/orgs` (or via the registration form). One platform tenant has many BUs (lending, wealth, insurance, treasury, …); each BU has many processes (loan-processing-disbursement, credit-card-onboarding, KYC-verification, …); each process can host many agents.

Why it matters: every audit row, alert, control firing, and cost number is tagged `(bu, process_name, agent_id)` so reports roll up cleanly to the right business owner.

**Q's view**: in the Watch tab, BU filter chips appear automatically when alerts span >1 BU.

### Step 2 — Global policies (default + custom + NLP-to-policy)

`/policies`. Two layers:

1. **Default global policies** — ship in `acp-dashboard/default_policies.py`. Examples: PII regex set, injection patterns, RBI FREE-AI sub-controls. Every agent inherits these unless explicitly disabled.

2. **Custom policies in plain English** — write a sentence in the policy form. Example: *"Reject any tool call where the response contains a credit-card-style 16-digit number, unless the calling agent has the `pci_cleared` tag."*

**How NLP → control conversion works (today)**:
- The form sends the text to `acp-sdk/acp/controls/policy_llm.py::generate_patterns()` (server-side).
- That function uses one of three paths in order:
  1. **Azure OpenAI embeddings** if `AZURE_OPENAI_API_KEY` is set — semantic nearest-neighbour against the intent-category library (`shipped 0.3.0`).
  2. **Caller-injected `embed_fn`** — for tenants who want to use their own embedding endpoint (Bedrock, on-prem, etc.).
  3. **Deterministic offline hash-embedding fallback** — runs without any external service so the platform doesn't break if the LLM is unavailable. Lower fidelity, but produces a stable rule.
- The output is a list of regex patterns + a category tag (e.g. `("\\b\\d{13,19}\\b", "PCI_PAN")`) that gets saved to the `global_policies` table.
- At runtime, every tool call's args + outputs are scanned against the active patterns; matches fire `Q5_ContentScanner` or the appropriate Q-control.

**Important**: the LLM you provide is used only to *translate* the policy to patterns ONCE at policy creation time. Runtime enforcement is pure regex/code — no LLM calls in the hot path, so latency stays predictable and there's no per-decision API egress.

### Step 3 — Notifications (still pending — explicit gap)

`/notifications`. Schema is in `db.py::NotificationConfigModel` (Slack webhook, Teams webhook, Telegram, SMTP, admin email, business-hours window, severity → channel routing). The model exists; the UI form exists; the dispatcher exists at `notifications.py`.

**What's missing**: end-to-end smoke test against real channels has not been run for the v58.x deploy. **Action for the operator**: fill in at least `slack_webhook_url` + `admin_email` + click "Send test alert" before relying on it for production paging.

### Step 4 — License (50 by default, real key for production)

`/license`. Embedded PRO license ships with the platform: 50 agents, 33 controls, no key needed for initial use. To raise the agent cap (or unlock multi-tenant), upload a key from the License Server (`license.acpgovernance.com`).

The license is RSA-4096-signed; `app.py` validates it on every container start and refuses to register agent number 51+ without a valid Enterprise key.

### Step 5 — All agents view + runtime control toggles ✅ verified

`/agents`. Every BU's agents in one table: status, BU, process, autonomy tier, cost-burn, last heartbeat, override rate. Filter by BU/status.

**Runtime control toggle** (you asked to double-check this):
- Endpoint exists: `POST /api/agents/{agent_id}/controls/{control_name}/toggle` with body `{"enabled": false}`.
- Writes to `governance_config.disabled_controls` (blacklist).
- Effective on the **next tool call** — no agent restart needed.
- Example: disable Q11 (cost) on a low-risk batch agent at 11pm before the overnight run.
- Q automatically narrates the change to the Watch tab so the audit trail captures the operator who flipped it.

⚠️ **Sacred-set guard**: the relaxation engine (v58.0) prevents disabling Q25 / Q29 / Q28 / Q13, and Q14 on financial BUs. Direct toggle still allows it (CIO override) but writes a `RELAX_CONTROL` audit row.

### Step 6 — Approvals page

`/approvals`. Any TIER_1 or TIER_2 agent action that needs human sign-off lands here as a card. Auto-refreshes every 3 s. Approving/rejecting from this page writes the verdict to the `approvals` table and unblocks the agent.

**Mascot quick-action deep-link**: confirmed live. When the chat panel suggests "Open approvals" the action is `{href: "/approvals"}` which the frontend navigates to via `react-router`. ✓

**Common gotcha**: an agent in `paused` state waiting for approval keeps showing on the agent's monitor page until the verdict lands; refreshing won't clear it.

### Step 7 — Review Queue (RLHF) — empty today, expected

`/review-queue`. After every agent decision flagged as low-confidence, the result lands here for a star-rating + reason override. Used by the v56.0 RewardSignal system to feed Q's evolutionary trainer.

**Why it's empty for the loan agent today**: the loan agent doesn't currently flag any decision as low-confidence (Q12 FeedbackCollector with default config = manual feedback only). The `mascot_alert_feedback` table on the live DB has 1 row (1 RLHF signal — the v56.0 manual ack).

**API check** (you asked): `GET /api/review-queue` returns `{"items": [], "total": 0}` — the API is wired correctly; the empty state reflects reality. To populate, set `Q12FeedbackConfig.active_learning=true` on the loan agent so uncertain decisions auto-route here.

### Step 8 — Governance Map (graph view of agents + sub-agents)

`/governance-map`. Force-directed graph: each node is an agent or sub-agent; edges show declared sub-agent relationships from `sub_agents_json`. Click a node → drawer slides in with: status, recent audit (10 rows), pause/resume/kill buttons, traces to recent tool calls.

**What I verified**:
- Drawer opens on click → `AgentActionsDrawer.tsx`.
- Status changes hit `/api/agents/{id}/{pause,resume,kill}` (admin-gated).
- Recent audit table reads `/api/audit?agent_id=…&tool_name_prefix=agent_action&limit=10`.
- The 4-hour history is cached in Redis (5-min TTL) so the drawer opens fast.

What you may have missed: sub-agents declared in `sub_agents_json` but never observed in audit_log get a 🟡 ribbon ("declared but never used"); undeclared sub-agents that ARE observed get a 🔴 ribbon (the v54.0 `undeclared_subagent` detector). Q raises an alert when a 🔴 appears.

### Step 9 — Simulation (Docker sandbox; 30 probes)

`/simulation`. Whenever an agent is onboarded and the CIO approves, a Docker-in-Docker container is spun up on `vm-mirofish`. Inside the DinD: a clone of the agent's code with the `govern()` patch applied. The platform then runs **30 probes** (PII, injection, jailbreak, cost-runaway, tool-permission, etc.) against it.

The sandbox runs against the actual code path — same SDK, same configuration, same controls. The only difference is the agent's **upstream targets** (DB, APIs) are mocked or read-only. Production data never enters the sandbox.

**Drawer testing UX** (you asked how): the simulation page has each sub-agent as a row in a drawer. Click a sub-agent → fires that sub-agent's specific probe set against the DinD instance and renders the result inline. Pass/fail per probe + CVSS for failures (Q23 RedTeamRunner).

**⚠️ Gotcha — agent_id matching** (you flagged this): sandbox_runner.py has TWO match paths for audit rows:
1. **Exact `agent_id` match** — works when the SDK reports audit rows with the canonical dashboard `agents.id` (the standard pattern; the loan-app does this — verified live, 191 rows match).
2. **Substring fallback on `agent_code` (lowered, dash-to-underscore)** — only fires for legacy agents whose audit rows use `agent_code` as the key.

**For the loan agent specifically** (live verified just now): all 191 audit rows match path 1 cleanly. The `%len_loa_01%` fallback yields 0 — but that's fine because path 1 already worked. Where this WILL bite you: any future agent whose SDK doesn't carry the canonical `agents.id` in audit rows will see 0 probe matches even with traffic flowing. Defence: the new-agent registration handshake should reject agents that don't echo back the assigned `agents.id` on first heartbeat.

### Step 10 — Onboarding agent end-to-end (sandbox flow)

The form fields → flow:

1. Operator fills `/onboard-agent` form: name, BU, process, framework (LangGraph / CrewAI / etc.), endpoint, sub-agent declarations.
2. On submit: AEGIS vuln scanner runs against the agent's repo URL (vendored from `mahi80/antivirus`).
3. Submission lands in `onboarding_requests` table → email/Slack to BU head.
4. **BU Head approves** at `/onboarding-approvals` → sets `bu_approved_at` + actor email.
5. **CIO Approves** → sets `cio_approved_at`. Triggers `_apply_and_push()` in app.py.
6. `_apply_and_push` clones `acp/govern-{agent_code}` branch → injects `govern(...)` wrapper at the right call site → builds Docker image → runs the 30-probe sandbox → on pass, opens a PR back to the agent's main repo.
7. Once the operator merges the PR and redeploys the agent code, the agent registers with the dashboard on first heartbeat → appears in `/agents`.

### Step 11 — Onboarding approvals (BU + CIO + scan)

`/onboarding-approvals`. List view of pending approvals.
- Cards show: scan results (vuln count, severity), framework auto-detection, declared sub-agents, requested controls.
- BU + CIO need to approve in order; CIO approval triggers the sandbox + PR flow above.
- AEGIS vuln scanner blocks approval automatically if any CRITICAL CVE is found (configurable threshold).

### Step 12 — Reports (RBI / EU / UK / US) + how we prove compliance

`/reports`. Generates Word `.docx` (for human review) and PDF (for filing). Frameworks supported:
- **RBI FREE-AI** (India) — 9-section RBI quarterly: inventory, 77 sub-control checklist, vulns, complaints, DLP, performance, controls, incidents, KFS.
- **EU AI Act** — Article 9 (risk mgmt), 10 (data gov), 11 (tech doc), 12 (records), 13 (transparency), 14 (human oversight), 15 (accuracy/robustness).
- **GDPR** — Articles 5 / 6 / 7 / 17 / 22 / 25 / 30.
- **OWASP LLM Top 10** — LLM01 → LLM10 with mitigation evidence.
- **NIST AI RMF** — GOVERN/MAP/MEASURE/MANAGE.
- **UK AI Framework** — Safety / Transparency / Fairness / Accountability / Contestability.

**How compliance is proven** (you asked):
1. Every report is **RSA-PSS signed** at generation time (v45 commit `066f44b`). The signature + content hash + timestamp go into a chain-of-custody ledger (`report_signatures` table).
2. The verifier endpoint `POST /api/reports/verify` takes the report file + checks the signature against the platform's public key. A regulator can verify offline using the public key bundled in `acp-sdk`.
3. **Every claim in the report is backed by a row in a real table**:
   - "32 of 33 controls active" → `SELECT COUNT(*) FROM control_status WHERE status='active'`
   - "0 P1 incidents in last 30 days" → `SELECT COUNT(*) FROM incidents WHERE severity='P1' AND created_at >= NOW() - INTERVAL '30 days'`
   - "RBI Rec 14 board approval recorded" → `SELECT * FROM ai_policies WHERE board_approved=true ORDER BY approved_at DESC LIMIT 1`
4. The `compliance_scores` table (50,334 rows on live DB today) is the audit-trail substrate — every framework-requirement evaluation lands here with `agent_id`, `framework`, `score`, `evidence`, `created_at`.

To prove compliance to a CISO/regulator: hand them the signed `.pdf` + the public key + access to `/api/reports/verify`. They can independently verify the document hasn't been tampered with and that every claim traces to a queryable database row.

### Step 13 — DPIA (Data Protection Impact Assessment, GDPR Article 35)

`/dpia`. A DPIA is GDPR's formal risk-assessment artefact for high-risk data processing. AEGIS generates it as a signed PDF.

**How it works**:
1. Operator fills the DPIA form: data categories processed, processing purpose, legal basis (consent / contract / legitimate interest / legal obligation), retention period, recipients, cross-border transfers, identified risks, mitigation measures.
2. Backend (`dpia_generator.py`) reads the form + cross-references the agent's actual configuration:
   - PII patterns active (Q25)
   - Consent capture mechanism (Q19)
   - Data residency rules (Q26)
   - Memory governance (Q31)
   - Audit trail retention
3. Generates a section-by-section DPIA report covering all GDPR Article 35(7) items: nature/scope/context/purpose, necessity/proportionality, risks to data subjects, safeguards.
4. RSA-PSS signed (same as Step 12 reports).
5. Stored in `dpias` table; downloadable as `AEGIS_DPIA_{id}.pdf`.

The DPIA is generated **per agent**, not platform-wide, because GDPR Article 35 is data-processing-activity-specific.

---

## Cross-cutting concepts you asked about

### Canary (`Q23 RedTeamRunner` cron + framework conformance)

The platform runs two distinct "canary" loops:

1. **Per-agent red-team canary** — every 6 h (`ACP_CANARY_INTERVAL_HOURS=6`). Each registered agent gets a rotating subset of the 30-probe library run against it. Any new vulnerability fires `Q23` and lands on the Approvals page for triage. Runs on the production agent (read-only probes only).

2. **Framework conformance canary** (Phase 2G, v32) — every 6 h. The platform spins up a known-good test agent for each of the 8 supported frameworks (LangGraph / CrewAI / etc.) and runs a fixed conformance suite. Used to detect framework-version drift (e.g. LangGraph 0.4 → 0.5 broke a probe assumption).

Both are leader-locked via Redis (`acp:canary_scheduler:leader`) so multi-worker deploys don't run them N×.

### Cron / scheduler ticks (5 active schedulers)

Every scheduler runs in-process via `APScheduler`, leader-locked via Redis so a multi-worker deploy doesn't fire N× per tick:

| Scheduler | Interval | What it does | Started in |
|---|---|---|---|
| Rogue scanner | 30 s | Q's 10 detector classes against `agents` + `audit_log` + `incidents` + `cyber_risk_history` | v54.0 |
| Cyber risk recompute | 5 min | Recomputes `cyber_risk_score` for every running agent (8-signal blend) | v55.0 |
| Threat detection | 60 s | Rules engine emits `threat_detections` rows when ATLAS technique patterns hit | v55.1 |
| Morning digest | 8 h | `mythos_evolution_digest` + 8-h-window summary alert | v54.1 |
| Auto-evolve | 6 h | Genetic algorithm replays last 7 days of feedback against candidate genomes; gated by ≥5 new feedback rows AND ≥6 h since last run | v57.0 |
| Threat-intel fetch | 24 h | Pulls GitHub Security Advisories for AI ecosystem packages; off by default (`ACP_THREAT_INTEL_FETCH=1` opts in) | v58.3 |

To verify a scheduler is running: `docker logs acp-google 2>&1 | grep -E 'rogue scanner registered|interval='` should show the registration line + the most recent tick.

---

## Common gotchas (the non-obvious failures)

### agent_id consistency

Every audit row, every alert, every cost number is keyed by `agent_id`. The dashboard's `agents.id` is the canonical key (e.g. `agent_lending_loan_processing_disbursement_3aacaf`). The SDK on the agent's machine MUST report this id back on every audit row — not `agent_code` (`LEN-LOA-01`), not `agent_name` (`lending-loan-processing-disbursement`).

If you see "0 probe results" or "0 audit rows" for an agent that's clearly running: query `SELECT DISTINCT agent_id FROM audit_log WHERE created_at > NOW() - INTERVAL '1 hour'` and confirm the id matches `agents.id`. If not, the SDK heartbeat handshake didn't capture the dashboard-assigned id correctly.

### Onboarding name consistency

The agent's `name`, `agent_code`, `process_name`, and `bu` set at onboarding flow into the audit_log + sandbox + reports + DPIA + policies — all five surfaces compare strings. If they drift, you get silent matching failures. Best practice: pick once at onboarding, never edit. (We've seen `agent_code=LEN-LOA-01` work cleanly because the SDK echoed back `agents.id` directly — but the matching code has a fallback for legacy agents that didn't.)

### Local dev vs production

Local dev and tests run against in-memory SQLite. Production runs PostgreSQL (as of 2026-04-26 16:18 UTC: containerised `acp-postgres` on `vm-mirofish`, not Azure Managed). PG-only features (FK CASCADE, JSONB, advisory locks, INTERVAL syntax) are guarded with `if bind.dialect.name == "postgresql":` blocks in alembic migrations.

---

## Where to find more

- [Q for the Banking CISO](q-ciso-brief.md) — 4-page proof brief grounded in 2024–2026 attack patterns
- [Scope D audit](scope-d-audit.md) — verifier story for the 8-framework matrix
- [REPO_MAP.md](REPO_MAP.md) — annotated hierarchy of every file
- `acp-sdk/CHANGELOG.md` — SDK release notes per version
- `CLAUDE.md` (repo root) — operator runbook, infra state, cost model
