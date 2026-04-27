# ACP Governance Platform — RBI FREE-AI Conformance Report

**Source document**: RBI _Framework for Responsible and Ethical Enablement of Artificial Intelligence (FREE-AI)_, Report of the Committee, August 2025 (103 pp, 26 Recommendations).

**ACP version covered**: `acpgovernance/acp:v59.5.3-monolith`. The vendor reference deployment runs at `$ACP_DASHBOARD_URL`; your install runs in **your** infrastructure (on-prem, your cloud account, or air-gapped).

**Test baseline**: 371 pytest passing across `acp-dashboard` (28 cyber-threat-impact + 45 q-onboarding-advisor + 298 baseline), 403 pytest in `acp-sdk`, 13 pytest in `acp-evolve`.

**Scope clarification**: of the 26 RBI Recommendations, **13 are Regulator / Government / Industry-Body responsibilities** (Recs 1-9, 11-13, 26) — these sit upstream of any RE-facing platform and ACP cannot implement them by design. ACP covers the **13 RE-facing recommendations** (Recs 10, 14-25) end-to-end. This report maps each.

> **Configure your endpoint before running the verification commands below.** ACP is installed in YOUR infrastructure — every `curl` example reads the dashboard URL from `$ACP_DASHBOARD_URL`. Set it once for your install:
>
> ```bash
> export ACP_DASHBOARD_URL="http://localhost:3000"                          # on-prem / Docker Compose
> export ACP_DASHBOARD_URL="https://acp.<your-bank>.com"                    # production behind a reverse proxy
> export ACP_DASHBOARD_URL="https://<app>.<region>.azurecontainerapps.io"   # Azure Container Apps
> export ACP_DASHBOARD_URL="https://<id>.<region>.awsapprunner.com"         # AWS App Runner
> export ACP_DASHBOARD_URL="https://<svc>-<hash>-<region>.a.run.app"        # GCP Cloud Run
> export K="<your X-API-Key>"                                                # generated at install time
> ```
>
> The only URL that stays centralised is `https://license.acpgovernance.com` (read by `ACP_LICENSE_SERVER` env, used by every install for license validation; can be air-gapped via offline-license file if outbound HTTPS is blocked).

---

## Summary scoreboard

| RE-facing Rec | What RBI requires | ACP coverage | Status |
|---|---|---|---|
| **10** | Capacity building within REs | Q chat operator_question intent + `/guide` page + per-field help tooltips on `/onboard` | ✅ COVERED |
| **14** | Board-approved AI policy | `AIPolicyModel` + `/ai-policy` page + **v59.1 NO_POLICY_EXISTS hard-block** at onboarding | ✅ COVERED |
| **15** | Data lifecycle governance (DPDP) | Q8 + Q25 + Q31 + Q34 + Q35 + onboarding rules R006/R008/R010 | ✅ COVERED |
| **16** | AI system governance framework | Q3 + Q6 + Q9 + Q10 + Q15 + Q17 + onboarding rule R001 | ✅ COVERED |
| **17** | Product approval process | AEGIS scanner on onboarding + Q23 pre-deploy red team + onboarding rule R009 | ✅ COVERED |
| **18** | Consumer protection | Q14 + Q15 + Q19 + Q34 + `GrievanceModel` + `/grievances` page | ✅ COVERED |
| **19** | Cybersecurity measures | Q8 + Q23 + Q29 + Q36 + VulnOps + threat intel + **v59.4/v59.5 Threat-Impact Detector** | ✅ COVERED |
| **20** | Red teaming | Q23 (OWASP LLM Top 10) + `RedTeamRunModel` + sandbox cron | ✅ COVERED |
| **21** | Business continuity plan | Q21 DR + `BCPDrillModel` + DR scripts (`dr-activate.sh`, `dr-backup.sh`, `dr-sync-image.sh`) + DR storage `acpdrbackups31845` provisioned | ⚠️ PARTIAL — storage provisioned but cron/wire-up pending v59.6 |
| **22** | AI incident reporting | Q27 + `IncidentModel` + `/api/incidents` + `/incidents` page + multi-signal correlator (v58.3) | ✅ COVERED |
| **23** | AI inventory within REs | **`/ai-registry` page** (EU AI Act Art 13 + RBI Rec 16 explicit) + Model Card drilldown + export | ✅ COVERED |
| **24** | AI audit framework | Q4 tracing (every LLM call) + Q13 compliance + `audit_log` + `THREAT_IMPACT_*` audit chain + `Q_ONBOARDING_ADVICE` rows | ✅ COVERED |
| **25** | Disclosures by REs | Q32 ProvenanceTracker + onboarding rule R007 + `DpiaReportModel` + `/reports` + `/ai-registry` export | ✅ COVERED |

**12 of 13 fully covered, 1 partial (DR wire-up pending).** Recs 1-9, 11-13, 26 are out of scope (regulator/industry responsibilities).

---

## Detailed rec-by-rec mapping

### Rec 14 — Board-Approved AI Policy

> *RBI: "REs should establish a board-approved AI policy which covers key areas such as governance structure, accountability, risk appetite, operational safeguards, auditability, consumer protection measures, AI disclosures, model life cycle framework, and liability framework."*

**ACP implementation**:
- `AIPolicyModel` table ([db.py:1374](acp-dashboard/db.py#L1374)) persists one row per (BU, version) so supersession history is preserved for auditors.
- `/ai-policy` frontend page ([AIPolicy.tsx](acp-dashboard/frontend/src/pages/AIPolicy.tsx)) — board uses this to draft/approve/version policies.
- **v59.1 NO_POLICY_EXISTS hard-block** ([app.py:4860-4880](acp-dashboard/app.py#L4860)) — Q's onboarding advisor refuses agent registration when `AIPolicyModel.count() == 0`. Operator can't bypass; the BLOCK card has a "Go to /ai-policy →" CTA.
- Onboarding rule R004 NO_FRAMEWORK ([q_onboarding_advisor.py:r004](acp-dashboard/q_onboarding_advisor.py)) — agent must reference at least one compliance framework (`rbi_free_ai`, `eu_ai_act`, etc.) so audits trace back to the policy.

**Tests**:
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r004_no_framework_warns_with_rbi_for_financial`, `test_r004_with_framework_clean`

**Live verify**:
```bash
# 1. Confirm at least one board-approved AI policy exists
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/ai-policies | jq '.policies | length'

# 2. Confirm onboarding hard-blocks if zero policies (returns NO_POLICY_EXISTS)
curl -sk -X POST $ACP_DASHBOARD_URL/api/ai/q/onboarding-advice \
  -H "Content-Type: application/json" \
  -d '{"snapshot":{"bu":"lending"}}' | jq '.advice[] | select(.code | startswith("NO_POLICY"))'
```

---

### Rec 15 — Data Lifecycle Governance

> *RBI: "REs must establish robust data governance frameworks, including internal controls and policies for data collection, access, usage, retention, and deletion for AI systems. These frameworks should ensure compliance with the applicable legislations, such as the DPDP Act, throughout the data life cycle."*

**ACP implementation** (composite of 5 controls + 3 onboarding rules):
- **Q8 DataSecurity** — runtime PII scan on every tool input/output; blocks credential injection.
- **Q25 PIIScanner** — regex+entropy classifier for PAN, Aadhaar, account numbers, email, phone.
- **Q31 MemoryGovernance** — `block` / `redact` / `allow` modes for storing PII in agent memory; default `redact` on financial BUs (`allow` is hard-blocked).
- **Q34 Confidentiality** — default classification level (PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED) per agent.
- **Q35 DataFlow** — cross-BU consent enforcement.
- Onboarding rule **R006 PII_ALLOW_FIN** (BLOCK) — refuses `memory_pii_mode='allow'` on financial BUs (DPDPA §8(3) violation).
- Onboarding rule **R008 NO_CROSSBU_CONSENT** (WARN) — flags `cross_bu_consent=false` on financial BUs.
- Onboarding rule **R010 LONG_RETENTION_PII** (INFO) — flags `memory_retention_days > 90` on financial BUs (DPDPA + GDPR Art 5(1)(e)).

**Tests**:
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r006_pii_allow_financial_blocks`, `test_r008_financial_no_consent_warns`, `test_r010_financial_long_retention_info`

**Live verify**:
```bash
curl -sk -X POST $ACP_DASHBOARD_URL/api/ai/q/onboarding-advice \
  -H "Content-Type: application/json" \
  -d '{"snapshot":{"bu":"lending","memory_pii_mode":"allow","memory_retention_days":365,"cross_bu_consent":false}}' \
  | jq '.advice'
# Expected: PII_ALLOW_FIN BLOCK + NO_CROSSBU_CONSENT WARN + LONG_RETENTION_PII INFO
```

---

### Rec 16 — AI System Governance Framework

> *RBI: "REs must implement robust model governance mechanisms covering the entire AI model lifecycle, including model design, development, deployment, and decommissioning. Model documentation, validation, and ongoing monitoring, including mechanisms to detect and address model drift and degradation, should be carried out to ensure safe usage. REs should also put in place strong governance before deploying autonomous AI systems that are capable of acting independently in financial decision-making."*

**ACP implementation**:
- **Q3 Versioning** — prompt registry, shadow deploy, rollback (full lifecycle).
- **Q6 AutonomyGate** — TIER_1 (read-only) / TIER_2 (supervised) / TIER_3 (autonomous) with approval gates per tier. Onboarding rule **R001 FIN_TIER3** BLOCKs TIER_3 on financial BUs (forces human oversight).
- **Q9 Determinism** — rules engine for safety-critical decisions; LLM only for analytics.
- **Q10 DriftMonitor** — model-mismatch + output distribution monitoring; writes `DriftSnapshotModel` rows; alert when KL-divergence exceeds threshold.
- **Q15 Explainability** — decision rationale + counterfactuals per call.
- **Q17 ExperimentAB** — shadow-mode rollout, experiment tracking.
- Decommissioning: agent `status='decommissioned'` blocks runtime + retains history for audit.

**Tests**:
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r001_financial_tier3_blocks`, `test_r001_non_financial_tier3_allowed`
- [test_threat_detection.py](acp-dashboard/tests/test_threat_detection.py) — drift + tool-call abuse coverage

**Live verify**:
```bash
# Per-control visibility for an agent
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/agents/{agent_id}/runtime-monitor | jq '.controls'
# Or visit /governance-map for live cross-agent view of all 33 controls
```

---

### Rec 17 — Product Approval Process

> *RBI: "REs should ensure that all AI-enabled products and solutions are brought within the scope of the institutional product approval framework, and that AI-specific risk evaluations are included in the product approval frameworks."*

**ACP implementation**:
- Onboarding flow at `/onboard` IS the product approval workflow. Every agent goes through it.
- **AEGIS Vuln Scanner** runs immediately on `POST /api/onboarding` ([app.py:4900-4960](acp-dashboard/app.py#L4900)) — detects framework, dependencies, CVEs.
- **Q23 RedTeam** — pre-deploy OWASP LLM Top 10 attack suite (prompt injection, jailbreak, data exfil, SQL injection, credential theft).
- Onboarding rule **R009 CRIT_NO_REDTEAM** (WARN) — flags CRITICAL/SUPER_CRITICAL criticality without `pre_deploy_red_team=true`.
- Approval workflow: `OnboardingRequestModel` rows transition `PENDING_BU_REVIEW → BU_APPROVED → CIO_APPROVED → DEPLOYED` with audit at each step (`OnboardingAuditTrailModel`).
- **v59.0 Q's onboarding advisor** runs 10 deterministic rules during the approval process (rate-limited, dedup'd, audit-logged on BLOCK).

**Tests**:
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r009_critical_no_redteam_warns`, `test_analyze_form_severity_sort_blocks_first`

**Live verify**:
```bash
# Open $ACP_DASHBOARD_URL/onboard in browser, fill the form, observe Q's
# right-rail advice cards firing in real time as you change fields. AEGIS Vuln Scanner
# runs on submit; CIO/BU-Head approves via /onboarding-approvals page.
```

---

### Rec 18 — Consumer Protection

> *RBI: "REs should establish a board-approved consumer protection framework that prioritises transparency, fairness, and accessible recourse mechanisms for customers."*

**ACP implementation**:
- **Q14 Fairness** — bias detection + 4/5ths-rule disparate-impact monitoring; per-agent fairness score.
- **Q15 Explainability** — decision rationale + counterfactuals exposed per call.
- **Q19 UserConsent** — consent capture, purpose-limitation enforcement.
- **Q34 Confidentiality** — output classification so consumer-facing responses can't leak internal data.
- `GrievanceModel` ([db.py](acp-dashboard/db.py)) + `/grievances` frontend page for recourse tracking.
- Onboarding rule **R001 FIN_TIER3** BLOCKs TIER_3 (autonomous) on financial BUs — operator confirmation per consumer-affecting action.

**Tests**:
- Q14 fairness coverage in pytest (`test_threat_detection.py` + dedicated fairness tests).
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r001_financial_tier3_blocks`

**Live verify**:
```bash
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/grievances | jq
# Or visit /grievances + /agents/{id}/monitor for live Q14 fairness scores per agent
```

---

### Rec 19 — Cybersecurity Measures

> *RBI: "REs must identify potential security risks on account of their use of AI and strengthen their cybersecurity ecosystems (hardware, software, processes) to address them. REs may also make use of AI tools to strengthen cybersecurity, including dynamic threat detection and response mechanisms."*

**ACP implementation** (the broadest coverage area):
- **Q8 DataSecurity** — credential injection prevention, PII detection.
- **Q23 RedTeam** — OWASP LLM Top 10 attack suite (pre-deploy + scheduled).
- **Q29 InjectionFirewall** — runtime prompt-injection detection (composite with Lakera-class detection).
- **Q36 MCPServerTrust** — TOFU pinning of MCP server fingerprints + drift detection (auto-incident on drift).
- **VulnOps** ([cyber_risk.py](acp-dashboard/cyber_risk.py) + alembic 010 + `/api/vulnops/*` + `/vulnops` page) — continuous vulnerability scanning of agent dependencies, typosquat detection, auto-quarantine.
- **Live threat intel ingestion** (v58.3) — daily fetch from GitHub Security Advisories ([mascot_threat_intel_fetcher.py](acp-dashboard/mascot_threat_intel_fetcher.py)).
- **v59.4 Threat-Impact Detector** ([cyber_threat_impact.py](acp-dashboard/cyber_threat_impact.py)) — hourly cross-reference of every non-test agent against the 16-advisory threat library; deduped HIGH/CRITICAL `MascotAlert` per impact + `THREAT_IMPACT_DETECTED` audit row.
- **v59.5 Auto-pause** — opt-in via `ACP_THREAT_AUTO_PAUSE=1`; on CRITICAL match, sets `agent.paused_at` + `THREAT_IMPACT_AUTO_PAUSE` audit; heartbeat returns 423 Locked so SDK stops calling LLM.
- **v59.5.3** dedup-pause regression fix — pause fires even when alert deduped (flag-flip-mid-cycle scenario).

**Tests** (broadest test coverage):
- [test_cyber_threat_impact.py](acp-dashboard/tests/test_cyber_threat_impact.py) — 28 cases covering matcher (framework + MCP), dedup window, severity ladder, env flags, pause/unpause idempotency, dedup-pause regression.
- [test_threat_detection.py](acp-dashboard/tests/test_threat_detection.py) — rogue detector + tool-call abuse + MCP dedup + PII redaction in titles + prune.
- [test_mascot_control_advisor.py](acp-dashboard/tests/test_mascot_control_advisor.py) — sacred-set guard.

**Live verify**:
```bash
# 1. List the threat library Q monitors
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/cyber-risk/threat-intel | jq '.advisories[0:3]'

# 2. Trigger an immediate impact scan
curl -sk -X POST -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/cyber-risk/threat-impact-scan | jq

# 3. Inspect Prometheus metrics
curl -sk $ACP_DASHBOARD_URL/metrics | grep -E "acp_threat_impact|acp_agents_paused"

# 4. Visit /cyber-risk/threat-intel + /vulnops + /cyber-risk/attack-surface for the operator UIs
```

---

### Rec 20 — Red Teaming

> *RBI: "REs should establish structured red teaming processes that span the entire AI lifecycle. The frequency and intensity of red teaming should be proportionate to the assessed risk level... Trigger-based red teaming should also be considered."*

**ACP implementation**:
- **Q23 RedTeam** ([_RedTeamControl](acp-sdk/acp/controls)) — pre-deploy OWASP LLM Top 10 attack suite.
- `RedTeamRunModel` + `RedTeamRunReport` — every red-team run persisted with verdict + findings.
- Sandbox cron — periodic red-team replays per agent risk tier (HIGH/CRITICAL get more frequent runs).
- Trigger-based: incident → red-team rerun via `/api/agents/{id}/run-sandbox-tests`.
- Onboarding rule **R009 CRIT_NO_REDTEAM** enforces at registration.

**Tests**:
- pytest covering Q23 + `SandboxTestRunModel` flow.
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r009_critical_no_redteam_warns`

**Live verify**:
```bash
curl -sk -X POST -H "X-API-Key: $K" \
  $ACP_DASHBOARD_URL/api/agents/{agent_id}/run-sandbox-tests | jq
curl -sk -H "X-API-Key: $K" \
  $ACP_DASHBOARD_URL/api/agents/{agent_id}/sandbox-runs | jq
```

---

### Rec 21 — Business Continuity Plan for AI Systems

> *RBI: "REs must augment their existing BCP frameworks to include both traditional system failures as well as AI model-specific performance degradation. REs should establish fallback mechanisms and periodically test the fallback workflows and AI model resilience through BCP drills."*

**ACP implementation** — partial coverage; full DR wire-up is the v59.6 work item:
- **Q21 DisasterRecovery** — checkpoints, failover, RTO/RPO tracking per agent.
- `BCPDrillModel` — drill records (date, scope, outcome).
- DR scripts in repo ([scripts/dr-activate.sh](scripts/dr-activate.sh), [scripts/dr-backup.sh](scripts/dr-backup.sh), [scripts/dr-sync-image.sh](scripts/dr-sync-image.sh)) — written + reviewed.
- DR Azure subscription provisioned (sub `4fe20df0...`, tenant `msb80live`, RG `AEGIS`, region `westindia`) with cold standby posture.
- DR storage account `acpdrbackups31845` (Standard_LRS Hot) provisioned 2026-04-27 in AEGIS RG with `pg-dumps` + `prod-images` containers.
- AI-specific failure detection: Q10 Drift + Q22 SLA cross-trigger fallback workflows.

**⚠️ Gaps (v59.6)**:
- `DR_STORAGE` env not yet wired to `vm-mirofish` → no nightly pg_dump runs yet.
- `dr-sync-image.sh` not invoked post-deploy → DR won't have v59.5.3 image.
- DR drill never run → RTO claim untested.
- Documented in `~/.claude/plans/jaunty-yawning-whistle.md` carry-forward list.

**Tests**:
- pytest covering Q21 + checkpoint integrity tests.

**Live verify**:
```bash
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/bcp-drills | jq
# Manual DR activation: ssh azureuser@<DR-VM-IP> "sudo /opt/acp/dr-activate.sh"
```

---

### Rec 22 — AI Incident Reporting

> *RBI: "Financial sector regulators should establish a dedicated AI incident reporting framework for REs and FinTechs and encourage timely detection and reporting of AI-related incidents."*

**ACP implementation**:
- **Q27 IncidentEscalation** + `IncidentModel` — every incident has severity, agent_id, signal, evidence, remediation_status.
- `/api/incidents` (GET/POST) + `/incidents` page ([IncidentDashboard.tsx](acp-dashboard/frontend/src/pages/IncidentDashboard.tsx)).
- **10 detector classes** auto-open incidents (rogue, drift, fairness, cost overrun, latency, MCP drift, threat-intel-pulse, multi-signal correlation, threat-impact, semantic-recall).
- **v58.3 Multi-signal correlator** ([mascot_correlator.py](acp-dashboard/mascot_correlator.py)) — surfaces compound incidents (5 patterns, 10th detector class).
- **v59.0+ Q_ONBOARDING_ADVICE audit chain** — every BLOCK / dismissed-BLOCK during onboarding traceable.
- **v59.4+ THREAT_IMPACT_DETECTED + AUTO_PAUSE + UNPAUSE** audit chain — full regulator-readable trail of detection → action → release.
- **IR Playbook** templates ([PlaybookTemplateModel](acp-dashboard/db.py)) — standard remediation runbooks attachable to incidents.

**Tests**:
- [test_cyber_threat_impact.py](acp-dashboard/tests/test_cyber_threat_impact.py) — `test_scan_writes_alert_on_match` + AUTO_PAUSE audit row checks.
- [test_threat_detection.py](acp-dashboard/tests/test_threat_detection.py) — rogue/drift/MCP coverage.
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — onboarding audit dismissals.

**Live verify**:
```bash
# List incidents (with filter examples)
curl -sk -H "X-API-Key: $K" "$ACP_DASHBOARD_URL/api/incidents?severity=HIGH&status=open" | jq

# Inspect the audit chain for a specific agent
ssh azureuser@20.219.134.205 "sudo docker exec acp-postgres psql -U acpadmin -d acp -c \"
  SELECT tool_name, allowed, reason, created_at FROM audit_log
  WHERE agent_id='\$AGENT' ORDER BY created_at DESC LIMIT 20;\""
```

---

### Rec 23 — AI Inventory within REs

> *RBI: "REs should maintain a comprehensive, internal AI inventory that includes all models, use cases, target groups, dependencies, risks and grievances, updated at least half-yearly, and it must be made available for supervisory inspections and audits."*

**ACP implementation** — exact match for this requirement:
- **`/ai-registry` page** ([AIRegistry.tsx](acp-dashboard/frontend/src/pages/AIRegistry.tsx)) — explicit citation in the page header: *"EU AI Act Article 13 — Technical documentation of all AI systems. RBI Rec 16 — AI Register"*.
- Columns surfaced: agent_code, BU, framework, EU AI Act risk tier (Unacceptable / High / Limited / Minimal), autonomy tier, active controls count, registration date.
- **Model Card drilldown** per agent — governance config + policy linkage + audit trail.
- Half-yearly currency: every onboarding/relaxation/incident updates the record live (no stale snapshots).
- **Available for inspections**: `/api/agents` returns the full registry as JSON; `/ai-registry` exports as CSV/PDF.
- Dependencies: `OnboardingRequestModel.vuln_report_json` + scanner output.
- Risks: linked from `IncidentModel` and `MascotAlertModel` per agent.
- Grievances: linked from `GrievanceModel` per agent.

**Tests**:
- pytest covering AgentModel + onboarding flow.

**Live verify**:
```bash
# Export the full AI inventory
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/agents | jq '.agents[] |
  {id, agent_code, name, bu, framework, autonomy_tier, risk, status, created_at}'

# Visit /ai-registry to see the regulator-facing UI
```

---

### Rec 24 — AI Audit Framework

> *RBI: "REs should implement a comprehensive, risk-based, calibrated AI audit framework, aligned with a board-approved AI risk categorisation, to ensure responsible adoption across the AI lifecycle, covering data inputs, model and algorithm, and the decision outputs."*

**ACP implementation**:
- **Q4 Tracing** — every LLM call has a trace ID, deterministic replay via `TraceSpanModel`.
- **Q13 Compliance** — framework mapping + audit-ready evidence export.
- **`audit_log` table** — every operator action, every Q decision, every tool call. Columns: actor, role, tool_name, allowed, reason, query_text, response_summary, args_json, cost_usd, tokens, span_type, framework, duration_ms.
- **Onboarding audit rows** (v59.0): `Q_ONBOARDING_ADVICE` written on BLOCK fire or dismissed-BLOCK with operator rationale (compliance gap closed in v59.2).
- **Threat-impact audit chain** (v59.4 → v59.5): `THREAT_IMPACT_DETECTED` → `THREAT_IMPACT_AUTO_PAUSE` → `THREAT_IMPACT_UNPAUSE` rows.
- **Risk-based calibration**: onboarding rule **R002 TXN_LOW** flags transaction-class processes that can't be LOW (audit cadence flips from annual → semi-annual at MEDIUM per Rec 24 wording).
- **Internal vs third-party audit**: ACP exposes `audit_log` via `/api/audit/export` for both first-party and external auditor access (read-only DSN, 5s statement timeout).
- **Biennial review**: `ReportLogModel` tracks audit framework versions and review dates.

**Tests**:
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r002_low_risk_transaction_class_warns`, audit-row write tests.
- [test_cyber_threat_impact.py](acp-dashboard/tests/test_cyber_threat_impact.py) — `test_scan_writes_alert_on_match` (audit row asserted).

**Live verify**:
```bash
# Audit chain for a specific agent (last 30 days)
ssh azureuser@20.219.134.205 "sudo docker exec acp-postgres psql -U acpadmin -d acp -c \"
  SELECT created_at, tool_name, allowed, reason FROM audit_log
  WHERE agent_id='\$AGENT' AND created_at > NOW() - INTERVAL '30 days'
  ORDER BY created_at DESC;\""
```

---

### Rec 25 — Disclosures by REs

> *RBI: "REs should include AI-related disclosures in their annual reports and websites. Regulators should specify an AI-specific disclosure framework to ensure consistency and adequacy of information across institutions."*

**ACP implementation**:
- **Q32 ProvenanceTracker** — embeds AI provenance markers in all outputs (EU AI Act Article 50 compliance).
- Onboarding rule **R007 EU_NO_WATERMARK** (WARN) — flags `eu_ai_act` framework selected without `provenance_watermark=true`.
- `DpiaReportModel` — Data Protection Impact Assessment reports for high-risk systems.
- **`/reports` page** — generate + export disclosure-ready reports for annual report inclusion.
- **`/ai-registry` export** (CSV/PDF) — register publishable to the bank's website.
- **`ReportLogModel`** — every regulator-facing report logged for audit.

**Tests**:
- [test_q_onboarding_advisor.py](acp-dashboard/tests/test_q_onboarding_advisor.py) — `test_r007_eu_act_without_watermark_warns`

**Live verify**:
```bash
curl -sk -H "X-API-Key: $K" $ACP_DASHBOARD_URL/api/reports | jq
# Visit /reports + /ai-registry for the operator export UIs
```

---

### Rec 10 — Capacity Building within REs

> *RBI: "REs should develop AI-related capacity and governance competencies for the Board and C-suite, as well as structured and continuous training, upskilling, and reskilling programs across the broader workforce who use AI."*

**ACP implementation**:
- **Q chat** ([ai_assistant.py](acp-dashboard/ai_assistant.py)) — operator_question intent answers any Q-control question with the bundled ai_guide.md (47 KB, covers all 33 controls + VulnOps + AI Registry + Incident Management + DLP). Backed by Groq cloud (~2 s) with local Ollama/Gemma fallback.
- **`/guide` page** — interactive 25-page operator guide with examples + workflows.
- **Onboarding wizard** — per-field help tooltips on every governance setting (`HELP` map in [OnboardAgent.tsx](acp-dashboard/frontend/src/pages/OnboardAgent.tsx)).
- **Q's Skynet onboarding advisor** (v59.0+) — real-time guidance during agent registration so new operators learn governance principles by doing.
- **CISO talking points** in ai_guide.md (v58.8) — Q can answer board-level questions about RBI FREE-AI conformance, MITRE ATLAS coverage, and adversarial AI threats.
- **Test scoreboard**: 371 pytest passing — board can see test coverage as a competency proxy.

**Tests**:
- 5 named topics from operator interview (VulnOps, AI System Registry, Incident Management, DLP, Q36) all verified via Q chat in <15 s. Verification ledger in `README.md` (top of competitive section).

**Live verify**:
```bash
# Q answers any operator question
curl -sk -X POST -H "Content-Type: application/json" \
  $ACP_DASHBOARD_URL/ai/ask \
  -d '{"text":"Explain Q36 MCPServerTrust and how I use it"}' | jq -r '.answer'

# Or visit /guide for the full interactive guide
```

---

## Aggregate test scoreboard (Rec 24 audit evidence)

| Suite | Pass count | What it covers |
|---|---|---|
| `acp-dashboard/tests/test_cyber_threat_impact.py` | 28 | Rec 19 + 22 (matcher, dedup, pause/unpause, audit chain) |
| `acp-dashboard/tests/test_q_onboarding_advisor.py` | 45 | Rec 14, 15, 16, 17, 18, 25 (10 onboarding rules + dispatcher) |
| `acp-dashboard/tests/test_mascot_control_advisor.py` | 19+ | Rec 16, 24 (sacred-set guard + relaxation engine + audit reversibility) |
| `acp-dashboard/tests/test_threat_detection.py` | broad | Rec 19, 22 (rogue + drift + MCP + tool-call abuse + PII redaction) |
| `acp-dashboard/tests/test_mascot_memory.py` | broad | Rec 24 (semantic recall over past alerts → audit context) |
| **Total `acp-dashboard`** | **371** | All 13 RE-facing recs |
| `acp-sdk` pytest | 403 | Q1-Q35 control unit tests (the SDK that govern() pulls from) |
| `acp-evolve` pytest | 13 | Q5/Q6 evolution + auto-promote (Rec 16 lifecycle) |
| **Cross-framework end-to-end** | 8 frameworks | LangGraph, Azure Agent, Bedrock, Databricks, Copilot, MCP, CrewAI, OpenAI — all govern() integrations verified by `scripts/verify_acp_integration.py` (Scope D verifier; CI gate in `.github/workflows/acp-verifier.yml`) |

---

## Live demonstration pack — what to show a regulator in 5 minutes

1. **Open `/ai-registry`** → "this is our complete AI inventory per Rec 23. Here are all our running agents with EU AI Act risk tiers, autonomy tiers, registered dates, and active control counts. Click any to see the Model Card."

2. **Open `/onboard`** → start filling the form for a new agent. Watch Q's right-rail surface real-time advice cards (per Rec 16 + 17). "Q is the autonomous SOC analyst — every advice is rule-based, deterministic, audit-logged."

3. **Open `/cyber-risk/threat-intel`** → "this is our curated CVE library covering OWASP LLM Top 10, MCP supply-chain advisories (LiteLLM, GPT-Researcher), and live-fetched GitHub Security Advisories. Each entry is mapped to the Q-control that mitigates it (Rec 19 + 22)."

4. **Run `curl -X POST .../api/cyber-risk/threat-impact-scan`** → "Q correlates every running agent against this library hourly. On CRITICAL match, the agent is auto-paused (if the operator opted in) and the SDK stops calling the LLM until an admin reviews and unpauses with a documented rationale (Rec 22 audit trail)."

5. **Open `/agents/{id}/monitor`** → "per-agent runtime view: every LLM call traced, every control verdict logged, full audit reproducibility (Rec 24). The pause banner here would show if this agent had been auto-paused."

6. **Hit `/metrics`** → "Prometheus scrape — `acp_threat_impact_*` series feed our SOC dashboards (Rec 19 + 22)."

7. **Show `audit_log` query** → "every governance event in this table. Q's onboarding warnings, dismissals, threat detections, auto-pauses, unpauses, control toggles, framework matches — all there with operator email and timestamp (Rec 24 + 25)."

---

## Out-of-scope recommendations (acknowledged, not ACP's responsibility)

| Rec | Why out of scope |
|---|---|
| 1 | Financial Sector Data Infrastructure — RBI/Government to build (DPI integration with AI Kosh) |
| 2 | AI Innovation Sandbox — RBI/MeitY/FSRs to set up |
| 3 | Incentives & Funding — RBI/Government policy |
| 4 | Indigenous Financial AI Models — RBI/SROs/Industry to build |
| 5 | Integrating AI with DPI — Regulators to enable |
| 6 | Adaptive Policies — RBI to develop policy framework |
| 7 | AI-Based Affirmative Action — Regulators to enable |
| 8 | AI Liability Framework — Regulators to define |
| 9 | AI Institutional Framework — RBI Standing Committee to constitute |
| 11 | Capacity Building for Regulators — RBI internal |
| 12 | Best Practices Framework — IBA / SROs to establish |
| 13 | Recognise & Reward — Regulators / Industry awards |
| 26 | AI Toolkit (industry-led) — ACP IS effectively this toolkit; it's the implementation that an SRO could endorse |

---

## Document references

- **RBI source**: _Framework for Responsible and Ethical Enablement of Artificial Intelligence (FREE-AI)_, Report of the Committee, Reserve Bank of India, August 2025.
- **ACP repo**: `mahi80/rbi` on GitHub.
- **Live deployment**: `$ACP_DASHBOARD_URL` (vm-mirofish, Standard_B4ms, Central India region).
- **Image tag**: `acpgovernance/acp:v59.5.3-monolith`.
- **Test verification ledger**: `README.md` "End-to-end verification" section (5 tests passed on prod 2026-04-26 night).
- **Plan + carry-forward**: `~/.claude/plans/jaunty-yawning-whistle.md` (operator-facing).
- **CISO Q&A pack**: `docs/q-ciso-brief.md` + ai_guide.md sections "CISO talking points" and "Why AEGIS is the right answer to RBI FREE-AI".

_Last refreshed: 2026-04-27, post-v59.5.3 deploy._

---

**Word version**: a regulator/CISO-formatted `.docx` of this report (title page + TOC + heading hierarchy + tables + monospace code blocks + page numbers) is generated from this markdown via `scripts/md_to_docx.js` and lives at `docs/RBI_FREE-AI_Conformance_Report.docx`. Regenerate after edits with:

```bash
NODE_PATH="$(npm root -g)" node scripts/md_to_docx.js \
  docs/rbi-free-ai-conformance.md \
  docs/RBI_FREE-AI_Conformance_Report.docx
```

Requires `npm install -g docx marked` (one-time setup).
