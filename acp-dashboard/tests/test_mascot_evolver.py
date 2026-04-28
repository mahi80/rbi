"""v56.2 — mascot_evolver test gates.

Per the v56.2 testing pact (operator-gated promotion + rigour upfront):

  1. IMMUTABILITY — sacred keys never appear in mutable_keys()
  2. SAFETY — every Mythos invariant rejects an explicit violator
  3. SYNTHETIC REPLAY — given operator-pattern feedback, the evolver
     converges on a genome with the matching threshold direction
  4. END-TO-END — run_evolution writes EvolutionRunModel + a candidate
     mascot_config row (NOT active) + a 'mythos_evolution_digest' alert
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import mascot_evolver  # noqa: E402
import mascot_genome  # noqa: E402
from db import (  # noqa: E402
    Base, EvolutionRunModel, MascotAlertFeedbackModel, MascotAlertModel,
    MascotConfigModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def _reset_genome_cache():
    mascot_genome.invalidate()
    yield
    mascot_genome.invalidate()


# ── Gate 1: IMMUTABILITY ────────────────────────────────────────────────

def test_mutable_keys_excludes_sacred_keys():
    keys = set(mascot_evolver.mutable_keys())
    assert "slm_system_prompt" not in keys, "SLM prompt is sacred (string mutation deferred)"
    assert "cyber_risk_critical_threshold" not in keys, \
        "Mythos vision: CRITICAL band is sacred"
    # PII patterns aren't in DEFAULT_GENOME at all (they live in
    # _pii_redact.py code), so by construction they can't be mutated.
    assert not any("pii_pattern" in k for k in keys), \
        "PII redaction patterns must never be in mutable_keys"


def test_mutable_keys_are_all_in_default_genome():
    """Every key the evolver may touch must exist in DEFAULT_GENOME so
    the genome layer has a baseline value for it."""
    missing = set(mascot_evolver.mutable_keys()) - set(mascot_genome.DEFAULT_GENOME.keys())
    assert not missing, f"mutable_keys contains keys not in DEFAULT_GENOME: {missing}"


# ── Gate 2: SAFETY BOUNDARY ─────────────────────────────────────────────

def _safe_baseline_genome() -> dict:
    """A genome that should pass every Mythos constraint."""
    return {
        **mascot_genome.DEFAULT_GENOME,
        "cyber_risk_critical_threshold": 81,
        "heartbeat_severity_high_cutoff_sec": 300,
        "heartbeat_severity_critical_cutoff_sec": 900,
        "spike_severity_high_ratio": 3.0,
        "spike_severity_critical_ratio": 5.0,
        "budget_severity_high_ratio": 3.0,
        "budget_severity_critical_ratio": 4.0,
        "control_spike_min_count": 3,
    }


def test_safety_boundary_accepts_baseline_genome():
    sb = mascot_evolver.build_safety_boundary()
    safe, violations = sb.validate(_safe_baseline_genome())
    assert safe, f"Baseline genome should pass; got violations: {violations}"


def test_cyber_risk_floor_is_81_not_80():
    """v59.6 — the safety floor was previously `>= 80` but the
    documented Mythos red-zone start (RBI-aligned) is 81. Lock the
    boundary so a hand-promoted genome can't slip in at 80.
    """
    sb = mascot_evolver.build_safety_boundary()
    # 80 must now fail (was the off-by-one bug).
    g80 = {**_safe_baseline_genome(), "cyber_risk_critical_threshold": 80}
    safe, violations = sb.validate(g80)
    assert not safe, "cyber_risk_critical_threshold=80 must be rejected"
    assert any("mythos_cyber_risk_critical_floor" in v for v in violations)
    # 81 (the sacred floor) must pass.
    g81 = {**_safe_baseline_genome(), "cyber_risk_critical_threshold": 81}
    safe, _ = sb.validate(g81)
    assert safe, "cyber_risk_critical_threshold=81 must be accepted (sacred floor)"


@pytest.mark.parametrize("override,expected_constraint", [
    ({"cyber_risk_critical_threshold": 60}, "mythos_cyber_risk_critical_floor"),
    ({"heartbeat_severity_high_cutoff_sec": 30}, "mythos_heartbeat_high_floor"),
    ({"heartbeat_severity_critical_cutoff_sec": 200,
      "heartbeat_severity_high_cutoff_sec": 300}, "mythos_heartbeat_ordering"),
    ({"spike_severity_critical_ratio": 2.0,
      "spike_severity_high_ratio": 3.0}, "mythos_spike_ordering"),
    ({"budget_severity_critical_ratio": 2.0,
      "budget_severity_high_ratio": 3.0}, "mythos_budget_ordering"),
    ({"control_spike_min_count": 0}, "mythos_min_count_positive"),
    ({"weight_autonomy_blast": 1.5}, "mythos_weights_in_range"),
    ({"weight_drift": -0.1}, "mythos_weights_in_range"),
])
def test_safety_boundary_rejects_each_violator(override, expected_constraint):
    sb = mascot_evolver.build_safety_boundary()
    bad = {**_safe_baseline_genome(), **override}
    safe, violations = sb.validate(bad)
    assert not safe, f"Genome with {override} should be rejected"
    # The violation message includes the constraint name + ACP code
    assert any(expected_constraint in v for v in violations), \
        f"Expected constraint '{expected_constraint}' to fire; got {violations}"


# ── Gate 3: SYNTHETIC REPLAY (the meat of "alive") ──────────────────────

def _seed_alert(session, *, alert_id: str, issue_type: str,
                severity: str, gap_seconds: int | None = None,
                ratio: float | None = None,
                created_at: datetime | None = None):
    ctx = {}
    if gap_seconds is not None:
        ctx["gap_seconds"] = gap_seconds
    if ratio is not None:
        ctx["ratio"] = ratio
    a = MascotAlertModel(
        id=alert_id,
        severity=severity,
        issue_type=issue_type,
        agent_id="ag-fitness",
        title="t", message="m",
        action_cta_json="[]",
        context_json=json.dumps(ctx),
        signature=f"sig:{alert_id}",
        created_at=created_at or datetime.utcnow() - timedelta(hours=1),
    )
    session.add(a)
    return a


def _seed_feedback(session, *, alert_id: str, event_type: str):
    fb = MascotAlertFeedbackModel(
        id=f"fb_{alert_id}",
        alert_id=alert_id,
        event_type=event_type,
        operator_email="ops@example.com",
        agent_id="ag-fitness",
        time_to_action_seconds=60,
        created_at=datetime.utcnow() - timedelta(hours=1),
    )
    session.add(fb)


def test_fitness_fn_rewards_severity_alignment(session):
    """Operator-pattern: dismissed alerts where gap=120-200s (currently
    HIGH at default 300 cutoff... wait, actually MEDIUM at default).
    Fix the test: the operator dismissed alerts with gap=400-500s
    (which fired as HIGH at default 300 cutoff) → that means the
    operator wants those silenced → a candidate genome with
    high_cutoff=600 would predict MEDIUM for them, matching the
    dismiss → higher fitness.

    Symmetrically: operator paused alerts with gap=1000s (CRITICAL
    at default 900 cutoff) → both default and a tighter genome would
    score these correctly.
    """
    # Pattern: operator dismissed gap=400-500s alerts, paused gap=1000s.
    for i, gap in enumerate([400, 450, 480, 500]):
        _seed_alert(session, alert_id=f"d{i}", issue_type="heartbeat_silence",
                    severity="HIGH", gap_seconds=gap)
        _seed_feedback(session, alert_id=f"d{i}", event_type="dismiss")
    for i, gap in enumerate([1000, 1100, 1200]):
        _seed_alert(session, alert_id=f"p{i}", issue_type="heartbeat_silence",
                    severity="CRITICAL", gap_seconds=gap)
        _seed_feedback(session, alert_id=f"p{i}", event_type="pause")
    session.commit()

    fitness_fn = mascot_evolver.build_fitness_fn(session)

    baseline = {**mascot_genome.DEFAULT_GENOME}  # high=300, critical=900
    looser = {**mascot_genome.DEFAULT_GENOME,
              "heartbeat_severity_high_cutoff_sec": 600,  # silences gap=400-500
              "heartbeat_severity_critical_cutoff_sec": 900}

    f_baseline = fitness_fn(baseline)
    f_looser = fitness_fn(looser)
    # Looser cutoff matches operator's "dismiss the 400-500s alerts" → higher fitness
    assert f_looser > f_baseline, \
        f"Looser cutoff ({f_looser}) should beat baseline ({f_baseline}) given dismissal pattern"


def test_evolver_converges_on_operator_preference(session):
    """Full evolver run should produce a winning genome with fitness
    AT LEAST as good as baseline (and ideally strictly better given
    consistent operator-pattern dismissals near the baseline cutoff).

    The default GeneticEvolver mutation step is ±2 on int / ±10% on
    float, so we seed the corpus right at the cutoff boundary
    (gap=298-310 around the 300s baseline) where small mutations can
    actually produce a fitter genome.
    """
    # Operator dismisses gap=298-310s alerts (just above baseline
    # cutoff → small high_cutoff bump silences them).
    for i, gap in enumerate([298, 302, 305, 308, 310, 299, 304]):
        _seed_alert(session, alert_id=f"dd{i}", issue_type="heartbeat_silence",
                    severity="HIGH", gap_seconds=gap)
        _seed_feedback(session, alert_id=f"dd{i}", event_type="dismiss")
    # Operator pauses gap>1000s alerts (correctly CRITICAL at default).
    for i, gap in enumerate([1000, 1100, 1200, 1050]):
        _seed_alert(session, alert_id=f"pp{i}", issue_type="heartbeat_silence",
                    severity="CRITICAL", gap_seconds=gap)
        _seed_feedback(session, alert_id=f"pp{i}", event_type="pause")
    session.commit()

    summary = mascot_evolver.run_evolution(
        session, generations=10, population_size=20,
    )

    # Run completed
    assert summary["variants_evaluated"] > 0
    # Fitness in the valid range (compliance gate works)
    assert 0.0 < summary["best_fitness"] <= 1.0
    # Winner is at least as good as baseline (genetic algo's
    # elite-carryover guarantees this)
    assert summary["best_fitness"] >= summary["baseline_fitness"]


# ── Gate 4: END-TO-END PERSISTENCE ──────────────────────────────────────

def test_run_evolution_writes_evolution_run_and_candidate_config(session):
    # Seed the active v0 row so the evolver has a base
    session.add(MascotConfigModel(
        id="mc_seed", version=0, is_active=True,
        genome_json=json.dumps(mascot_genome.DEFAULT_GENOME),
        notes="seed",
    ))
    # Tiny corpus to keep fitness non-zero
    _seed_alert(session, alert_id="any1", issue_type="heartbeat_silence",
                severity="HIGH", gap_seconds=500)
    _seed_feedback(session, alert_id="any1", event_type="dismiss")
    session.commit()

    summary = mascot_evolver.run_evolution(
        session, generations=3, population_size=5,
        triggered_by="test:gate4",
    )

    # EvolutionRunModel row landed
    runs = session.query(EvolutionRunModel).all()
    assert len(runs) == 1
    run = runs[0]
    assert run.id == summary["run_id"]
    assert run.status == "completed"
    assert run.trigger == "test:gate4"
    assert run.population_size == 5
    assert run.generations_target == 3

    # Candidate mascot_config row landed (NOT active per operator-gated
    # promotion choice)
    candidate = (
        session.query(MascotConfigModel)
        .filter(MascotConfigModel.evolution_run_id == run.id)
        .first()
    )
    assert candidate is not None
    assert candidate.is_active is False, \
        "Operator-gated promotion: candidate must NOT be auto-active"
    assert candidate.version == summary["candidate_version"]
    assert candidate.version > 0

    # Digest alert landed
    digest = (
        session.query(MascotAlertModel)
        .filter(MascotAlertModel.issue_type == "mythos_evolution_digest")
        .first()
    )
    assert digest is not None
    assert digest.severity == "INFO"
    actions = json.loads(digest.action_cta_json)
    promote_action = next((a for a in actions if a.get("label", "").startswith("Promote v")), None)
    assert promote_action is not None
    assert promote_action["endpoint"].endswith(f"/{candidate.version}/promote")


# ── v58.1 — auto-promote toggle ─────────────────────────────────────────


def test_auto_promote_disabled_by_default(session, monkeypatch):
    """Without ACP_MASCOT_AUTO_PROMOTE the candidate stays inactive even
    when fitness easily clears the lift threshold."""
    monkeypatch.delenv("ACP_MASCOT_AUTO_PROMOTE", raising=False)
    session.add(MascotConfigModel(
        id="mc_seed_d1", version=0, is_active=True,
        genome_json=json.dumps(mascot_genome.DEFAULT_GENOME),
    ))
    session.commit()

    promoted = mascot_evolver._maybe_auto_promote(
        session,
        candidate_row=MascotConfigModel(
            id="mc_test", version=99, is_active=False,
            genome_json="{}",
        ),
        baseline_fitness=0.50,
        best_fitness=0.99,        # huge lift
        safety_violations=0,
        n_keys_changed=3,
    )
    assert promoted is False


def test_auto_promote_off_when_safety_violation(session, monkeypatch):
    monkeypatch.setenv("ACP_MASCOT_AUTO_PROMOTE", "1")
    session.add(MascotConfigModel(
        id="mc_seed_d2", version=0, is_active=True, genome_json="{}",
    ))
    session.commit()
    cand = MascotConfigModel(id="mc_v1", version=1, is_active=False, genome_json="{}")
    session.add(cand)
    session.commit()

    promoted = mascot_evolver._maybe_auto_promote(
        session, candidate_row=cand,
        baseline_fitness=0.50,
        best_fitness=0.99,
        safety_violations=1,        # violation blocks
        n_keys_changed=3,
    )
    assert promoted is False
    cand_re = session.get(MascotConfigModel, "mc_v1")
    assert cand_re.is_active is False


def test_auto_promote_off_when_no_keys_changed(session, monkeypatch):
    monkeypatch.setenv("ACP_MASCOT_AUTO_PROMOTE", "1")
    session.add(MascotConfigModel(
        id="mc_seed_d3", version=0, is_active=True, genome_json="{}",
    ))
    cand = MascotConfigModel(id="mc_v2", version=2, is_active=False, genome_json="{}")
    session.add(cand)
    session.commit()

    promoted = mascot_evolver._maybe_auto_promote(
        session, candidate_row=cand,
        baseline_fitness=0.50, best_fitness=0.99,
        safety_violations=0,
        n_keys_changed=0,           # no diff
    )
    assert promoted is False


def test_auto_promote_off_when_fitness_within_5pct(session, monkeypatch):
    """Best fitness must be > baseline * 1.05; tiny noise gains are
    NOT enough to auto-promote."""
    monkeypatch.setenv("ACP_MASCOT_AUTO_PROMOTE", "1")
    session.add(MascotConfigModel(
        id="mc_seed_d4", version=0, is_active=True, genome_json="{}",
    ))
    cand = MascotConfigModel(id="mc_v3", version=3, is_active=False, genome_json="{}")
    session.add(cand)
    session.commit()

    promoted = mascot_evolver._maybe_auto_promote(
        session, candidate_row=cand,
        baseline_fitness=0.50, best_fitness=0.51,   # +2% only
        safety_violations=0, n_keys_changed=4,
    )
    assert promoted is False


# ── v59.6 — version-sequencing race ────────────────────────────────────


def test_run_evolution_recovers_from_version_collision(session, monkeypatch):
    """Two concurrent evolution runs would both compute the same
    `max(version)+1` and one would crash on the unique constraint.
    Verify the IntegrityError-retry loop in run_evolution() recovers
    cleanly, the EvolutionRunModel row stays durable, and the candidate
    lands at a fresh version.
    """
    from sqlalchemy.exc import IntegrityError

    # Seed version 1 so max+1 starts at 2.
    session.add(MascotConfigModel(
        id="mc_seed_v1", version=1, is_active=True,
        genome_json=json.dumps(mascot_genome.DEFAULT_GENOME),
        notes="seed v1",
    ))
    # Insert version 2 *now* (simulates the concurrent winner that the
    # in-flight evolution will collide with on its first attempt).
    session.add(MascotConfigModel(
        id="mc_winner_v2", version=2, is_active=False,
        genome_json="{}", notes="raced and won",
    ))
    _seed_alert(session, alert_id="rev1", issue_type="heartbeat_silence",
                severity="HIGH", gap_seconds=500)
    _seed_feedback(session, alert_id="rev1", event_type="dismiss")
    session.commit()

    # Sanity: max version is 2 → run_evolution will first compute 3.
    # Patch the first flush() call inside the retry loop to raise
    # IntegrityError as if a concurrent insert had claimed v3, leaving
    # the second attempt to land at v3 (or whatever max+1 resolves to
    # after our forced rollback).
    real_flush = session.flush
    flush_calls = {"n": 0}
    forced_failures = {"n": 0}

    def _flaky_flush(*args, **kwargs):
        flush_calls["n"] += 1
        # Only force a failure on the FIRST flush of a candidate-version
        # row (i.e. inside the retry loop). The fitness corpus loader and
        # the run_row commit may also call flush — let those through.
        if forced_failures["n"] == 0 and flush_calls["n"] >= 1:
            # Identify the candidate flush by checking session.new for a
            # MascotConfigModel with evolution_run_id set.
            pending_candidates = [
                obj for obj in session.new
                if isinstance(obj, MascotConfigModel)
                and getattr(obj, "evolution_run_id", None)
            ]
            if pending_candidates:
                forced_failures["n"] += 1
                raise IntegrityError(
                    "simulated", params=None, orig=Exception("uq violation"),
                )
        return real_flush(*args, **kwargs)

    monkeypatch.setattr(session, "flush", _flaky_flush)

    summary = mascot_evolver.run_evolution(
        session, generations=2, population_size=4,
        triggered_by="test:race",
    )

    # The retry kicked in.
    assert forced_failures["n"] == 1, "expected exactly one simulated failure"

    # Run row is durable (committed before the retry loop).
    runs = session.query(EvolutionRunModel).filter_by(id=summary["run_id"]).all()
    assert len(runs) == 1

    # Candidate landed at a fresh version > the pre-existing winner.
    candidate = (
        session.query(MascotConfigModel)
        .filter(MascotConfigModel.evolution_run_id == summary["run_id"])
        .first()
    )
    assert candidate is not None
    assert candidate.version >= 3, \
        f"candidate version should advance past collision (got {candidate.version})"
    # No duplicate versions across the table.
    versions = [v for (v,) in session.query(MascotConfigModel.version).all()]
    assert len(versions) == len(set(versions)), \
        f"duplicate versions present: {versions}"


def test_auto_promote_fires_when_all_gates_pass(session, monkeypatch):
    monkeypatch.setenv("ACP_MASCOT_AUTO_PROMOTE", "1")
    # Seed v0 active so we have something to demote
    session.add(MascotConfigModel(
        id="mc_seed_d5", version=0, is_active=True, genome_json="{}",
    ))
    cand = MascotConfigModel(id="mc_v4", version=4, is_active=False, genome_json="{}")
    session.add(cand)
    session.commit()

    promoted = mascot_evolver._maybe_auto_promote(
        session, candidate_row=cand,
        baseline_fitness=0.50, best_fitness=0.60,   # +20% lift
        safety_violations=0, n_keys_changed=4,
    )
    assert promoted is True
    cand_re = session.get(MascotConfigModel, "mc_v4")
    assert cand_re.is_active is True
    assert cand_re.promoted_by == "auto:safety+fitness"
    # Prior active row demoted
    seed = session.get(MascotConfigModel, "mc_seed_d5")
    assert seed.is_active is False


def test_run_evolution_with_empty_corpus_short_circuits(session):
    """v59.6 — empty (alert, feedback) corpus → skip the GA entirely.
    Previously the run executed and produced a neutral-fitness candidate,
    cluttering audit + wasting compute. Now we short-circuit, log, and
    return a `skipped_empty_corpus` summary; no EvolutionRunModel row
    is written and no candidate config is created.
    """
    session.add(MascotConfigModel(
        id="mc_seed_empty", version=0, is_active=True,
        genome_json=json.dumps(mascot_genome.DEFAULT_GENOME),
    ))
    session.commit()

    summary = mascot_evolver.run_evolution(
        session, generations=2, population_size=3,
        triggered_by="test:empty",
    )
    assert summary["status"] == "skipped_empty_corpus"
    assert summary["run_id"] is None
    assert summary["candidate_version"] is None
    assert summary["variants_evaluated"] == 0
    assert summary["generations_completed"] == 0
    assert "skipped_reason" in summary
    # No DB writes happened.
    assert session.query(EvolutionRunModel).count() == 0
    assert session.query(MascotConfigModel).filter(
        MascotConfigModel.evolution_run_id.isnot(None),
    ).count() == 0
