"""Phase A2 SOLID tests — Q3 / Q5 / Q7 / Q9 / Q10.

Phase A1 (Q25 / Q29 / Q31 / Q35) is covered by test_p1_controls.py and
test_p2_controls.py. Phase A2 targets the next 5 FUNCTIONAL controls in
the "deeper SOLID coverage" plan at
``docs/controls/depth-audit-2026-04-22.md``. Remaining Phase A2 controls
(Q12/Q13/Q15/Q16/Q17/Q18/Q20/Q22/Q23/Q28/Q32/Q33/Q34) land in future
batches.

Each control gets:
  - a happy-path
  - a boundary-condition (the thing it's meant to catch)
  - at least one negative / error-path
"""
from __future__ import annotations

import pytest

from acp.config import (
    DeterminismConfig,
    DeterminismMode,
    DriftConfig,
    QualityConfig,
)
from acp.controls.determinism import DeterminismGuard, DeterminismViolation
from acp.controls.drift import DriftDetector, DriftSnapshot
from acp.controls.quality import QualityTracker
from acp.controls.saga import Saga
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
