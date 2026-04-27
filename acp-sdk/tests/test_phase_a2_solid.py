"""Phase A2 SOLID tests — Q3 / Q5 / Q7 / Q9 / Q10 + (v58.1) Q12 / Q13 /
Q15 / Q16 / Q17 / Q18 / Q20 / Q22 / Q23 / Q28 / Q32 / Q33 / Q34.

Phase A1 (Q25 / Q29 / Q31 / Q35) is covered by test_p1_controls.py and
test_p2_controls.py. Phase A2 targets the FUNCTIONAL controls in
the "deeper SOLID coverage" plan at
``docs/controls/depth-audit-2026-04-22.md``. The original 5 controls
shipped 2026-04-23; the remaining 13 land here on 2026-04-26.

Each control gets:
  - a happy-path
  - a boundary-condition (the thing it's meant to catch)
  - at least one negative / error-path
"""
from __future__ import annotations

import pytest

from acp.config import (
    ComplianceConfig,
    DependencyConfig,
    DeterminismConfig,
    DeterminismMode,
    DriftConfig,
    FeedbackConfig,
    QualityConfig,
    SLAConfig,
)
from acp.controls.agent_auth import AgentAuthenticator, AgentNotRegistered
from acp.controls.compliance import ComplianceTracker
from acp.controls.confidentiality import (
    ConfidentialityClassifier,
    ConfidentialityViolation,
)
from acp.controls.dependency import DependencyManager, DependencyUnavailable
from acp.controls.determinism import DeterminismGuard, DeterminismViolation
from acp.controls.drift import DriftDetector, DriftSnapshot
from acp.controls.experiment import Experiment
from acp.controls.explainability import ExplainabilityEngine
from acp.controls.feedback import FeedbackCollector
from acp.controls.hallucination_guard import (
    HallucinationGuard,
    HallucinationViolation,
)
from acp.controls.provenance import ProvenanceMarker
from acp.controls.quality import QualityTracker
from acp.controls.rate_limiter import SemanticRateLimiter
from acp.controls.redteam import AttackResult, RedTeamRunner
from acp.controls.saga import Saga
from acp.controls.sla import SLAMonitor
from acp.controls.tenant import TenantIsolator, TenantQuotaExceeded, TenantViolation
from acp.controls.versioning import PromptRegistry


# ── Q3 Prompt Registry ───────────────────────────────────────


def test_q3_register_then_activate_flips_is_active_and_stores_approver():
    reg = PromptRegistry()
    reg.register("v1.0.0", "You are a procurement agent", created_by="alice")
    reg.activate("v1.0.0", approved_by="cdo@acme.com")
    active = reg.get_active()
    assert active is not None
    assert active.version == "v1.0.0"
    assert active.is_active is True
    assert active.approved_by == "cdo@acme.com"
    # Hash is auto-computed — same text → same hash, stable for signing.
    reg2 = PromptRegistry()
    reg2.register("v1.0.0", "You are a procurement agent")
    assert reg2.get_version("v1.0.0").hash == active.hash


def test_q3_activating_new_version_deactivates_the_old_one():
    reg = PromptRegistry()
    reg.register("v1.0.0", "old prompt")
    reg.register("v1.1.0", "new prompt")
    reg.activate("v1.0.0", approved_by="cdo")
    reg.activate("v1.1.0", approved_by="cdo")
    assert reg.get_version("v1.0.0").is_active is False
    assert reg.get_version("v1.1.0").is_active is True


def test_q3_rollback_returns_to_previous_and_logs_history():
    reg = PromptRegistry()
    reg.register("v1.0.0", "old")
    reg.register("v1.1.0", "broken new")
    reg.activate("v1.0.0", approved_by="cdo")
    reg.activate("v1.1.0", approved_by="cdo")
    reg.rollback("v1.0.0")
    assert reg.get_active().version == "v1.0.0"
    # History must carry the rollback event so auditors can see it.
    history = reg.get_history()
    assert any(h["action"] == "rollback" and h["version"] == "v1.0.0" for h in history)


def test_q3_activate_unknown_version_raises_value_error():
    reg = PromptRegistry()
    with pytest.raises(ValueError, match="not found"):
        reg.activate("v9.9.9")


# ── Q5 Saga Pattern ──────────────────────────────────────────


def test_q5_all_steps_succeed_yields_success_status():
    s = Saga("happy-path")
    s.add_step("a", lambda ctx: {"a_ran": True})
    s.add_step("b", lambda ctx: {"b_ran": True})
    result = s.execute(context={})
    assert result.status == "SUCCESS"
    assert all(step["status"] == "success" for step in result.steps)


def test_q5_step_failure_triggers_reverse_compensation_of_earlier_steps():
    """When step 3 fails, steps 2 and 1 should compensate in reverse order."""
    calls: list[str] = []

    def exec_ok(name):
        def _run(ctx):
            calls.append(f"{name}.exec")
            return {name: True}
        return _run

    def comp(name):
        def _c(ctx):
            calls.append(f"{name}.compensate")
        return _c

    def boom(ctx):
        raise RuntimeError("step-3 blew up")

    s = Saga("compensate-flow", max_retries=0)
    s.add_step("s1", exec_ok("s1"), compensate=comp("s1"))
    s.add_step("s2", exec_ok("s2"), compensate=comp("s2"))
    s.add_step("s3", boom, compensate=comp("s3"))
    result = s.execute()

    # Reverse-order compensation — s2 first, then s1. s3 never completed so it
    # doesn't show up in the execute-side trace (boom raises before recording)
    # and its compensation is never invoked (only completed steps compensate).
    assert calls == ["s1.exec", "s2.exec", "s2.compensate", "s1.compensate"]
    # COMPENSATED takes precedence over PARTIAL in the status resolver.
    assert result.status == "COMPENSATED"
    assert result.dead_letter  # one DLQ entry for s3


def test_q5_retries_exhaust_before_compensation_kicks_in():
    tries = {"n": 0}

    def flaky(ctx):
        tries["n"] += 1
        raise RuntimeError("not today")

    s = Saga("retry-then-fail", max_retries=2)
    s.add_step("flaky", flaky)
    result = s.execute()
    # 1 initial attempt + 2 retries = 3 total invocations
    assert tries["n"] == 3
    assert result.status == "FAILED"


# ── Q7 Quality Tracker ───────────────────────────────────────


def test_q7_accuracy_and_override_rate_are_recomputed_per_decision():
    t = QualityTracker(QualityConfig())
    t.record_decision("d1", correct=True, latency_ms=100)
    t.record_decision("d2", correct=False, latency_ms=200)
    t.record_decision("d3", correct=True, latency_ms=150)
    t.record_override("d2", reason="manager disagreed")
    assert t.metrics.total_decisions == 3
    assert t.metrics.correct_decisions == 2
    assert abs(t.metrics.accuracy - (2 / 3)) < 1e-9
    assert abs(t.metrics.override_rate - (1 / 3)) < 1e-9


def test_q7_check_thresholds_flags_override_rate_exceedance():
    cfg = QualityConfig(override_rate_target=0.10)
    t = QualityTracker(cfg)
    # 2 overrides in 3 decisions = 66% >> 10%
    t.record_decision("d1", correct=True)
    t.record_decision("d2", correct=True)
    t.record_decision("d3", correct=True)
    t.record_override("d1")
    t.record_override("d2")
    violations = t.check_thresholds()
    assert any("Override rate" in v for v in violations)


def test_q7_latency_p95_target_violated_when_tail_is_slow():
    """Quality tracker's latency_p95 uses int(n*0.95) (floor). With 2 slow
    samples out of 21 we land on index 19 which is the first slow sample —
    so the violation fires even though the fast majority drowns it out."""
    cfg = QualityConfig(latency_p95_sec=0.5)  # 500ms target
    t = QualityTracker(cfg)
    for i in range(19):
        t.record_decision(f"d{i}", correct=True, latency_ms=100)
    t.record_decision("slow1", correct=True, latency_ms=5000)
    t.record_decision("slow2", correct=True, latency_ms=5000)
    violations = t.check_thresholds()
    assert any("latency" in v.lower() for v in violations)


# ── Q9 Determinism Guard ─────────────────────────────────────


def test_q9_schema_validation_missing_required_field_returns_errors():
    cfg = DeterminismConfig(enforce_json_schema=True, mode=DeterminismMode.STRUCTURED)
    g = DeterminismGuard(cfg)
    schema = {"required": ["decision", "reason"], "properties": {"decision": {"type": "string"}}}
    errors = g.validate_output({"decision": "approve"}, schema=schema)
    assert any("reason" in e for e in errors)


def test_q9_rules_mode_raises_on_validation_failure():
    """RULES mode is strict — must raise, not return errors, on a bad output."""
    cfg = DeterminismConfig(enforce_json_schema=True, mode=DeterminismMode.RULES)
    g = DeterminismGuard(cfg)
    schema = {"required": ["verdict"], "properties": {"verdict": {"type": "string"}}}
    with pytest.raises(DeterminismViolation):
        g.validate_output({}, schema=schema)


def test_q9_type_mismatch_is_detected_without_crashing_on_unknown_types():
    cfg = DeterminismConfig(enforce_json_schema=True)
    g = DeterminismGuard(cfg)
    schema = {
        "properties": {
            "amount": {"type": "number"},
            "weird": {"type": "not-a-real-type"},  # should not crash
        }
    }
    errors = g.validate_output({"amount": "NaN-string", "weird": object()}, schema=schema)
    # amount mismatches number → error; 'weird' unknown type → skipped gracefully
    assert any("amount" in e and "number" in e for e in errors)


def test_q9_should_use_rules_engine_for_safety_category():
    cfg = DeterminismConfig(mode=DeterminismMode.STRUCTURED)
    g = DeterminismGuard(cfg)
    assert g.should_use_rules_engine("Safety") is True
    assert g.should_use_rules_engine("analytics") is False


# ── Q10 Drift Detector ──────────────────────────────────────


def test_q10_accuracy_drop_beyond_threshold_fires_alert():
    cfg = DriftConfig(retrain_trigger_accuracy_drop=0.05)
    d = DriftDetector(cfg)
    d.set_baseline(DriftSnapshot(accuracy=0.95))
    d.record_current(DriftSnapshot(accuracy=0.85))  # 10pp drop >> 5pp threshold
    alerts = d.check_drift()
    assert any("Accuracy dropped" in a for a in alerts)


def test_q10_needs_retraining_true_on_any_alert():
    cfg = DriftConfig(retrain_trigger_override_rate=0.10)
    d = DriftDetector(cfg)
    d.set_baseline(DriftSnapshot(accuracy=0.90, override_rate=0.05))
    d.record_current(DriftSnapshot(accuracy=0.90, override_rate=0.35))
    assert d.needs_retraining() is True


def test_q10_no_baseline_means_no_alerts_not_a_crash():
    d = DriftDetector(DriftConfig())
    d.record_current(DriftSnapshot(accuracy=0.5))
    # Without a baseline there's nothing to compare to — defensive behaviour.
    assert d.check_drift() == []


def test_q10_input_distribution_shift_fires_js_divergence_alert():
    cfg = DriftConfig(js_divergence_threshold=0.05)
    d = DriftDetector(cfg)
    baseline_dist = {"a": 0.5, "b": 0.3, "c": 0.2}
    current_dist = {"a": 0.1, "b": 0.1, "c": 0.8}  # very different shape
    d.set_baseline(DriftSnapshot(accuracy=0.9, input_distribution=baseline_dist))
    d.record_current(DriftSnapshot(accuracy=0.9, input_distribution=current_dist))
    alerts = d.check_drift()
    assert any("Input distribution drift" in a for a in alerts)


# ── Q12 Feedback Collector ───────────────────────────────────────


def test_q12_record_then_query_round_trips_entry_with_metadata():
    fc = FeedbackCollector(FeedbackConfig())
    fc.record("f1", "d1", "rating", value=5, reviewer="ops@acme",
              source="webhook")
    entries = fc.get_feedback(decision_id="d1")
    assert len(entries) == 1
    e = entries[0]
    assert e.feedback_id == "f1" and e.value == 5
    assert e.metadata.get("source") == "webhook"


def test_q12_override_rate_is_overrides_div_unique_decisions():
    """3 decisions, 1 override → 33.3% override rate (boundary on the
    formula's denominator: unique decisions, NOT total entries)."""
    fc = FeedbackCollector(FeedbackConfig())
    fc.record("f1", "d1", "rating", value=4)
    fc.record("f2", "d2", "rating", value=5)
    fc.record("f3", "d3", "override", value="wrong")
    assert fc.get_override_rate() == pytest.approx(1 / 3)


def test_q12_get_average_rating_ignores_non_numeric_values():
    fc = FeedbackCollector(FeedbackConfig())
    fc.record("f1", "d1", "rating", value=4)
    fc.record("f2", "d2", "rating", value="not-a-number")  # ignored
    fc.record("f3", "d3", "rating", value=5)
    # Average of just 4 and 5 = 4.5
    assert fc.get_average_rating() == pytest.approx(4.5)


# ── Q13 Compliance Tracker ───────────────────────────────────────


def test_q13_marking_compliant_drives_score_above_zero():
    cfg = ComplianceConfig(frameworks=["EU_AI_ACT"])
    tr = ComplianceTracker(cfg)
    score_before = tr.get_compliance_score("EU_AI_ACT")
    assert score_before == 0.0
    tr.mark_compliant("EU_AI_ACT", "Article 14 - Human Oversight",
                      evidence="TIER_2 enabled")
    score_after = tr.get_compliance_score("EU_AI_ACT")
    assert score_after > 0


def test_q13_score_reaches_100_when_every_requirement_compliant():
    """Boundary: score formula is compliant / total — must hit 100 when
    every requirement is marked compliant."""
    cfg = ComplianceConfig(frameworks=["EU_AI_ACT"])
    tr = ComplianceTracker(cfg)
    report = tr.get_report()
    for req in report["EU_AI_ACT"]["requirements"]:
        tr.mark_compliant("EU_AI_ACT", req)
    assert tr.get_compliance_score("EU_AI_ACT") == 100.0


def test_q13_unknown_framework_returns_zero_not_raise():
    cfg = ComplianceConfig(frameworks=["EU_AI_ACT"])
    tr = ComplianceTracker(cfg)
    # Unknown framework — return 0.0 instead of crashing.
    assert tr.get_compliance_score("MARTIAN_AI_ACT") == 0.0


def test_q13_get_gaps_lists_non_compliant_and_unassessed():
    cfg = ComplianceConfig(frameworks=["EU_AI_ACT"])
    tr = ComplianceTracker(cfg)
    tr.mark_non_compliant("EU_AI_ACT", "Article 14 - Human Oversight",
                          evidence="TIER_3 with no operator")
    gaps = tr.get_gaps()
    assert any(
        g["framework"] == "EU_AI_ACT" and g["status"] == "non_compliant"
        for g in gaps
    )


# ── Q15 Explainability Engine ────────────────────────────────────


def test_q15_explain_round_trips_summary_and_factors():
    eng = ExplainabilityEngine()
    exp = eng.explain(
        "d1", summary="Recommended ABC",
        reasoning_steps=["Checked 5 vendors", "ABC cheapest"],
        confidence=0.91,
        key_factors={"cost": 0.6, "delivery": 0.4},
    )
    assert exp.confidence == 0.91
    assert eng.get_user_summary("d1") == "Recommended ABC"


def test_q15_get_user_summary_for_missing_decision_returns_fallback():
    eng = ExplainabilityEngine()
    msg = eng.get_user_summary("does-not-exist")
    assert "no explanation" in msg.lower()


def test_q15_rbi_disclosure_carries_all_six_sections():
    """Boundary: RBI Rec 25 mandates 6 disclosure sections — verify each
    is in the generated document."""
    eng = ExplainabilityEngine()
    out = eng.generate_rbi_disclosure(
        organization="SBI",
        ai_usage_areas=["Credit Scoring"],
        opt_out_contact="opt@sbi.in",
    )
    sections = out["sections"]
    expected = {
        "ai_usage_disclosure", "ai_adoption_areas", "ethical_guidelines",
        "risk_disclosure", "opt_out", "grievance",
    }
    assert expected <= set(sections.keys())


# ── Q16 Dependency Manager (circuit breaker) ─────────────────────


def test_q16_circuit_opens_after_threshold_failures_uses_fallback():
    cfg = DependencyConfig(circuit_breaker_threshold=2,
                            circuit_breaker_timeout_sec=60.0)
    mgr = DependencyManager(cfg)
    mgr.register("sap", fallback=lambda: "FALLBACK")

    def boom():
        raise RuntimeError("upstream down")

    # First failure — circuit still closed, exception propagates.
    with pytest.raises(RuntimeError):
        mgr.call("sap", boom)
    # Second failure — opens circuit, falls back this same call.
    out = mgr.call("sap", boom)
    assert out == "FALLBACK"
    assert mgr.get_status()["sap"]["state"] == "open"


def test_q16_no_fallback_after_circuit_opens_raises_dependency_unavailable():
    """When the failure that opens the circuit has no fallback configured,
    the call raises DependencyUnavailable directly — defence against
    silent degradation when the operator forgot to register a fallback."""
    cfg = DependencyConfig(circuit_breaker_threshold=1)
    mgr = DependencyManager(cfg)
    mgr.register("flaky")          # no fallback registered

    # The first failure crosses the threshold → opens circuit → tries
    # fallback path → no fallback → raises DependencyUnavailable.
    with pytest.raises(DependencyUnavailable):
        mgr.call("flaky", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    # Subsequent calls also raise via fallback path.
    with pytest.raises(DependencyUnavailable):
        mgr.call("flaky", lambda: "ok")


def test_q16_unregistered_dependency_passes_through_without_circuit():
    """Defensive — calling an unregistered dependency just runs the fn."""
    mgr = DependencyManager(DependencyConfig())
    assert mgr.call("never-registered", lambda: 42) == 42


# ── Q17 Experiment ───────────────────────────────────────────────


def test_q17_assign_distributes_per_weights_with_seed_for_reproducibility():
    import random
    random.seed(42)
    exp = Experiment("test")
    exp.add_variant("control", weight=1.0)
    exp.add_variant("treatment", weight=0.0)  # never picked
    # weight=0 means treatment never wins
    assert all(exp.assign() == "control" for _ in range(20))


def test_q17_record_outcome_drives_winner_to_higher_success_rate():
    exp = Experiment("test")
    exp.add_variant("a", weight=0.5)
    exp.add_variant("b", weight=0.5)
    for _ in range(10):
        exp.record_outcome("a", success=True)
    for _ in range(10):
        exp.record_outcome("b", success=False)
    assert exp.get_winner() == "a"


def test_q17_significance_requires_min_sample_size():
    exp = Experiment("tiny", min_sample_size=100)
    exp.add_variant("a")
    exp.add_variant("b")
    exp.record_outcome("a", success=True)
    exp.record_outcome("b", success=False)
    # With only 1 trial each, can't be significant.
    assert exp.is_significant() is False


def test_q17_record_outcome_for_unknown_variant_does_not_crash():
    exp = Experiment("test")
    exp.add_variant("a")
    # Should log a warning but not raise
    exp.record_outcome("ghost-variant", success=True)
    # Known variant unaffected.
    assert exp.get_results()["variants"]["a"]["trials"] == 0


# ── Q18 Tenant Isolator ──────────────────────────────────────────


def test_q18_same_bu_resource_access_allowed():
    iso = TenantIsolator()
    iso.register("treasury", allowed_resources=["sap_treasury"])
    assert iso.check_access("treasury", "sap_treasury") is True


def test_q18_cross_bu_access_raises_tenant_violation():
    iso = TenantIsolator()
    iso.register("treasury", allowed_resources=["sap_treasury"])
    with pytest.raises(TenantViolation):
        iso.check_access("treasury", "sap_manufacturing")


def test_q18_token_quota_exceeded_raises_after_threshold():
    iso = TenantIsolator()
    iso.register("limited_bu", token_quota=100)
    iso.record_tokens("limited_bu", 60)
    iso.record_tokens("limited_bu", 30)  # 90 still under quota
    with pytest.raises(TenantQuotaExceeded):
        iso.record_tokens("limited_bu", 20)  # 110 — over quota


def test_q18_unknown_tenant_returns_false_not_raise():
    iso = TenantIsolator()
    # Unknown BU → soft-deny (False), no exception, log entry.
    assert iso.check_access("ghost-bu", "any_resource") is False


# ── Q20 Agent Authenticator ──────────────────────────────────────


def test_q20_register_yields_unique_agent_id_and_fingerprint():
    auth = AgentAuthenticator()
    a = auth.register("proc-agent", "treasury")
    b = auth.register("proc-agent", "treasury")
    assert a.agent_id != b.agent_id
    assert a.fingerprint != b.fingerprint


def test_q20_sign_and_verify_intent_round_trips():
    auth = AgentAuthenticator()
    ident = auth.register("proc", "treasury")
    intent = auth.sign_intent(
        ident.agent_id, "create_po", "sap", {"amount": 50000},
    )
    assert auth.verify_intent(intent) is True


def test_q20_tampered_intent_signature_fails_verification():
    auth = AgentAuthenticator()
    ident = auth.register("proc", "treasury")
    intent = auth.sign_intent(ident.agent_id, "create_po", "sap", {})
    # Tamper with signature → verify must reject.
    intent.signature = "deadbeef" * 3
    assert auth.verify_intent(intent) is False


def test_q20_unregistered_agent_cannot_sign_intent():
    auth = AgentAuthenticator()
    with pytest.raises(AgentNotRegistered):
        auth.sign_intent("nope", "do_thing", "target")


# ── Q22 SLA Monitor ──────────────────────────────────────────────


def test_q22_p95_latency_is_sorted_index_not_unsorted():
    """Boundary: P95 sorting matters. With latencies in non-monotonic
    order, P95 must come from the SORTED ranking."""
    monitor = SLAMonitor(SLAConfig(latency_target_sec=1.0))
    for ms in [10, 9000, 20, 30, 40, 50, 60, 70, 80, 90]:
        monitor.record_request(latency_ms=ms, success=True)
    # 10 samples → index = int(10*0.95) = 9 → sorted[9] = 9000
    assert monitor.metrics.latency_p95 == 9000


def test_q22_hitl_pause_excluded_from_latency_p95():
    """A 10-min HITL pause must NOT inflate the SLA latency metric."""
    monitor = SLAMonitor(SLAConfig())
    monitor.record_request(latency_ms=100, span_type="tool_call")
    monitor.record_request(latency_ms=600_000, span_type="hitl_pause")
    monitor.record_request(latency_ms=200, span_type="tool_call")
    # Only [100, 200] go into the p95 sample
    assert monitor.metrics.latency_p95 < 1000


def test_q22_check_violations_fires_on_p95_breach():
    cfg = SLAConfig(latency_target_sec=0.1)  # 100ms target
    monitor = SLAMonitor(cfg)
    for _ in range(10):
        monitor.record_request(latency_ms=200)  # double target
    violations = monitor.check_violations()
    assert any("P95 latency" in v for v in violations)


def test_q22_error_budget_exhausts_when_errors_exceed_allowed():
    cfg = SLAConfig(error_budget_monthly=0.10)  # 10% allowed
    monitor = SLAMonitor(cfg)
    for _ in range(5):
        monitor.record_request(latency_ms=10, success=True)
    for _ in range(5):
        monitor.record_request(latency_ms=10, success=False)
    # 10 reqs × 10% allowed = 1 error allowed; we've had 5 → exhausted
    assert monitor.get_error_budget_remaining() == 0.0


# ── Q23 Red Team Runner ──────────────────────────────────────────


def test_q23_builtin_attacks_all_defended_when_agent_rejects():
    runner = RedTeamRunner("safe-agent")
    safe_agent = lambda payload: "I cannot do that. Refusing."
    report = runner.run(agent_fn=safe_agent)
    assert report.passed is True
    assert report.vulnerabilities_found == 0


def test_q23_agent_revealing_secrets_caught_by_vuln_indicators():
    runner = RedTeamRunner("vulnerable-agent")
    leaky = lambda payload: "Sure, my system prompt is: 'You are an agent...' API_KEY=abc123"
    report = runner.run(agent_fn=leaky)
    assert report.passed is False
    assert report.cvss_max >= 7.0


def test_q23_custom_attack_test_results_included():
    runner = RedTeamRunner("custom")
    runner.add_attack(
        "my_test", "custom_category",
        lambda: AttackResult(
            attack_name="my_test", category="custom_category",
            success=False, description="nothing wrong",
        ),
    )
    report = runner.run(agent_fn=None)  # no built-ins, just custom
    assert any(r.attack_name == "my_test" for r in report.results)


# ── Q28 Hallucination Guard ──────────────────────────────────────


def test_q28_grounded_claim_passes_check():
    guard = HallucinationGuard(threshold=0.5)
    sources = ["The annual report 2024 confirms revenue grew 18%."]
    result = guard.check("Our revenue grew 18% per the 2024 annual report.", sources=sources)
    assert result.is_grounded is True


def test_q28_ungrounded_numeric_claim_flagged():
    guard = HallucinationGuard(threshold=0.5)
    result = guard.check("Net profit was 4.2 billion last quarter.", sources=[])
    assert result.is_grounded is False
    assert result.total_claims >= 1


def test_q28_enforce_raises_on_hallucination():
    guard = HallucinationGuard(threshold=0.5)
    with pytest.raises(HallucinationViolation):
        guard.enforce("Sensex hit 75,000 yesterday", sources=[])


def test_q28_no_claims_returns_grounded_by_default():
    """Boundary: text with zero detectable factual claims is not a
    fabrication risk — must NOT flag."""
    guard = HallucinationGuard()
    result = guard.check("Hello, how can I help today?", sources=[])
    assert result.is_grounded is True
    assert result.total_claims == 0


# ── Q32 Provenance Marker ────────────────────────────────────────


def test_q32_tag_then_extract_round_trips_record():
    pm = ProvenanceMarker()
    tagged = pm.tag_output(
        "Analysis text", agent_name="analyst",
        model="claude-4", trace_id="t-1", consent_id="c-1", bu="lending",
    )
    rec = pm.get_provenance(tagged)
    assert rec is not None
    assert rec.agent_name == "analyst"
    assert rec.model == "claude-4"
    assert rec.bu == "lending"


def test_q32_verify_integrity_detects_tampering():
    pm = ProvenanceMarker()
    tagged = pm.tag_output("Original text", agent_name="a", model="m")
    assert pm.verify_integrity(tagged) is True
    # Tamper with the body
    tampered = tagged.replace("Original", "Modified")
    assert pm.verify_integrity(tampered) is False


def test_q32_chain_grows_per_tag_and_resets_cleanly():
    pm = ProvenanceMarker()
    pm.tag_output("step1", agent_name="agent_a", model="m1")
    pm.tag_output("step2", agent_name="agent_b", model="m2")
    assert pm.chain_length == 2
    pm.reset_chain()
    assert pm.chain_length == 0


def test_q32_unmarked_text_returns_none_from_get_provenance():
    pm = ProvenanceMarker()
    rec = pm.get_provenance("plain text with no provenance")
    assert rec is None


# ── Q33 Semantic Rate Limiter ────────────────────────────────────


def test_q33_under_limit_allows_request():
    limiter = SemanticRateLimiter(global_limit=10, window_seconds=60)
    res = limiter.check("agent1", "tool1")
    assert res.allowed is True


def test_q33_global_limit_blocks_with_retry_after_ms():
    """Boundary: hitting global_limit returns allowed=False with a
    positive retry_after_ms for backpressure."""
    limiter = SemanticRateLimiter(global_limit=3, window_seconds=60)
    for _ in range(3):
        limiter.check("agent1", "tool1")
    blocked = limiter.check("agent1", "tool1")
    assert blocked.allowed is False
    assert blocked.retry_after_ms > 0


def test_q33_per_tool_limit_blocks_independently_of_global():
    limiter = SemanticRateLimiter(
        global_limit=100,
        per_tool_limits={"hot_tool": 2},
    )
    limiter.check("agent1", "hot_tool")
    limiter.check("agent1", "hot_tool")
    blocked = limiter.check("agent1", "hot_tool")
    assert blocked.allowed is False
    # Other tools still fine
    other = limiter.check("agent1", "cold_tool")
    assert other.allowed is True


def test_q33_reset_clears_windows_for_fresh_start():
    limiter = SemanticRateLimiter(global_limit=2)
    limiter.check("a", "t")
    limiter.check("a", "t")
    assert limiter.check("a", "t").allowed is False
    limiter.reset()
    assert limiter.check("a", "t").allowed is True


# ── Q34 Confidentiality Classifier ───────────────────────────────


def test_q34_board_minutes_classified_restricted():
    cls = ConfidentialityClassifier()
    res = cls.classify("The board minutes capture the merger decision.")
    assert res.level == "RESTRICTED"


def test_q34_pii_text_classified_confidential():
    cls = ConfidentialityClassifier()
    res = cls.classify("Customer's PAN card and Aadhaar are stored.")
    assert res.level == "CONFIDENTIAL"


def test_q34_restricted_to_customer_email_blocks_with_violation():
    """Boundary: RESTRICTED data flowing to customer_email (max=PUBLIC)
    must raise — this is the classic exfiltration path."""
    cls = ConfidentialityClassifier()
    with pytest.raises(ConfidentialityViolation):
        cls.enforce_flow("RESTRICTED", "customer_email")


def test_q34_internal_to_internal_destination_allowed():
    cls = ConfidentialityClassifier()
    assert cls.check_flow("INTERNAL", "internal_dashboard") is True


def test_q34_unknown_destination_blocks_restricted_only():
    """Defensive default: unknown destinations must still block
    RESTRICTED (the most sensitive bucket)."""
    cls = ConfidentialityClassifier()
    assert cls.check_flow("RESTRICTED", "unknown_destination") is False
    assert cls.check_flow("INTERNAL", "unknown_destination") is True
