# ACP Control-Depth Audit — 2026-04-22

Scope: every governance control implemented in `acp-sdk/acp/controls/` as of
v20 (`acpgovernance/acp:scope-d-v20`, commit `6976c10`). 35 control classes
exist (Q1…Q35); this memo audits each on four axes: does it enforce, does
it emit audit events, is it tested, how deep is the implementation.

Purpose: surface the thin/stub controls before a customer demo + prioritise
the depth-pass work.

---

## Summary

| Tier | Count | Controls |
|---|---|---|
| **SOLID** (enforces + emits + tested, ≥180 LOC) | 10 | Q1, Q2, Q6, Q8, Q11, Q19, Q24, Q30, Q31, Q35 |
| **FUNCTIONAL** (emits + tested OR enforces well, incomplete on one axis) | 21 | Q3, Q4, Q5, Q7, Q9, Q10, Q12, Q13, Q15, Q16, Q17, Q18, Q20, Q22, Q23, Q25, Q28, Q29, Q32, Q33, Q34 |
| **THIN** (observer only OR enforces silently with no audit trail) | 3 | Q14, Q26, Q27 |
| **STUB** (placeholder class, ~no real logic) | 1 | Q21 |

Headline numbers:
- **10 of 35** controls are demo-defensible to a sharp CISO today.
- **24 of 35** would pass a lenient audit (SOLID + FUNCTIONAL where enforce+emit both fire).
- **4 of 35** (the THIN and STUB tiers) are the risk surface — a regulator asking *"show me how Q14 Fairness actually blocks anything"* gets a poor answer.
- **11 of 35 have no dedicated test** (Q25–Q35 have zero test files; rely on `test_all_controls.py` breadth coverage only).

---

## Full table

| Q# | Class | Enforce? | Emit? | Tests? | LOC | Verdict |
|---|---|---|---|---|---|---|
| Q1 | LoopGuard | ✓ | ✓ | ✓ | 190 | **SOLID** |
| Q2 | PolicyEngine | ✓ | ✓ | ✓ | 169 | **SOLID** |
| Q3 | PromptRegistry | ✓ | ✓ | ✓ | 189 | FUNCTIONAL |
| Q4 | Tracer | observer | ✓ | ✓ | 221 | **SOLID** (observability, not enforcement by design) |
| Q5 | Saga | observer | ✓ | ✓ | 215 | FUNCTIONAL |
| Q6 | AutonomyGate | ✓ | ✓ | ✓ | 180 | **SOLID** |
| Q7 | QualityTracker | observer | ✓ | ✓ | 156 | FUNCTIONAL |
| Q8 | SecurityGuard | ✓ | ✓ | ✓ | 183 | **SOLID** |
| Q9 | DeterminismGuard | ✓ | ✓ | ✓ | 125 | FUNCTIONAL |
| Q10 | DriftDetector | observer | ✓ | ✓ | 170 | FUNCTIONAL |
| Q11 | CostGate | ✓ | ✓ | ✓ | 187 | **SOLID** |
| Q12 | FeedbackCollector | observer | ✓ | ✓ | 132 | FUNCTIONAL |
| Q13 | ComplianceTracker | observer | ✓ | ✓ | 180 | FUNCTIONAL |
| Q14 | FairnessChecker | observer only | ✓ | ✓ | 112 | **THIN** — should block outcomes above fairness threshold |
| Q15 | ExplainabilityEngine | observer | ✓ | ✓ | 158 | FUNCTIONAL |
| Q16 | DependencyManager | ✓ | ✓ | ✓ | 146 | FUNCTIONAL |
| Q17 | Experiment | observer | ✓ | ✓ | 154 | FUNCTIONAL |
| Q18 | TenantIsolator | ✓ | ✓ | ✓ | 100 | FUNCTIONAL |
| Q19 | ConsentManager | ✓ | ✓ | ✓ | 214 | **SOLID** |
| Q20 | AgentAuthenticator | ✓ | ✓ | ✓ | 117 | FUNCTIONAL |
| Q21 | StateManager | ✗ | ✓ | ✓ | 88 | **STUB** — placeholder, minimal logic |
| Q22 | SLAMonitor | observer | ✓ | ✓ | 163 | FUNCTIONAL |
| Q23 | RedTeamRunner | ✓ | ✓ | ✓ | 151 | FUNCTIONAL |
| Q24 | Orchestrator | ✓ | ✓ | ✓ | 195 | **SOLID** |
| Q25 | PIIScanner | ✓ | ✗ silent | ✗ | 217 | FUNCTIONAL (enforces but no audit row — known gap) |
| Q26 | DataResidencyGuard | ✓ | ✗ silent | ✗ | 123 | **THIN** — enforces but emits nothing; reg can't prove it ran |
| Q27 | IncidentManager | observer | ✓ | ✗ | 212 | **THIN** — should trigger paging on P1 |
| Q28 | HallucinationGuard | ✓ | ✓ | ✗ | 186 | FUNCTIONAL |
| Q29 | InjectionFirewall | ✓ | ✓ | ✗ | 181 | FUNCTIONAL |
| Q30 | ToolPermissionMatrix | ✓ | ✓ | ✗ | 233 | **SOLID** |
| Q31 | MemoryGovernor | ✓ | ✓ | ✗ | 247 | **SOLID** |
| Q32 | ProvenanceMarker | observer | ✓ | ✗ | 224 | FUNCTIONAL |
| Q33 | SemanticRateLimiter | observer | ✓ | ✗ | 212 | FUNCTIONAL |
| Q34 | ConfidentialityClassifier | ✓ | ✓ | ✗ | 197 | FUNCTIONAL |
| Q35 | DataFlowController | ✓ | ✓ | ✗ | 284 | **SOLID** |

Column glossary:
- **Enforce?**: ✓ = blocks or modifies behavior based on its logic. "observer" = logs/scores only, never says no. ✗ = neither.
- **Emit?**: ✓ = calls `guard._emit(ACPEvent)` or goes through a writing helper so audit_log gets a row. ✗ silent = enforces but operator has no paper trail.
- **Tests?**: ✓ = covered in `test_all_controls.py` or a dedicated `test_qNN_*.py`. ✗ = no dedicated coverage.

---

## Priority work list

### P1 — fix before any regulator-facing demo

1. **Q21 StateManager** (88 LOC, STUB) — this is the only real STUB. Either implement it (persistent state checkpointing with session recovery semantics) or remove from the claimed-32 list. Current placeholder will fail the first CISO read of the source.
2. **Q14 FairnessChecker** (THIN) — the fairness claim in every compliance report is backed by this. Add an actual enforcement path: compute disparate-impact ratio per protected class, block outcomes above configured threshold (default 0.8 = the 4/5ths rule).
3. **Q26 DataResidencyGuard** (THIN, silent) — add `guard._emit()` on every allow/block decision. A regulator asking *"prove data never left EU"* needs an audit row per egress attempt, not just the absence of violations.
4. **Q25 PIIScanner** (silent enforcement) — same as Q26; add emission on every redaction + block so Review Queue auto-pop (v18) can see them.

### P2 — test coverage gap

11 controls (Q25–Q35) have zero dedicated test files. Ship at minimum a smoke test per control covering:
- Happy path: normal input, control allows
- Block path: input that should trigger enforcement, confirm it blocks
- Emission path: confirm `guard._emit()` fires with the right event_type

Highest risk-weighted: **Q25 PII, Q29 Injection Firewall, Q28 Hallucination Guard, Q31 Memory Governor, Q35 Data Flow** — these are the controls customers bet their compliance posture on; needing them untested is uncomfortable.

### P3 — observer-only promotions

Several controls are labelled as "observer" today and never block. For each, decide if that's correct-by-design or a gap:

| Q# | Control | Correct as observer? |
|---|---|---|
| Q4 Tracer | Yes — pure observability, never blocks |
| Q10 DriftDetector | Partial — could block on model-mismatch severity ≥ critical |
| Q12 FeedbackCollector | Yes — feedback is always post-hoc |
| Q15 ExplainabilityEngine | Partial — could block low-confidence decisions |
| Q17 Experiment | Yes — A/B is non-blocking by definition |
| Q27 IncidentManager | **No — should page/alarm on P1** |
| Q32 ProvenanceMarker | Partial — could block if downstream requires marked content |

### P4 — polish

- **Normalise control-name casing**: SDK reports `_LoopGuardControl`, probes use `Q1`, UI sometimes uses "Loop Guard". Pick one (suggest Q-number + short name: `Q1_LoopGuard`) and have every layer normalize to that.
- **Auto-generate control matrix doc**: parse each control class's docstring into `docs/controls/` so customer auditors can browse without reading Python.
- **Add a `_meta` attribute on every control** carrying { q_number, category, rbi_recommendation, eu_ai_act_article, owasp_llm } so the compliance reports stop maintaining a separate mapping table that rots.

---

## What a depth pass would actually look like (effort estimate)

Assuming one-engineer focus:

- P1 (4 controls → SOLID): **~3 days**
- P2 (11 smoke tests): **~2 days**
- P3 (decide + implement 2-3 enforcement upgrades): **~2 days**
- P4 (polish): **~1 day**

**Total: ~8 engineering days** to go from "24/35 demo-defensible" to "35/35 defensible + fully tested".

That's the next-sprint-sized investment if the goal is first customer demo with CISO review. For a soft demo, P1 alone (3 days) gets you to 27/35 SOLID-or-FUNCTIONAL, which is respectable.
