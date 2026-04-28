"""Mythos feedback capture — v56.0.

Every operator interaction on a Watch-tab alert is one row in
``mascot_alert_feedback``. The shape is then convertible to the
:class:`acp_evolve.rlhf.RewardModel` consumer format via
``to_reward_signals()`` so v56.2 (the genetic evolver) has a clean
upstream when it wakes up.

Reward mapping (REWARD_BY_EVENT):
  pause   → +0.5  (operator endorsed the alert by acting on it)
  kill    → +1.0  (strong endorsement — the alert flagged a real rogue)
  dismiss → -0.5  (operator triaged it as not actionable)
  expired → -0.3  (alert sat for 24h without any action — mild negative)

Reserved (not yet wired):
  ack    → +0.3  (lighter than pause; future surface)
  override → -1.0 (operator explicitly contradicted the recommendation)
  rating → custom (numeric scale 1-5 normalised to ±1)
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Iterable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

logger = logging.getLogger("acp.mascot_feedback")


# ── Reward mapping (RewardModel-compatible) ─────────────────────────────

REWARD_BY_EVENT: dict[str, float] = {
    "pause": 0.5,
    "kill": 1.0,
    "dismiss": -0.5,
    "expired": -0.3,
    "ack": 0.3,         # reserved — light positive
    "override": -1.0,   # reserved — strong negative
}

# `acp_evolve.rlhf.RewardModel.add_signals_from_feedback` only knows two
# vocabulary branches: "override" (always reward=-1.0) and "rating"
# (reward = (value-3)/2 on a 1-5 scale). To get nuanced rewards across
# our four signal types we map every event to "rating" with a value
# that produces the intended reward direction. The exact reward value
# the RewardModel computes is slightly coarser than `reward_for()`
# below (1-5 integer scale only goes ±1 at the extremes) — but the
# direction (positive vs negative) and the relative ordering are
# preserved. v56.2 can also call `reward_for()` directly when it wants
# the nuanced value.
RATING_BY_EVENT: dict[str, int] = {
    "pause": 4,     # → reward (4-3)/2 = +0.5
    "kill": 5,      # → reward (5-3)/2 = +1.0
    "ack": 4,       # → reward +0.5
    "dismiss": 2,   # → reward (2-3)/2 = -0.5
    "expired": 2,   # → reward -0.5  (slightly more negative than reward_for()'s -0.3)
    "override": 1,  # → reward (1-3)/2 = -1.0
}


VALID_EVENT_TYPES = frozenset(REWARD_BY_EVENT.keys())
EXPIRED_AFTER_SECONDS = 86400  # 24 h


def reward_for(event_type: str) -> float:
    """Numeric reward for an event type. Unknown types → 0.0."""
    return float(REWARD_BY_EVENT.get(event_type, 0.0))


# ── Public API ──────────────────────────────────────────────────────────

def record_feedback(
    session: Session,
    *,
    alert_id: str,
    event_type: str,
    operator_email: str | None = None,
    notes: str = "",
) -> dict:
    """Insert one feedback row, denormalising agent_id / issue_type /
    severity / bu / time_to_action_seconds from the originating alert
    so v56.2's evolver can score without joining mascot_alerts.

    Idempotent per (alert_id, event_type): if a row already exists for
    the pair, returns the existing row's dict instead of inserting a
    duplicate. Keeps double-clicks and frontend retries from skewing
    reward signal counts.
    """
    if event_type not in VALID_EVENT_TYPES:
        raise ValueError(f"unknown event_type {event_type!r}; expected one of {sorted(VALID_EVENT_TYPES)}")

    from db import MascotAlertFeedbackModel, MascotAlertModel

    # Cheap fast-path: most calls are first-writes, so check first.
    existing = (
        session.query(MascotAlertFeedbackModel)
        .filter(MascotAlertFeedbackModel.alert_id == alert_id)
        .filter(MascotAlertFeedbackModel.event_type == event_type)
        .first()
    )
    if existing:
        return existing.to_dict()

    alert = session.get(MascotAlertModel, alert_id)
    now = datetime.utcnow()
    if alert and alert.created_at:
        ttd = max(0, int((now - alert.created_at).total_seconds()))
    else:
        ttd = None

    ctx: dict = {}
    if alert and alert.context_json:
        try:
            import json
            ctx = json.loads(alert.context_json) or {}
        except Exception:
            ctx = {}

    row = MascotAlertFeedbackModel(
        id=f"maf_{uuid.uuid4().hex[:16]}",
        alert_id=alert_id,
        event_type=event_type,
        operator_email=operator_email,
        agent_id=(alert.agent_id if alert else None),
        issue_type=(alert.issue_type if alert else None),
        severity=(alert.severity if alert else None),
        bu=(ctx.get("bu") if isinstance(ctx, dict) else None) or None,
        time_to_action_seconds=ttd,
        notes=notes or "",
        created_at=now,
    )
    session.add(row)
    try:
        session.commit()
        return row.to_dict()
    except IntegrityError:
        # v59.6 — race lost: another concurrent insert beat us to the
        # UNIQUE(alert_id, event_type) constraint added in alembic 038.
        # Roll back this transaction and return the winner's row.
        session.rollback()
        winner = (
            session.query(MascotAlertFeedbackModel)
            .filter(MascotAlertFeedbackModel.alert_id == alert_id)
            .filter(MascotAlertFeedbackModel.event_type == event_type)
            .first()
        )
        if winner is None:
            # Shouldn't happen — IntegrityError without a winner row means
            # something other than our UNIQUE constraint is at play. Re-raise.
            raise
        return winner.to_dict()


def to_reward_signals(
    session: Session,
    *,
    since: datetime | None = None,
    limit: int = 500,
) -> list[dict]:
    """Convert recent feedback rows into the dict shape
    ``RewardModel.add_signals_from_feedback`` consumes.

    Filters to events with non-zero reward (i.e. all VALID_EVENT_TYPES;
    the "ack"/"override"/"rating" reserved set passes through cleanly
    once those event_types start being written).

    The output dict per row::

        {
          "decision_id": <alert_id>,
          "original_output": {issue_type, severity, agent_id, bu},
          "human_correction": {event_type, operator},
          "reward": float in [-1, 1],
          "feedback_type": "override"  # RewardModel branch
        }

    `since`: cutoff datetime (default 7 days ago — matches v56.2 fitness window).
    `limit`: cap rows returned; newest-first.
    """
    from db import MascotAlertFeedbackModel
    if since is None:
        since = datetime.utcnow() - timedelta(days=7)

    rows = (
        session.query(MascotAlertFeedbackModel)
        .filter(MascotAlertFeedbackModel.created_at >= since)
        .order_by(MascotAlertFeedbackModel.created_at.desc())
        .limit(max(1, min(int(limit), 10_000)))
        .all()
    )

    signals: list[dict] = []
    for r in rows:
        reward = reward_for(r.event_type)
        signals.append({
            "decision_id": r.alert_id,
            "original_output": {
                "issue_type": r.issue_type,
                "severity": r.severity,
                "agent_id": r.agent_id,
                "bu": r.bu,
            },
            "human_correction": {
                "event_type": r.event_type,
                "operator": r.operator_email,
                "time_to_action_seconds": r.time_to_action_seconds,
            },
            # Our own nuanced reward — read by anything that respects it.
            "reward": reward,
            # RewardModel.add_signals_from_feedback consumes these two:
            #   feedback_type="rating", value=int  → reward = (value-3)/2
            "feedback_type": "rating",
            "value": RATING_BY_EVENT.get(r.event_type, 3),
        })
    return signals


def sweep_expired(
    session: Session,
    *,
    now: datetime | None = None,
    older_than_seconds: int = EXPIRED_AFTER_SECONDS,
) -> int:
    """Mark mascot alerts that sat unacked for `older_than_seconds`
    as `expired`. One feedback row per alert. Idempotent — won't
    re-fire on the same alert (record_feedback dedups by
    `(alert_id, 'expired')`).

    Returns the number of new `expired` rows inserted this sweep.
    Designed to be called from the existing 8h morning-digest scheduler
    so it costs nothing extra in cadence.
    """
    from db import MascotAlertModel
    now = now or datetime.utcnow()
    cutoff = now - timedelta(seconds=older_than_seconds)
    rows = (
        session.query(MascotAlertModel.id)
        .filter(MascotAlertModel.acknowledged_at.is_(None))
        .filter(MascotAlertModel.created_at < cutoff)
        # Don't expire morning_digest cards — they're informational
        # and have no operator action; we only want detector alerts.
        .filter(MascotAlertModel.issue_type != "morning_digest")
        .all()
    )
    inserted = 0
    for (alert_id,) in rows:
        try:
            before = (
                session.query(__import__("db").MascotAlertFeedbackModel)
                .filter_by(alert_id=alert_id, event_type="expired")
                .first()
            )
            if before:
                continue
            record_feedback(
                session,
                alert_id=alert_id,
                event_type="expired",
                operator_email=None,
                notes=f"auto-expired after {older_than_seconds}s",
            )
            inserted += 1
        except Exception as e:  # noqa: BLE001
            logger.warning("expired sweep failed for %s: %s", alert_id, e)
    return inserted


def stats_window(session: Session, *, since: datetime | None = None) -> dict:
    """Lightweight summary for the GET /ai/mascot/feedback endpoint."""
    from sqlalchemy import func
    from db import MascotAlertFeedbackModel
    if since is None:
        since = datetime.utcnow() - timedelta(days=7)
    rows = (
        session.query(
            MascotAlertFeedbackModel.event_type,
            func.count(MascotAlertFeedbackModel.id).label("n"),
        )
        .filter(MascotAlertFeedbackModel.created_at >= since)
        .group_by(MascotAlertFeedbackModel.event_type)
        .all()
    )
    by_event = {r.event_type: int(r.n) for r in rows}
    total = sum(by_event.values())
    pos = sum(by_event.get(k, 0) for k in ("pause", "kill", "ack"))
    neg = sum(by_event.get(k, 0) for k in ("dismiss", "expired", "override"))
    avg_reward = (
        sum(reward_for(k) * v for k, v in by_event.items()) / total
        if total else 0.0
    )
    return {
        "total": total,
        "by_event_type": by_event,
        "positive_signals": pos,
        "negative_signals": neg,
        "average_reward": round(avg_reward, 4),
        "since": since.isoformat(),
    }


# Backwards-compat surface the test suite expects:
__all__ = [
    "REWARD_BY_EVENT",
    "RATING_BY_EVENT",
    "VALID_EVENT_TYPES",
    "EXPIRED_AFTER_SECONDS",
    "reward_for",
    "record_feedback",
    "to_reward_signals",
    "sweep_expired",
    "stats_window",
]
