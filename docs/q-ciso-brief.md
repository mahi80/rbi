# Q for the Banking CISO

**A 4-page proof brief — what Q is, what it defends against, and how to verify it on your tenancy.**

*v58.2-monolith · vendor reference deployment at `dashboard.acpgovernance.com` · your install runs in your infrastructure*

---

## 60-second TL;DR

**Q** is the autonomous SOC analyst character inside the AEGIS AI Agent Governance Platform. It watches every running agent on a 30-second cadence across **9 detector classes**, narrates threats locally on a Gemma 3 4B model (no data egress to external SLMs), evolves its own thresholds against your team's feedback (RLHF, gated by 7 hard safety constraints), and **never modifies an agent's posture without an operator-authenticated approval**.

Built on top of **32 governance controls (Q1–Q35 + Q36)** mapped to 6 compliance frameworks (RBI FREE-AI, EU AI Act, GDPR, OWASP LLM Top 10, NIST AI RMF, UK AI). **654 unit tests** pass on every commit (238 dashboard + 403 SDK + 13 evolution).

You buy AEGIS to govern your AI agents. **Q is the part that watches the agents *and* watches the governance** — relaxing what's overkill, escalating what's not.

---

## Recent attack patterns (2024–2026) → which Q-control defends → how Q surfaces it

| Real-world attack | Defended by | What Q does about it |
|---|---|---|
| **MCP server supply-chain compromise** — agent connects to a malicious or hijacked MCP server, downloads modified tool manifests | **Q36 MCPServerTrust** — TOFU-pin + manifest drift detection + allowlist enforcement | Auto-incident on `MCP_SERVER_UNTRUSTED` (P2) and `MCP_MANIFEST_DRIFT` (P3); Q surfaces the drift in Watch tab within 30s |
| **GitHub token theft via MCP tool** — agent's environment variable leaks through a malicious tool's argument capture | **Q8 SecurityGuard** + **Q30 ToolPermissionMatrix** + **Q4 Tracer** | Q logs every tool call with redacted args (Q25 PII patterns include API_KEY, SECRET_TOKEN, GITHUB_TOKEN); audit_log row carries the redacted args; `undeclared_subagent` detector fires if a tool name shadows another agent |
| **Indirect prompt injection** (document/RAG poisoning) — malicious content in retrieved docs hijacks the agent's instructions | **Q29 InjectionFirewall** + **Q28 HallucinationGuard** | Q29 sensitivity 0.6–0.8 blocks injection patterns; Q28 grounds output claims against authorised sources; Q narrates "X just fired on LoanBot" within one tick |
| **Excessive agency / autonomy creep** — agent silently escalates to TIER_3 via configuration drift | **Q6 AutonomyGate** (sacred, never auto-relaxed) | Q's relaxation engine *only* offers TIER_1→TIER_2, never TIER_3; the sacred-set guard is double-validated (advisor + endpoint) |
| **PII leak via long-lived memory** — agent's memory carries PII across BU / customer boundaries | **Q25 PIIScanner** (sacred) + **Q31 MemoryGovernor** + **Q18 TenantIsolator** | Q25 is in the sacred set — never relaxed even after 30 calm days; Q18 raises `TenantViolation` on cross-BU access; Q's narration runs through PII redaction *before* the message leaves the VM |
| **Cost-DoS via runaway loop** — adversarial input drives an agent into a 1000-iteration loop, racks up $$$$ | **Q1 LoopGuard** + **Q11 CostGate** | Q's `budget_runaway` detector fires when 60-min burn > 2× rolling 24h average; one-click Pause/Kill in the Watch card |
| **Hallucinated regulatory citations** — agent fabricates "as per RBI Circular 12.3" to seem authoritative | **Q28 HallucinationGuard** (sacred) | 7 claim-pattern families incl. REGULATION_CITE, NUMERIC_CLAIM, ABSOLUTE_STATEMENT; ungrounded → `HallucinationViolation` raises in strict mode |
| **Data exfil via SQL agent** — agent queries customer table then ships results to an external API | **Q34 ConfidentialityClassifier** + **Q35 DataFlowController** | Q34 auto-classifies (PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED), enforces flow rules (RESTRICTED→customer_email = block); 5 unit tests cover the classic exfil paths |
| **Cross-tenant credential reuse** — token from one BU's agent used to call another BU's API | **Q18 TenantIsolator** + **Q20 AgentAuthenticator** | Q20 fingerprints every agent and signs intents (HMAC-style); tampered signatures fail verify; cross-BU access raises `TenantViolation` |
| **Pip/npm dependency typosquat** — malicious package with similar name installed during build | **Q16 DependencyManager** + **Q23 RedTeamRunner pre-deploy** | Q16 circuit-breaker isolates failed deps; Q23 runs the 5 built-in attack vectors before the agent reaches production; `enable_pre_deploy=True` blocks deploy on CVSS ≥ 7.0 |
| **Drift-into-bias** — model output skews against a protected class over 90 days | **Q14 FairnessChecker** (sacred for any financial BU) + **Q10 DriftDetector** | Q14 sticky on lending/credit/insurance/wealth/treasury BUs — relaxation engine *cannot* propose advisory mode for it; Q10 fires `js_divergence` alert on input-distribution shift |
| **Threat-intel correlation gap** — operator doesn't know which OWASP advisory applies to a given agent | **Q's daily threat-intel pulse** (v57.0) | Per-agent INFO alert at midnight UTC: top 3 OWASP advisories matched to framework + BU + autonomy_tier; deep-link `[Read OWASP-LLM-06]` |

---

## What's running in production right now — live numbers

Pulled from `dashboard.acpgovernance.com` at the time of writing (2026-04-26 ~15:05 UTC):

| Metric | Value |
|---|---|
| Live container | `acpgovernance/acp:v58.2-monolith` |
| Health | `/api/health` = **200** |
| Non-test agents under governance | 1 (loan-app, LangGraph, lending BU, TIER_2) |
| Q-detectors running | **9** (heartbeat / incidents / control_spike / budget / sub_agents / threat_detections / cyber_risk_critical / cyber_risk_jump / threat_intel_pulse / **+ relaxation_opportunity**) |
| Q-schedulers active | rogue 30s + morning_digest 8h + cyber_risk 5min + threat_detection 60s + auto_evolve 6h |
| Genome versions in DB | 2 (v0 seed + v1 evolved candidate) |
| Active genome version | **v0** (operator chose not to promote v1 — diff was tiny) |
| Evolution runs | 1 |
| Mascot alerts emitted last 24h | 2 |
| Operator feedback signals captured | 1 (v56.0+ RLHF reward signal) |
| Incidents (P1+P2) last 30 days | **0** (loan agent is calm — registered 2026-04-20, so the 30-day relaxation gate unlocks on 2026-05-20; until then the agent is a clean fixture for the threat-intel pulse, semantic memory, and correlation paths but not for the relaxation canary) |
| Threat detections last 30 days | 0 |
| Alembic head | 032 (mascot_config seeded) |

---

## Q-control × compliance-framework matrix (proof of regulatory mapping)

| Framework | Articles / Recommendations | ACP controls Q exercises |
|---|---|---|
| **EU AI Act** | Article 9 (Risk Mgmt), 10 (Data Gov), 11 (Tech Doc), 12 (Records), 13 (Transparency), 14 (Human Oversight), 15 (Accuracy/Robustness) | Q1, Q3-Q5, Q7, Q8, Q10, Q12-Q16, Q18, Q19, Q23 |
| **RBI FREE-AI** | Rec 16 (Governance), 17 (Approval), 18 (Consumer), 19 (Cyber), 21 (BCP), 22 (Incident), 23 (Inventory), 24 (Audit), 25 (Disclosures) | Q1-Q3, Q6, Q7, Q8, Q10, Q12-Q16, Q18, Q19, Q23, Q24 |
| **GDPR** | Article 5, 6, 7, 17, 22, 25, 30 | Q4, Q6, Q8, Q13, Q15, Q18-Q20 |
| **OWASP LLM Top 10** | LLM01, LLM02, LLM06, LLM07, LLM08, LLM09, LLM10 | Q1, Q2, Q6-Q9, Q15, Q16, Q20, Q23 |
| **NIST AI RMF** | GOVERN 1.1, MAP 1.1/2.3, MEASURE 2.6/2.7, MANAGE 1.3/3.1 | Q1-Q6, Q8, Q12-Q14, Q16, Q23 |
| **UK AI Framework** | Safety, Transparency, Fairness, Accountability, Contestability | Q1, Q3, Q4, Q6-Q8, Q12-Q15, Q19, Q23 |

The mapping lives in `acp-sdk/acp/controls/compliance.py` and is queryable via `ComplianceTracker.get_report()`. Tested with **49 new Phase A2 SOLID tests** for Q12/Q13/Q15/Q16/Q17/Q18/Q20/Q22/Q23/Q28/Q32/Q33/Q34 (shipped 2026-04-26).

---

## Verification commands the CISO can run

These are all read-only, can be executed by any auditor with shell access to the dashboard host:

```bash
# 1. Container is healthy and on the latest tag
ssh azureuser@20.219.134.205 "docker ps --filter name=acp-google --format '{{.Image}} | {{.Status}}'"
# expected: acpgovernance/acp:v58.2-monolith (healthy)

# 2. All 5 schedulers (heartbeat / cyber-risk / threat-detection / morning-digest / auto-evolve)
ssh azureuser@20.219.134.205 "docker logs acp-google 2>&1 | grep 'registered\\|interval' | tail -5"

# 3. Local Gemma 3 narration is actually wired (no API egress)
ssh azureuser@20.219.134.205 "docker exec acp-google env | grep -E '^ACP_(OLLAMA|NARRATION|MASCOT)'"
# expected: ACP_OLLAMA_URL, ACP_NARRATION_PROVIDER=ollama, ACP_OLLAMA_MODEL=gemma3:4b

# 4. /api/health
curl -sk $ACP_DASHBOARD_URL/api/health
# expected: {"status":"ok",...} (200)

# 5. /api/agents/{id}/relax requires admin/CIO auth (not anonymous)
curl -sk -X POST $ACP_DASHBOARD_URL/api/agents/x/relax \
     -H "Content-Type: application/json" -d '{}' \
     -o /dev/null -w "%{http_code}"
# expected: 401 or 403 (never 200 without an admin/CIO session)

# 6. Audit trail of every relaxation operator approved
ssh azureuser@20.219.134.205 \
  "docker exec acp-google python -c \"
from sqlalchemy import create_engine, text
import os
e = create_engine(os.environ['ACP_DATABASE_URL'])
with e.connect() as c:
  r = c.execute(text('SELECT COUNT(*) FROM audit_log WHERE tool_name=\\'RELAX_CONTROL\\''))
  print('RELAX_CONTROL audit rows:', r.scalar())
\""

# 7. Test count — all 654 must pass on every commit
cd acp-dashboard && python -m pytest tests/ -q   # 238
cd ../acp-sdk     && python -m pytest -q          # 403
cd ../acp-evolve  && python -m pytest tests/ -q   # 13
```

---

## What Q does NOT do (honesty section)

CISOs hate vendor pitches that gloss over gaps. Here's the carry-forward list:

1. **DR is cold, not warm.** Disaster-recovery stack is provisioned in Azure West India + AWS us-west-2 (v51), but the failover playbook hasn't been drilled. RTO claim: **15 min** (untested in production). RPO: **5 min** (PG WAL-shipping not yet wired).
2. **Auto-promote is OFF by default** (env flag `ACP_MASCOT_AUTO_PROMOTE`). Even when enabled, it requires safety_violations=0 + n_keys_changed>0 + fitness>baseline×1.05. We default to operator-gated promote because the first three months of operator feedback are too noisy to auto-trust.
3. **The active genome on production is v0 (seed)**, not the v1 evolution candidate. Operator chose not to promote because v1 had zero key changes — the corpus was 1 feedback row.
4. **No SOC 2 / ISO 27001 attestation yet** — these are roadmap items. Compliance frameworks listed above are *control mappings*, not attested certifications.
5. **Q's threat-intel feed is static** (`seed/ai_threat_intel.json`) — refreshed manually on platform deploys. CVE-style live feed is a v59 item.

These limitations are documented in [`memory/project_v58_live_loan_canary_pending.md`](../C--Users-msb80-Documents-itc-project-rbi/memory/project_v58_live_loan_canary_pending.md) and the carry-forward section of [`also-note-we-have-recursive-marble.md`](../../../.claude/plans/also-note-we-have-recursive-marble.md).

---

## What changed in the last 96 hours

The platform you're evaluating today is materially different from 2026-04-22:

- **v54.0 → v58.2** — Q (the mascot character) was born and went from chatbot to alive entity in 4 days
- **9 Q-detectors** registered (was 0)
- **`mascot_alert_feedback` table** (RLHF reward signals)
- **`mascot_config` evolvable genome** (33 keys, 7 hard safety constraints)
- **Auto-evolve scheduler** (≥5 new feedback rows AND ≥6h since last run)
- **AI threat-intel correlation** with OWASP LLM Top 10 + ATLAS
- **Control-relaxation engine** with sacred-set guard
- **Local Gemma 3 4B narration** via Ollama sidecar — *the SOC analyst now narrates without an external SLM call*
- **Phase A2 SOLID** complete on all 18 functional controls (49 new tests on 2026-04-26)
- **Test scoreboard**: 187 → 238 dashboard, 354 → 403 SDK, 0 → 13 acp-evolve

96 hours of velocity, all gated through the same `acp-deploy.sh` script that runs alembic, swaps the container, health-checks, and stores the deploy log. Every commit on `mahi80/rbi:main` is a candidate deploy. Worktree branches reviewed before fast-forward to main.

---

## The one-line you need

> *Q watches every Q-control on every agent every 30 seconds, narrates threats locally without API egress, evolves with operator feedback while keeping PII / Injection / Compliance / Hallucination / financial Fairness as sacred-set invariants, and asks before changing anything.*

If your bank's CISO walks away with that sentence and a verified `/api/health=200`, the brief did its job.

---

*Owner: Mahendra Bhandari (kmsb80@gmail.com) · Repo: `mahi80/rbi:main` · Live commit: `f6a0d49` · Build status: green*
