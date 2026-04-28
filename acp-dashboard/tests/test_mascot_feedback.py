"""v56.0 — mascot_feedback (RewardSignal upstream) tests.

Covers:
  - REWARD_BY_EVENT mapping for every supported event_type
  - record_feedback denormalises agent_id / issue_type / severity / bu
  - record_feedback is idempotent per (alert_id, event_type)
  - to_reward_signals filters by `since` window and shapes for RewardModel
  - sweep_expired marks unacked alerts >24h as expired (idempotent)
  - downstream contract: feeding signals to acp_evolve.RewardModel works
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Paths: tests dir -> acp-dashboard, then up two more for repo root so
# we can import acp_evolve too (it lives at <repo>/acp-evolve/).
_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))
_REPO = _DASHBOARD.parent
_EVOLVE = _REPO / "acp-evolve"
if str(_EVOLVE) not in sys.path:
    sys.path.insert(0, str(_EVOLVE))

import mascot_feedback  # noqa: E402
from db import Base, MascotAlertFeedbackModel, MascotAlertModel  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _seed_alert(session, *, alert_id: str = "ma_1",
                created_at: datetime | None = None,
                agent_id: str = "ag-1",
                issue_type: str = "heartbeat_silence",
                severity: str = "HIGH",
                bu: str = "lending") -> MascotAlertModel:
    a = MascotAlertModel(
        id=alert_id,
        severity=severity,
        issue_type=issue_type,
        agent_id=agent_id,
        title="t", message="m",
        action_cta_json="[]",
        context_json=json.dumps({"bu": bu}),
        signature=f"sig-{alert_id}",
        created_at=created_at or datetime.utcnow() - timedelta(minutes=5),
    )
    session.add(a)
    session.commit()
    return a


# ── REWARD_BY_EVENT ─────────────────────────────────────────────────────

@pytest.mark.parametrize("event,reward", [
    ("pause", 0.5),
    ("kill", 1.0),
    ("dismiss", -0.5),
    ("expired", -0.3),
    ("ack", 0.3),
    ("override", -1.0),
    ("not-a-real-event", 0.0),
])
def test_reward_for_each_event_type(event, reward):
    assert mascot_feedback.reward_for(event) == reward


# ── record_feedback ─────────────────────────────────────────────────────

def test_record_feedback_denormalises_alert_metadata(session):
    # `record_feedback` uses datetime.utcnow() internally to compute
    # time_to_action_seconds; pin the seed alert's created_at to ~42s
    # before real now so the gap math lands on a small positive int.
    now = datetime.utcnow()
    _seed_alert(
        session, alert_id="ma_pause",
        agent_id="ag-loan", issue_type="budget_runaway",
        severity="HIGH", bu="lending",
        created_at=now - timedelta(seconds=42),
    )
    # Freeze "now" inside record_feedback by monkey-substituting datetime.
    out = mascot_feedback.record_feedback(
        session, alert_id="ma_pause", event_type="pause",
        operator_email="ops@example.com", notes="quick test",
    )
    assert out["agent_id"] == "ag-loan"
    assert out["issue_type"] == "budget_runaway"
    assert out["severity"] == "HIGH"
    assert out["bu"] == "lending"
    assert out["event_type"] == "pause"
    assert out["operator_email"] == "ops@example.com"
    # time_to_action_seconds should be a small positive int
    assert isinstance(out["time_to_action_seconds"], int)
    assert out["time_to_action_seconds"] >= 40

    # And the row landed
    n = session.query(MascotAlertFeedbackModel).count()
    assert n == 1


def test_record_feedback_is_idempotent(session):
    _seed_alert(session, alert_id="ma_dup")
    a = mascot_feedback.record_feedback(session, alert_id="ma_dup", event_type="dismiss")
    b = mascot_feedback.record_feedback(session, alert_id="ma_dup", event_type="dismiss")
    assert a["id"] == b["id"]
    assert session.query(MascotAlertFeedbackModel).count() == 1

    # Different event_type on same alert is a separate row.
    c = mascot_feedback.record_feedback(session, alert_id="ma_dup", event_type="pause")
    assert c["id"] != a["id"]
    assert session.query(MascotAlertFeedbackModel).count() == 2


def test_record_feedback_unique_constraint_blocks_dupes(session):
    """v59.6 — alembic 038 adds UNIQUE(alert_id, event_type). Verify the
    DB rejects duplicate inserts and that record_feedback recovers
    gracefully by returning the winner row instead of crashing.

    This is the race-correctness test: simulate a second concurrent
    transaction landing the row between our fast-path query and our
    INSERT, by inserting a row through a second session before calling
    record_feedback.
    """
    from sqlalchemy.exc import IntegrityError as _IE
    _seed_alert(session, alert_id="ma_race")

    # Insert the "winner" row directly via a side channel. Bypass
    # record_feedback's fast-path query by patching it out so we
    # exercise the INSERT-then-IntegrityError recovery path.
    pre_existing = MascotAlertFeedbackModel(
        id="maf_winner000000",
        alert_id="ma_race",
        event_type="kill",
        operator_email="winner@example.com",
        notes="raced and won",
        created_at=datetime.utcnow(),
    )
    session.add(pre_existing)
    session.commit()

    # Now patch the fast-path query to return None so record_feedback
    # falls through to INSERT, which must hit the UNIQUE and recover.
    real_query = session.query

    class _LosingQuery:
        def __init__(self, q):
            self._q = q
            self._is_feedback = False

        def filter(self, *args, **kwargs):
            return _LosingQuery(self._q.filter(*args, **kwargs))

        def first(self):
            # Only neutralise the first .first() call (the fast-path);
            # the recovery .first() must return the winner row.
            if not self._is_feedback:
                _LosingQuery._first_calls += 1
                if _LosingQuery._first_calls == 1:
                    return None
            return self._q.first()

    _LosingQuery._first_calls = 0

    def _patched_query(model):
        q = real_query(model)
        if model is MascotAlertFeedbackModel:
            return _LosingQuery(q)
        return q

    session.query = _patched_query  # type: ignore[assignment]
    try:
        out = mascot_feedback.record_feedback(
            session, alert_id="ma_race", event_type="kill",
            operator_email="loser@example.com",
        )
    finally:
        session.query = real_query  # type: ignore[assignment]

    # The recovered row is the winner, not our INSERT attempt.
    assert out["id"] == "maf_winner000000"
    assert out["operator_email"] == "winner@example.com"
    # Exactly one row remains.
    assert real_query(MascotAlertFeedbackModel).count() == 1


def test_record_feedback_rejects_unknown_event_type(session):
    _seed_alert(session, alert_id="ma_x")
    with pytest.raises(ValueError):
        mascot_feedback.record_feedback(session, alert_id="ma_x", event_type="lol-no")


# ── to_reward_signals ───────────────────────────────────────────────────

def test_to_reward_signals_filters_by_since_window(session):
    now = datetime.utcnow()
    _seed_alert(session, alert_id="ma_a", created_at=now - timedelta(days=1))
    _seed_alert(session, alert_id="ma_b", created_at=now - timedelta(days=10))
    mascot_feedback.record_feedback(session, alert_id="ma_a", event_type="pause")
    # Backdate the second feedback by directly editing created_at
    fb_b = mascot_feedback.record_feedback(session, alert_id="ma_b", event_type="dismiss")
    row_b = session.query(MascotAlertFeedbackModel).filter_by(id=fb_b["id"]).first()
    row_b.created_at = now - timedelta(days=10)
    session.commit()

    # Default window = last 7 days → only pause shows
    signals = mascot_feedback.to_reward_signals(session)
    assert {s["decision_id"] for s in signals} == {"ma_a"}

    # Wider window picks up both
    signals_wide = mascot_feedback.to_reward_signals(
        session, since=now - timedelta(days=30),
    )
    assert {s["decision_id"] for s in signals_wide} == {"ma_a", "ma_b"}


def test_to_reward_signals_shape_matches_rewardmodel_consumer(session):
    """The dict shape must be consumable by acp_evolve.rlhf.RewardModel
    via its add_signals_from_feedback entry point. This is the core
    contract that v56.2 depends on."""
    _seed_alert(session, alert_id="ma_one")
    mascot_feedback.record_feedback(session, alert_id="ma_one", event_type="kill",
                                     operator_email="cio@example.com")
    signals = mascot_feedback.to_reward_signals(session)
    assert len(signals) == 1
    sig = signals[0]
    # Every key the RewardModel touches must be present
    for k in ("decision_id", "original_output", "human_correction",
              "reward", "feedback_type"):
        assert k in sig
    assert sig["decision_id"] == "ma_one"
    assert sig["reward"] == 1.0
    # v56.0 emits feedback_type="rating" with `value` so the
    # RewardModel.add_signals_from_feedback path produces a reward
    # consistent with the event_type's intent (kill → value=5 → +1.0).
    assert sig["feedback_type"] == "rating"
    assert sig["value"] == 5
    assert sig["human_correction"]["event_type"] == "kill"
    assert sig["human_correction"]["operator"] == "cio@example.com"


def test_signals_can_feed_acp_evolve_reward_model(session):
    """End-to-end: record three feedback events, hand the RewardSignal
    list to acp_evolve.rlhf.RewardModel, and verify get_stats() reads
    sensibly. This is the soft-confirm of the v56.2 upstream."""
    from acp_evolve.rlhf import RewardModel

    _seed_alert(session, alert_id="ma_p")
    _seed_alert(session, alert_id="ma_k")
    _seed_alert(session, alert_id="ma_d")
    mascot_feedback.record_feedback(session, alert_id="ma_p", event_type="pause")
    mascot_feedback.record_feedback(session, alert_id="ma_k", event_type="kill")
    mascot_feedback.record_feedback(session, alert_id="ma_d", event_type="dismiss")

    signals = mascot_feedback.to_reward_signals(session)
    rm = RewardModel()
    rm.add_signals_from_feedback(signals)
    stats = rm.get_stats()
    assert stats["total_signals"] == 3
    # 2 positive (pause+kill), 1 negative (dismiss); avg reward should
    # be > 0 since pause+kill outweigh dismiss.
    assert stats["positive_signals"] >= 2
    assert stats["negative_signals"] >= 1


# ── sweep_expired ───────────────────────────────────────────────────────

def test_sweep_expired_marks_old_unacked_alerts(session):
    now = datetime.utcnow()
    # Old + unacked → must be flagged
    _seed_alert(session, alert_id="ma_old", created_at=now - timedelta(hours=30))
    # Recent + unacked → must NOT be flagged
    _seed_alert(session, alert_id="ma_new", created_at=now - timedelta(hours=2))
    # Old + acknowledged → must NOT be flagged
    a_acked = _seed_alert(session, alert_id="ma_acked",
                          created_at=now - timedelta(hours=30))
    a_acked.acknowledged_at = now - timedelta(hours=5)
    # Old + morning_digest → must NOT be flagged
    _seed_alert(session, alert_id="ma_digest",
                issue_type="morning_digest",
                created_at=now - timedelta(hours=30))
    session.commit()

    n = mascot_feedback.sweep_expired(session, now=now)
    assert n == 1

    rows = session.query(MascotAlertFeedbackModel).filter_by(event_type="expired").all()
    assert len(rows) == 1
    assert rows[0].alert_id == "ma_old"

    # Idempotent — second sweep is a no-op
    n2 = mascot_feedback.sweep_expired(session, now=now)
    assert n2 == 0
    assert session.query(MascotAlertFeedbackModel).count() == 1


# ── stats_window ────────────────────────────────────────────────────────

def test_stats_window_summarises_correctly(session):
    _seed_alert(session, alert_id="ma_p1")
    _seed_alert(session, alert_id="ma_p2")
    _seed_alert(session, alert_id="ma_d1")
    mascot_feedback.record_feedback(session, alert_id="ma_p1", event_type="pause")
    mascot_feedback.record_feedback(session, alert_id="ma_p2", event_type="pause")
    mascot_feedback.record_feedback(session, alert_id="ma_d1", event_type="dismiss")

    stats = mascot_feedback.stats_window(session)
    assert stats["total"] == 3
    assert stats["by_event_type"] == {"pause": 2, "dismiss": 1}
    assert stats["positive_signals"] == 2
    assert stats["negative_signals"] == 1
    # avg reward = (0.5 + 0.5 - 0.5) / 3 ≈ 0.1667
    assert stats["average_reward"] == pytest.approx(0.1667, abs=0.001)
