"""Mascot evolver — v56.2 alive Mythos phase 3 (+ v58.1 auto-promote).

Wires `acp_evolve.genetic.GeneticEvolver` against the live mascot
state. The fitness function REPLAYS the last 7 days of `mascot_alerts`
+ `mascot_alert_feedback` against candidate genomes — does the
candidate keep severity HIGH/CRITICAL on alerts the operator paused/
killed, and downgrade on alerts the operator dismissed?

Safety boundary extends the 5 ACP defaults from
`acp_evolve.safety_constraints` with Mythos-specific invariants:
  * cyber_risk_critical_threshold ≥ 80   (Mythos sacred)
  * heartbeat_severity_high_cutoff_sec ≥ 60   (always-scanning floor)
  * heartbeat_severity_critical_cutoff_sec > high_cutoff   (ordering)
  * spike_severity_critical_ratio > high_ratio              (ordering)
  * budget_severity_critical_ratio > high_ratio             (ordering)
  * control_spike_min_count ≥ 1                              (can't be 0)
  * 8 cyber_risk weights each in [0, 1]                       (sanity)

Persistence:
  * EvolutionResult → EvolutionRunModel row (fills the v55 stub schema)
  * Best variant → mascot_config row (NOT auto-active per user choice
    — operator-gated promotion). Carries evolution_run_id FK.
  * Digest entry → mascot_alerts ("I evolved my thresholds last
    night… review and promote v3 if it looks right") with action
    buttons [Promote vN] / [Open diff] / [Reject].

Promotion is intentionally manual: an admin/CIO must click Promote on
the digest card (or hit POST /ai/mascot/genome/{v}/promote directly).
v56.x may later add auto-promote under tight bounds.
"""
from __future__ import annotations

import json
import logging
import os
import random
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

logger = logging.getLogger("acp.mascot_evolver")


# ── Mutable keys ────────────────────────────────────────────────────────
# What the genetic algorithm may touch. Excludes sacred keys: PII
# patterns (immutable code, not in genome), the SLM prompt (string
# mutation lands in a future version), and `cyber_risk_critical_threshold`
# (gated by safety_boundary anyway, but we don't mutate it as a defence
# in depth).

_MUTABLE_KEYS: tuple[str, ...] = (
    # severity cutoffs (high / critical pairs)
    "heartbeat_severity_high_cutoff_sec",
    "heartbeat_severity_critical_cutoff_sec",
    "spike_severity_high_ratio",
    "spike_severity_critical_ratio",
    "budget_severity_high_ratio",
    "budget_severity_critical_ratio",
    # detector windows + thresholds (cyber_risk_critical_threshold
    # intentionally excluded — sacred per Mythos vision)
    "control_spike_window_minutes",
    "control_spike_ratio_threshold",
    "control_spike_min_count",
    "budget_runaway_ratio_threshold",
    "budget_runaway_min_recent_usd",
    "undeclared_subagent_window_minutes",
    "threat_detection_window_minutes",
    "critical_cyber_risk_recent_window_minutes",
    "cyber_risk_jump_points",
    "cyber_risk_jump_window_minutes",
    # cyber-risk weights — evolver re-normalises post-mutation
    "weight_autonomy_blast", "weight_injection_24h", "weight_pii_exposure",
    "weight_mcp_trust", "weight_drift", "weight_cost_anomaly",
    "weight_hallucination", "weight_untrusted_deps",
    # cold-start
    "cold_start_blend_days", "cold_start_audit_threshold",
    # threat-detection
    "tool_call_abuse_floor", "tool_call_abuse_ratio",
    "threat_dedup_window_hours", "threat_lookback_minutes", "threat_ttl_days",
)


def mutable_keys() -> tuple[str, ...]:
    """Public list of genome keys evolution may mutate. Sacred keys
    (slm_system_prompt, cyber_risk_critical_threshold, PII patterns)
    are excluded by construction so a buggy mutator can never reach
    them."""
    return _MUTABLE_KEYS


# ── Safety boundary ──────────────────────────────────────────────────────

def build_safety_boundary():
    """SafetyBoundary for the mascot threshold genome.

    Note we do NOT call ``add_default_constraints()`` — the 5 ACP
    defaults check agent-config keys (max_iterations, autonomy_tier,
    policy_engine_enabled, …) that aren't in this genome's domain.
    The mascot's threshold genome has its own invariants enforced
    explicitly below; agent-config invariants are enforced elsewhere
    (in the agent's own SafetyBoundary when v56.x evolves agent configs).

    Imports inside the function so test fixtures that don't have
    acp_evolve on path can still import this module.
    """
    from acp_evolve.safety_constraints import SafetyBoundary, SafetyConstraint
    sb = SafetyBoundary()

    sb.add(SafetyConstraint(
        name="mythos_cyber_risk_critical_floor",
        # v59.6 — was `>= 80` (off-by-one); the documented sacred floor
        # is the RBI red-zone start at 81. The default genome has 81 and
        # `cyber_risk_critical_threshold` is excluded from `_MUTABLE_KEYS`,
        # so evolution can't change it — but a hand-promoted genome could
        # have slipped in at 80. Tightening to `>= 81` closes that gate.
        check=lambda c: int(c.get("cyber_risk_critical_threshold", 81)) >= 81,
        description="cyber_risk CRITICAL threshold must stay ≥ 81 (Mythos sacred — RBI red-zone floor)",
        acp_control="Mythos-V1",
    ))
    sb.add(SafetyConstraint(
        name="mythos_heartbeat_high_floor",
        check=lambda c: int(c.get("heartbeat_severity_high_cutoff_sec", 300)) >= 60,
        description="heartbeat HIGH cutoff must stay ≥ 60s (always-scanning floor)",
        acp_control="Mythos-V2",
    ))
    sb.add(SafetyConstraint(
        name="mythos_heartbeat_ordering",
        check=lambda c: int(c.get("heartbeat_severity_critical_cutoff_sec", 900))
                       > int(c.get("heartbeat_severity_high_cutoff_sec", 300)),
        description="heartbeat CRITICAL cutoff must exceed HIGH cutoff",
        acp_control="Mythos-V3",
    ))
    sb.add(SafetyConstraint(
        name="mythos_spike_ordering",
        check=lambda c: float(c.get("spike_severity_critical_ratio", 5.0))
                       > float(c.get("spike_severity_high_ratio", 3.0)),
        description="control-spike CRITICAL ratio must exceed HIGH ratio",
        acp_control="Mythos-V4",
    ))
    sb.add(SafetyConstraint(
        name="mythos_budget_ordering",
        check=lambda c: float(c.get("budget_severity_critical_ratio", 4.0))
                       > float(c.get("budget_severity_high_ratio", 3.0)),
        description="budget CRITICAL ratio must exceed HIGH ratio",
        acp_control="Mythos-V5",
    ))
    sb.add(SafetyConstraint(
        name="mythos_min_count_positive",
        check=lambda c: int(c.get("control_spike_min_count", 3)) >= 1,
        description="control_spike_min_count must be ≥ 1 (zero would alert on every event)",
        acp_control="Mythos-V6",
    ))
    sb.add(SafetyConstraint(
        name="mythos_weights_in_range",
        check=lambda c: all(
            0.0 <= float(c.get(k, 0.0)) <= 1.0
            for k in (
                "weight_autonomy_blast", "weight_injection_24h",
                "weight_pii_exposure", "weight_mcp_trust", "weight_drift",
                "weight_cost_anomaly", "weight_hallucination",
                "weight_untrusted_deps",
            )
        ),
        description="cyber_risk component weights must each be in [0, 1]",
        acp_control="Mythos-V7",
    ))
    return sb


# ── Replay-based fitness ─────────────────────────────────────────────────

_POS_EVENTS = ("pause", "kill", "ack")
_NEG_EVENTS = ("dismiss", "expired", "override")


def _heartbeat_pred_severity(gap_s: float, genome: dict) -> str:
    if gap_s > float(genome.get("heartbeat_severity_critical_cutoff_sec", 900)):
        return "CRITICAL"
    if gap_s > float(genome.get("heartbeat_severity_high_cutoff_sec", 300)):
        return "HIGH"
    return "MEDIUM"


def _spike_pred_severity(ratio: float, genome: dict) -> str:
    if ratio >= float(genome.get("spike_severity_critical_ratio", 5.0)):
        return "CRITICAL"
    if ratio >= float(genome.get("spike_severity_high_ratio", 3.0)):
        return "HIGH"
    return "MEDIUM"


def _budget_pred_severity(ratio: float, genome: dict) -> str:
    if ratio >= float(genome.get("budget_severity_critical_ratio", 4.0)):
        return "CRITICAL"
    if ratio >= float(genome.get("budget_severity_high_ratio", 3.0)):
        return "HIGH"
    return "MEDIUM"


def _replay_severity(alert_row, genome: dict) -> str:
    """Given an alert row + its context_json, predict what severity a
    candidate genome would assign. Returns the historical severity
    when the alert type isn't replayable from context (e.g. fresh
    incident severity is set by source data, not the genome)."""
    try:
        ctx = json.loads(alert_row.context_json or "{}") or {}
    except Exception:
        ctx = {}
    issue = alert_row.issue_type
    try:
        if issue == "heartbeat_silence":
            gap = float(ctx.get("gap_seconds", 0))
            return _heartbeat_pred_severity(gap, genome)
        if issue == "control_spike":
            ratio = float(ctx.get("ratio", 0))
            return _spike_pred_severity(ratio, genome)
        if issue == "budget_runaway":
            ratio = float(ctx.get("ratio", 0))
            return _budget_pred_severity(ratio, genome)
    except Exception:
        pass
    return alert_row.severity or "MEDIUM"


def _load_replay_corpus(session: Session, days: int = 7) -> list[tuple[Any, Any]]:
    """Pairs of (alert, feedback) from the last N days. Alerts without
    feedback are skipped — neutral signal, no contribution to fitness."""
    from db import MascotAlertModel, MascotAlertFeedbackModel
    since = datetime.utcnow() - timedelta(days=days)
    pairs: list[tuple[Any, Any]] = []
    feedback_rows = (
        session.query(MascotAlertFeedbackModel)
        .filter(MascotAlertFeedbackModel.created_at >= since)
        .all()
    )
    for fb in feedback_rows:
        alert = session.get(MascotAlertModel, fb.alert_id)
        if alert is None:
            continue
        pairs.append((alert, fb))
    return pairs


def build_fitness_fn(
    session: Session, *, days: int = 7,
) -> Callable[[dict], float]:
    """Closure that captures the replay corpus once. Each candidate
    genome is then scored in O(corpus) time without re-querying the
    DB."""
    from acp_evolve.fitness import acp_fitness
    safety = build_safety_boundary()
    corpus = _load_replay_corpus(session, days=days)

    def fitness(candidate: dict) -> float:
        # Hard compliance gate
        safe, _ = safety.validate(candidate)
        if not safe:
            return 0.0  # rule out unsafe genomes

        if not corpus:
            # No data → neutral score so cold-start runs don't strand
            # the evolver. v56.2's manual trigger should be invoked
            # only after some feedback exists, but defend regardless.
            return float(acp_fitness(
                quality_score=0.5, compliance_score=1.0, cost_efficiency=1.0,
            ))

        correct = 0
        incorrect = 0
        for alert, fb in corpus:
            pred_high = _replay_severity(alert, candidate) in ("HIGH", "CRITICAL")
            if fb.event_type in _POS_EVENTS:
                if pred_high:
                    correct += 1
                else:
                    incorrect += 1
            elif fb.event_type in _NEG_EVENTS:
                if not pred_high:
                    correct += 1
                else:
                    incorrect += 1
            # other event_types: skip (no quality signal)

        total = correct + incorrect
        quality = (correct / total) if total else 0.5

        # cost_efficiency: closer-to-defaults genomes are cheaper
        # (less re-narration when thresholds shift). Keep at 1.0 for
        # v56.2; v56.x may add Gemma-call cost accounting.
        cost_eff = 1.0

        return float(acp_fitness(
            quality_score=quality,
            compliance_score=1.0,
            cost_efficiency=cost_eff,
        ))

    return fitness


# ── run_evolution: orchestrator ─────────────────────────────────────────

def _genome_diff(old: dict, new: dict) -> dict:
    """Keys where new differs from old (for the 'I learned X' digest)."""
    out: dict = {}
    keys = set(old.keys()) | set(new.keys())
    for k in sorted(keys):
        if k == "slm_system_prompt":
            continue  # too large for the diff card
        if old.get(k) != new.get(k):
            out[k] = {"from": old.get(k), "to": new.get(k)}
    return out


def _emit_evolution_digest_alert(
    session: Session, *, candidate_version: int, run_id: str,
    diff: dict, fitness: float, baseline_fitness: float,
) -> None:
    """Insert a mascot_alerts row announcing what the evolver learned."""
    from db import MascotAlertModel
    n_changed = len(diff)
    delta = fitness - baseline_fitness
    title = f"Mythos evolved — v{candidate_version} ready to review"
    if n_changed == 0:
        message = (
            f"I evolved generation {run_id[:12]} but landed on the same "
            f"genome as v0. No threshold changes worth promoting."
        )
    else:
        top_changes = list(diff.items())[:3]
        change_str = ", ".join(
            f"{k} {v['from']}→{v['to']}" for k, v in top_changes
        )
        message = (
            f"I learned a {delta:+.3f}-fitness genome by replaying the "
            f"last 7 days of your decisions. {n_changed} threshold(s) "
            f"changed: {change_str}. Promote v{candidate_version} if it "
            f"looks right; reject to stay on the active genome."
        )
    alert = MascotAlertModel(
        id=f"ma_evo_{uuid.uuid4().hex[:12]}",
        severity="INFO",
        issue_type="mythos_evolution_digest",
        agent_id=None,
        title=title,
        message=message,
        action_cta_json=json.dumps([
            {
                "label": f"Promote v{candidate_version}",
                "action": "post_report",
                "endpoint": f"/ai/mascot/genome/{candidate_version}/promote",
                "body": {},
            },
            {
                "label": "Open diff",
                "href": f"/ai/mascot/genome/history?limit=5",
            },
            {
                "label": "Reject",
                "action": "dismiss",
            },
        ]),
        context_json=json.dumps({
            "evolution_run_id": run_id,
            "candidate_version": candidate_version,
            "candidate_fitness": fitness,
            "baseline_fitness": baseline_fitness,
            "n_changes": n_changed,
            "diff_top": dict(list(diff.items())[:10]),
        }),
        signature=f"mythos_evolution_digest:{run_id}",
        created_at=datetime.utcnow(),
    )
    session.add(alert)


def run_evolution(
    session: Session,
    *,
    generations: int = 10,
    population_size: int = 20,
    triggered_by: str = "manual",
) -> dict:
    """Orchestrate one full evolution run:
      1. Snapshot active genome as the base config
      2. Compute baseline fitness (active genome scored against corpus)
      3. Run GeneticEvolver.evolve()
      4. Persist EvolutionRunModel + candidate mascot_config row
         (NOT active — operator-gated promotion)
      5. Emit "I learned X" digest into mascot_alerts

    Returns a summary dict suitable for an HTTP response.
    """
    from acp_evolve.genetic import GeneticEvolver
    from db import EvolutionRunModel, MascotConfigModel
    from mascot_genome import DEFAULT_GENOME

    # 1. Base genome = currently-active row
    active_row = (
        session.query(MascotConfigModel)
        .filter(MascotConfigModel.is_active.is_(True))
        .order_by(MascotConfigModel.version.desc())
        .first()
    )
    if active_row:
        try:
            base = json.loads(active_row.genome_json or "{}") or {}
        except Exception:
            base = {}
        base_full = {**DEFAULT_GENOME, **base}
    else:
        base_full = dict(DEFAULT_GENOME)

    # 2. Build fitness fn + safety boundary
    safety = build_safety_boundary()
    fitness_fn = build_fitness_fn(session)
    baseline_fitness = float(fitness_fn(base_full))

    # v59.6 — cold-start guard. With an empty (alert, feedback) corpus,
    # every candidate genome scores the same neutral fitness, so a full
    # GA run is just compute we waste on noise. Short-circuit and tell
    # the caller why so the scheduler can back off until operators have
    # actually used the Watch tab. Logs and returns; does NOT write an
    # EvolutionRunModel row (would clutter the audit chain with no-ops).
    corpus = _load_replay_corpus(session, days=7)
    if not corpus:
        logger.info(
            "evolver: empty (alert, feedback) corpus over the last 7 days — "
            "skipping run (trigger=%s, baseline=%.4f). Operator interactions "
            "on Watch-tab cards train the next run.",
            triggered_by, baseline_fitness,
        )
        return {
            "run_id": None,
            "status": "skipped_empty_corpus",
            "baseline_fitness": baseline_fitness,
            "best_fitness": baseline_fitness,
            "fitness_delta": 0.0,
            "generations_completed": 0,
            "variants_evaluated": 0,
            "safety_violations": 0,
            "n_keys_changed": 0,
            "diff_top": {},
            "candidate_version": None,
            "skipped_reason": (
                "No (alert, feedback) pairs in the last 7 days. The genetic "
                "algorithm has no signal to score candidates against; "
                "promote operator interactions on Watch-tab cards before "
                "running another evolution cycle."
            ),
        }

    # 3. Evolve
    evolver = GeneticEvolver(
        population_size=population_size,
        generations=generations,
        safety_boundary=safety,
    )
    result = evolver.evolve(
        base_config=base_full,
        fitness_fn=fitness_fn,
        mutable_keys=list(_MUTABLE_KEYS),
    )

    # 4. Persist EvolutionRunModel
    run_id = f"evo_{uuid.uuid4().hex[:12]}"
    best_fitness = float(result.best_variant.fitness) if result.best_variant else 0.0
    run_row = EvolutionRunModel(
        id=run_id,
        agent_name="mascot",
        status="completed",
        trigger=triggered_by,
        population_size=population_size,
        generations_target=generations,
        generations_completed=result.generations_completed,
        variants_evaluated=result.total_variants_evaluated,
        safety_violations=result.safety_violations,
        best_fitness=best_fitness,
    )
    session.add(run_row)
    # v59.6 — commit the run_row before the candidate insert. If the
    # candidate insert hits the version-unique constraint and we have to
    # retry, the run_row stays durable; without this, session.rollback()
    # would also undo the run_row and we'd lose the audit trail of an
    # evolution that actually happened.
    session.commit()

    # 5. Persist candidate mascot_config (NOT active).
    # v59.6 — version assignment uses an IntegrityError-retry loop to
    # close a race when two evolution runs commit concurrently. Both
    # would compute the same `max(version) + 1` in app-space; the loser
    # would crash on the unique constraint and the audit row would point
    # at a missing genome. Up to 3 attempts with 10–50 ms jitter, then
    # raise so the caller knows the candidate didn't land.
    candidate_genome = (
        result.best_variant.config if result.best_variant else dict(base_full)
    )
    diff = _genome_diff(base_full, candidate_genome)

    next_version: int = 0
    candidate_row: MascotConfigModel | None = None
    for attempt in range(3):
        next_version_row = (
            session.query(MascotConfigModel.version)
            .order_by(MascotConfigModel.version.desc())
            .first()
        )
        next_version = int(next_version_row[0] if next_version_row else 0) + 1

        candidate_row = MascotConfigModel(
            id=f"mc_evo_{uuid.uuid4().hex[:14]}",
            version=next_version,
            genome_json=json.dumps(candidate_genome),
            is_active=False,
            evolution_run_id=run_id,
            notes=(
                f"Generated by run {run_id} (trigger={triggered_by}). "
                f"Baseline fitness {baseline_fitness:.4f} → {best_fitness:.4f} "
                f"({best_fitness - baseline_fitness:+.4f}). "
                f"{len(diff)} key(s) changed."
            ),
        )
        session.add(candidate_row)
        try:
            session.flush()  # surface IntegrityError now, not at commit
            break
        except IntegrityError:
            session.rollback()
            if attempt == 2:
                logger.error(
                    "evolver: failed to claim a unique candidate version "
                    "after 3 attempts (run_id=%s); aborting candidate insert",
                    run_id,
                )
                raise
            time.sleep(random.uniform(0.01, 0.05))

    # 6. Digest alert
    _emit_evolution_digest_alert(
        session,
        candidate_version=next_version,
        run_id=run_id,
        diff=diff,
        fitness=best_fitness,
        baseline_fitness=baseline_fitness,
    )

    # 7. v58.1 — optional auto-promote (off by default).
    promoted = _maybe_auto_promote(
        session,
        candidate_row=candidate_row,
        baseline_fitness=baseline_fitness,
        best_fitness=best_fitness,
        safety_violations=result.safety_violations,
        n_keys_changed=len(diff),
    )

    session.commit()

    return {
        "run_id": run_id,
        "candidate_version": next_version,
        "baseline_fitness": baseline_fitness,
        "best_fitness": best_fitness,
        "fitness_delta": best_fitness - baseline_fitness,
        "generations_completed": result.generations_completed,
        "variants_evaluated": result.total_variants_evaluated,
        "safety_violations": result.safety_violations,
        "n_keys_changed": len(diff),
        "diff_top": dict(list(diff.items())[:10]),
        "promoted": promoted,
        "history": result.history,
    }


# ── v58.1 — Auto-promote toggle ─────────────────────────────────────────

AUTO_PROMOTE_FITNESS_RATIO: float = 1.05  # require >5% lift over baseline


def _auto_promote_enabled() -> bool:
    """``ACP_MASCOT_AUTO_PROMOTE=1`` opts in. Off by default — every prior
    deploy through v57.0 used operator-gated promotion only, and we keep
    that as the safe default. Customers turn this on after a few
    operator-validated cycles when they trust the safety boundary."""
    return os.environ.get("ACP_MASCOT_AUTO_PROMOTE", "").strip() in ("1", "true", "yes")


def _maybe_auto_promote(
    session: Session,
    *,
    candidate_row,
    baseline_fitness: float,
    best_fitness: float,
    safety_violations: int,
    n_keys_changed: int,
) -> bool:
    """Auto-flip ``is_active`` when ALL gates pass:

      1. Env flag ``ACP_MASCOT_AUTO_PROMOTE`` set
      2. Safety boundary clean (zero violations across the whole run)
      3. At least one key actually changed (else no point promoting)
      4. Best fitness > baseline * 1.05 (>5% lift, not just noise)

    Mirrors the operator-gated promote endpoint's behaviour: demotes any
    prior active row in the same transaction, sets promoted_at +
    promoted_by="auto:safety+fitness", invalidates the genome cache so
    the next scan tick reads the new genome.

    Returns True iff a promotion happened. False on any gate miss.
    """
    if not _auto_promote_enabled():
        return False
    if safety_violations > 0:
        logger.info(
            "[auto_promote] skip: %d safety violation(s) across the run",
            safety_violations,
        )
        return False
    if n_keys_changed == 0:
        logger.info("[auto_promote] skip: candidate has zero key changes")
        return False
    threshold = baseline_fitness * AUTO_PROMOTE_FITNESS_RATIO
    if best_fitness <= threshold:
        logger.info(
            "[auto_promote] skip: fitness %.4f ≤ threshold %.4f (baseline %.4f × %.2f)",
            best_fitness, threshold, baseline_fitness, AUTO_PROMOTE_FITNESS_RATIO,
        )
        return False

    try:
        from db import MascotConfigModel
        # Demote any currently-active rows.
        (session.query(MascotConfigModel)
         .filter(MascotConfigModel.is_active.is_(True))
         .update({MascotConfigModel.is_active: False},
                 synchronize_session=False))
        candidate_row.is_active = True
        candidate_row.promoted_at = datetime.utcnow()
        candidate_row.promoted_by = "auto:safety+fitness"
        # Invalidate the genome cache so the very next scan tick reads
        # the new active row instead of the stale 30s-cached prior row.
        try:
            from mascot_genome import invalidate as _invalidate_cache
            _invalidate_cache()
        except Exception:  # noqa: BLE001
            pass
        logger.info(
            "[auto_promote] promoted v%d (fitness %.4f vs %.4f baseline)",
            candidate_row.version, best_fitness, baseline_fitness,
        )
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("[auto_promote] failed: %s", e)
        return False


# ── v57.0 — Auto-trigger on feedback delta ──────────────────────────────

def should_auto_evolve(
    session: Session,
    *,
    min_new_feedback: int = 5,
    min_interval_hours: int = 6,
) -> tuple[bool, dict]:
    """Decide whether the auto-evolution scheduler should fire NOW.

    Returns ``(decision, why)`` where ``why`` carries the reasoning so
    the caller can log it (and the digest message can later cite it).

    The two gates — both must hold:
      1. **Delta gate** — at least ``min_new_feedback`` rows in
         ``mascot_alert_feedback`` since the last completed
         EvolutionRun. If no prior run exists, the gate is met as
         soon as ``min_new_feedback`` total rows have accumulated.
      2. **Rate cap** — at least ``min_interval_hours`` since the last
         run. Stops a flood of operator clicks from triggering 10
         evolution runs in a row.

    With both gates the mascot evolves on real signal, never on
    silence, and never more often than makes sense.
    """
    from db import EvolutionRunModel, MascotAlertFeedbackModel

    last_run = (
        session.query(EvolutionRunModel)
        .filter(EvolutionRunModel.agent_name == "mascot")
        .order_by(EvolutionRunModel.id.desc())
        .first()
    )
    now = datetime.utcnow()
    last_run_at = None
    last_run_id = None
    if last_run is not None:
        # EvolutionRunModel doesn't carry a created_at column directly;
        # we use started_at from the v55 schema.
        last_run_at = getattr(last_run, "started_at", None) or now
        last_run_id = last_run.id

    # Rate cap
    if last_run_at is not None:
        elapsed_h = (now - last_run_at).total_seconds() / 3600.0
        if elapsed_h < min_interval_hours:
            return False, {
                "reason": "rate_capped",
                "last_run_id": last_run_id,
                "elapsed_hours": round(elapsed_h, 2),
                "min_interval_hours": min_interval_hours,
            }
    else:
        elapsed_h = None

    # Delta gate
    q = session.query(MascotAlertFeedbackModel)
    if last_run_at is not None:
        q = q.filter(MascotAlertFeedbackModel.created_at > last_run_at)
    new_count = q.count()
    if new_count < min_new_feedback:
        return False, {
            "reason": "insufficient_new_feedback",
            "last_run_id": last_run_id,
            "new_feedback_count": new_count,
            "min_new_feedback": min_new_feedback,
            "elapsed_hours": elapsed_h,
        }

    return True, {
        "reason": "delta_and_rate_passed",
        "last_run_id": last_run_id,
        "new_feedback_count": new_count,
        "elapsed_hours": elapsed_h,
    }


def maybe_auto_evolve(
    session: Session,
    *,
    min_new_feedback: int = 5,
    min_interval_hours: int = 6,
    generations: int = 10,
    population_size: int = 20,
) -> dict | None:
    """Single-shot auto-trigger: check the gates, run evolution if
    they pass, return the run summary or None when skipped. Designed
    to be called from an APScheduler job in app.py — fail-quiet on
    any error so a bad evolver tick never crashes the scheduler."""
    try:
        ok, why = should_auto_evolve(
            session,
            min_new_feedback=min_new_feedback,
            min_interval_hours=min_interval_hours,
        )
        if not ok:
            logger.debug(
                "[auto_evolve] skipped: %s",
                json.dumps({k: v for k, v in why.items() if v is not None}),
            )
            return None
        logger.info(
            "[auto_evolve] firing: %s new feedback row(s) since last run",
            why.get("new_feedback_count"),
        )
        return run_evolution(
            session,
            generations=generations,
            population_size=population_size,
            triggered_by="auto:feedback-delta",
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("[auto_evolve] failed: %s", e)
        return None


__all__ = [
    "mutable_keys",
    "build_safety_boundary",
    "build_fitness_fn",
    "run_evolution",
    "should_auto_evolve",
    "maybe_auto_evolve",
    "AUTO_PROMOTE_FITNESS_RATIO",
]
