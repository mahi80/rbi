"""v54.1 — memory + narrative tests.

Covers:
  - PII redaction patterns
  - Prior-context counter ("Nth today")
  - enrich_alert end-to-end (with SLM disabled — pure deterministic path)
  - Morning digest aggregation + bucket signature stability
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def session():
    from db import Base
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


def _seed_alert(s, *, issue_type: str, agent_id: str | None,
                created_at: datetime, signature: str | None = None,
                acknowledged: bool = False):
    from db import MascotAlertModel
    row = MascotAlertModel(
        severity="HIGH", issue_type=issue_type, agent_id=agent_id,
        title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature=signature or f"{issue_type}:{agent_id}:{created_at.isoformat()}",
        created_at=created_at,
    )
    if acknowledged:
        row.acknowledged_at = created_at + timedelta(minutes=5)
    s.add(row)
    s.commit()
    return row


# ── PII redaction ───────────────────────────────────────────────────────

def test_redact_message_strips_email_and_phone_and_pan():
    from ai_rogue_detector import _redact_message
    text = (
        "Agent contact: alice.smith@example.com, "
        "phone +1 (415) 555-2671, PAN ABCDE1234F, "
        "card 4111 1111 1111 1111, aadhaar 123412341234"
    )
    out = _redact_message(text)
    assert "alice.smith@example.com" not in out
    assert "[email]" in out
    assert "[phone]" in out
    assert "[pan]" in out
    assert "[card]" in out
    assert "[aadhaar]" in out


def test_redact_message_leaves_normal_numbers_alone():
    from ai_rogue_detector import _redact_message
    text = "Agent burned $5.20 in 60m, ratio 4.5x baseline"
    assert _redact_message(text) == text


# ── Prior-context counter ───────────────────────────────────────────────

def test_count_prior_today_starts_at_zero(session):
    from ai_rogue_detector import _count_prior_today
    now = datetime(2026, 4, 26, 10, 0, 0)
    n = _count_prior_today(session, issue_type="heartbeat_silence",
                           agent_id="ag_x", now=now)
    assert n == 0


def test_count_prior_today_counts_only_today(session):
    from ai_rogue_detector import _count_prior_today
    now = datetime(2026, 4, 26, 10, 0, 0)
    midnight = datetime(2026, 4, 26, 0, 0, 0)
    # Two earlier today on same (issue_type, agent_id)
    _seed_alert(session, issue_type="heartbeat_silence", agent_id="ag_x",
                created_at=midnight + timedelta(hours=2),
                signature="heartbeat_silence:ag_x:a")
    _seed_alert(session, issue_type="heartbeat_silence", agent_id="ag_x",
                created_at=midnight + timedelta(hours=4),
                signature="heartbeat_silence:ag_x:b")
    # Yesterday (different day) — must not count
    _seed_alert(session, issue_type="heartbeat_silence", agent_id="ag_x",
                created_at=midnight - timedelta(hours=2),
                signature="heartbeat_silence:ag_x:y")
    # Different agent today
    _seed_alert(session, issue_type="heartbeat_silence", agent_id="ag_y",
                created_at=midnight + timedelta(hours=3),
                signature="heartbeat_silence:ag_y:t")
    # Different issue_type same agent today
    _seed_alert(session, issue_type="budget_runaway", agent_id="ag_x",
                created_at=midnight + timedelta(hours=5),
                signature="budget_runaway:ag_x:t")

    n = _count_prior_today(session, issue_type="heartbeat_silence",
                           agent_id="ag_x", now=now)
    assert n == 2


# ── enrich_alert ────────────────────────────────────────────────────────

def test_enrich_alert_appends_nth_today_when_prior_exists(session):
    from ai_rogue_detector import enrich_alert
    now = datetime(2026, 4, 26, 10, 0, 0)
    midnight = datetime(2026, 4, 26, 0, 0, 0)
    # One earlier today
    _seed_alert(session, issue_type="heartbeat_silence", agent_id="ag_x",
                created_at=midnight + timedelta(hours=2),
                signature="heartbeat_silence:ag_x:a")
    alert = {
        "severity": "HIGH",
        "issue_type": "heartbeat_silence",
        "agent_id": "ag_x",
        "title": "GhostBot silent",
        "message": "GhostBot hasn't checked in for 10 minute(s).",
        "action_cta": [],
        "signature": "heartbeat_silence:ag_x",
        "context": {"agent_name": "GhostBot"},
    }
    out = enrich_alert(session, alert, now=now, narrate_with_slm=False)
    assert "2nd time today" in out["message"]
    assert "GhostBot" in out["message"]
    assert out["context"]["nth_today"] == 2


def test_enrich_alert_no_suffix_when_first_today(session):
    from ai_rogue_detector import enrich_alert
    now = datetime(2026, 4, 26, 10, 0, 0)
    alert = {
        "severity": "MEDIUM",
        "issue_type": "heartbeat_silence",
        "agent_id": "ag_first",
        "title": "first",
        "message": "Agent silent.",
        "action_cta": [],
        "signature": "heartbeat_silence:ag_first",
        "context": {"agent_name": "FirstBot"},
    }
    out = enrich_alert(session, alert, now=now, narrate_with_slm=False)
    assert "today" not in out["message"]
    assert out["context"]["nth_today"] == 1


def test_enrich_alert_redacts_pii_in_message(session):
    from ai_rogue_detector import enrich_alert
    now = datetime(2026, 4, 26, 10, 0, 0)
    alert = {
        "severity": "HIGH",
        "issue_type": "heartbeat_silence",
        "agent_id": "ag_pii",
        "title": "leaky",
        "message": "Operator alice@example.com (PAN ABCDE1234F) needs to look.",
        "action_cta": [],
        "signature": "heartbeat_silence:ag_pii",
        "context": {},
    }
    out = enrich_alert(session, alert, now=now, narrate_with_slm=False)
    assert "alice@example.com" not in out["message"]
    assert "ABCDE1234F" not in out["message"]
    assert "[email]" in out["message"]
    assert "[pan]" in out["message"]


def test_enrich_alert_skips_slm_when_disabled(session, monkeypatch):
    """If narrate_with_slm=False the SLM is never even imported."""
    import ai_rogue_detector
    # Sentinel — if _slm_narrate is called, the test fails.
    called = {"n": 0}

    def boom(*a, **kw):
        called["n"] += 1
        return None

    monkeypatch.setattr(ai_rogue_detector, "_slm_narrate", boom)
    alert = {
        "severity": "MEDIUM", "issue_type": "heartbeat_silence",
        "agent_id": "ag_slm", "title": "t", "message": "m",
        "action_cta": [], "signature": "heartbeat_silence:ag_slm",
        "context": {},
    }
    ai_rogue_detector.enrich_alert(session, alert,
                                   now=datetime(2026, 4, 26, 10, 0),
                                   narrate_with_slm=False)
    assert called["n"] == 0


# ── v59.6: narration_provider plumbing ──────────────────────────────────


@pytest.mark.parametrize("provider_tag", ["ollama", "groq", "rules"])
def test_enrich_alert_threads_narration_provider_into_context(
    session, monkeypatch, provider_tag,
):
    """Every code path through enrich_alert must surface a
    `narration_provider` chip on the alert context so the Watch tab
    shows the operator which layer wrote the message.
    """
    import ai_rogue_detector

    def fake_slm(alert, current_message):
        return ("narrated message via " + provider_tag, provider_tag)

    monkeypatch.setattr(ai_rogue_detector, "_slm_narrate", fake_slm)
    alert = {
        "severity": "HIGH", "issue_type": "heartbeat_silence",
        "agent_id": "ag_np", "title": "t", "message": "m",
        "action_cta": [], "signature": "heartbeat_silence:ag_np",
        "context": {},
    }
    out = ai_rogue_detector.enrich_alert(
        session, alert,
        now=datetime(2026, 4, 26, 10, 0),
        narrate_with_slm=True,
    )
    assert out["context"]["narration_provider"] == provider_tag
    assert "narrated message via " + provider_tag in out["message"]


def test_enrich_alert_omits_provider_when_slm_returns_none(session, monkeypatch):
    """When _slm_narrate fails (returns None) we keep the rule-based
    message; we should NOT stamp a misleading provider tag on the
    context."""
    import ai_rogue_detector
    monkeypatch.setattr(ai_rogue_detector, "_slm_narrate", lambda *a, **kw: None)
    alert = {
        "severity": "HIGH", "issue_type": "heartbeat_silence",
        "agent_id": "ag_npf", "title": "t", "message": "rule msg",
        "action_cta": [], "signature": "heartbeat_silence:ag_npf",
        "context": {},
    }
    out = ai_rogue_detector.enrich_alert(
        session, alert,
        now=datetime(2026, 4, 26, 10, 0),
        narrate_with_slm=True,
    )
    assert "narration_provider" not in out["context"]


def test_ai_monitor_cache_thread_safety_under_concurrent_clear():
    """Stress test: 50 threads racing summarize_event + clear_cache.
    With v59.6's _cache_lock, no thread should see a torn read or
    raise KeyError, and the final state must be internally consistent
    (every entry's value is a valid dict).
    """
    import ai_monitor
    import threading

    # Force every call into the rule-based fallback so we don't hit
    # the network from inside the test.
    original_chain = ai_monitor._provider_chain
    ai_monitor._provider_chain = lambda: []
    try:
        ai_monitor.clear_cache()
        errors: list[BaseException] = []

        def writer(idx: int):
            try:
                for _ in range(40):
                    ai_monitor.summarize_event("control_fired", {
                        "control_name": f"Q{idx}", "agent_id": f"ag-{idx}",
                        "name": f"Bot{idx}",
                    })
            except BaseException as e:  # noqa: BLE001
                errors.append(e)

        def clearer():
            try:
                for _ in range(20):
                    ai_monitor.clear_cache()
                    time.sleep(0)  # yield
            except BaseException as e:  # noqa: BLE001
                errors.append(e)

        threads = (
            [threading.Thread(target=writer, args=(i,)) for i in range(48)]
            + [threading.Thread(target=clearer) for _ in range(2)]
        )
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert not errors, f"thread errors under concurrent cache ops: {errors!r}"
        # Every remaining entry must be (expires_at: float, dict).
        for k, entry in ai_monitor._cache.items():
            assert isinstance(entry, tuple) and len(entry) == 2, k
            expires_at, value = entry
            assert isinstance(expires_at, float)
            assert isinstance(value, dict)
            assert value.get("narration_provider") == "rules"
    finally:
        ai_monitor._provider_chain = original_chain
        ai_monitor.clear_cache()


def test_ai_monitor_summarize_event_tags_each_provider(monkeypatch):
    """Direct-call test for ai_monitor.summarize_event — when both
    Ollama and Groq fail, the rule-based fallback must tag the result
    with `narration_provider="rules"` so the Watch tab can show the
    operator we're on the deterministic floor.
    """
    import ai_monitor

    # Force every provider to fail.
    monkeypatch.setattr(ai_monitor, "_provider_chain", lambda: [])
    ai_monitor.clear_cache()

    out = ai_monitor.summarize_event("control_fired", {
        "control_name": "Q11", "agent_id": "ag-1", "name": "TestBot",
    })
    assert out["narration_provider"] == "rules"

    # Now plug in a fake "ollama" provider; the tag must reflect it.
    def fake_ollama(payload):
        return {
            "severity": "HIGH", "issue_type": "x", "action": "y",
            "message": "z", "quick_actions": [],
            "narration_provider": "ollama",
        }
    monkeypatch.setattr(ai_monitor, "_provider_chain", lambda: [fake_ollama])
    ai_monitor.clear_cache()
    out2 = ai_monitor.summarize_event("control_fired", {
        "control_name": "Q12", "agent_id": "ag-2", "name": "OtherBot",
    })
    assert out2["narration_provider"] == "ollama"


# ── Morning digest ──────────────────────────────────────────────────────

def test_morning_digest_returns_none_for_empty_window(session):
    from ai_rogue_detector import generate_morning_digest
    now = datetime(2026, 4, 26, 9, 0, 0)
    assert generate_morning_digest(session, now=now) is None


def test_morning_digest_aggregates_by_severity_and_issue_type(session):
    from ai_rogue_detector import generate_morning_digest, _digest_window_start
    from db import MascotAlertModel
    now = datetime(2026, 4, 26, 7, 30, 0)  # In the 00:00-08:00 bucket
    window = _digest_window_start(now)
    # 5 alerts in window: 2 P1/CRITICAL heartbeat, 1 HIGH budget, 2 MEDIUM control_spike
    for i in range(2):
        session.add(MascotAlertModel(
            severity="CRITICAL", issue_type="heartbeat_silence",
            agent_id="ag_a", title="t", message="m",
            action_cta_json="[]", context_json="{}",
            signature=f"heartbeat_silence:ag_a:{i}",
            created_at=window + timedelta(hours=1, minutes=i),
        ))
    session.add(MascotAlertModel(
        severity="HIGH", issue_type="budget_runaway",
        agent_id="ag_b", title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature="budget_runaway:ag_b",
        created_at=window + timedelta(hours=2),
        acknowledged_at=window + timedelta(hours=3),
    ))
    for i in range(2):
        session.add(MascotAlertModel(
            severity="MEDIUM", issue_type="control_spike",
            agent_id="ag_c", title="t", message="m",
            action_cta_json="[]", context_json="{}",
            signature=f"control_spike:ag_c:{i}",
            created_at=window + timedelta(hours=3, minutes=i),
        ))
    # Outside the window — must NOT be counted
    session.add(MascotAlertModel(
        severity="LOW", issue_type="heartbeat_silence",
        agent_id="ag_d", title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature="heartbeat_silence:ag_d:old",
        created_at=window - timedelta(hours=1),
    ))
    session.commit()

    digest = generate_morning_digest(session, now=now)
    assert digest is not None
    assert digest["issue_type"] == "morning_digest"
    assert digest["severity"] == "INFO"
    ctx = digest["context"]
    assert ctx["total_alerts"] == 5
    assert ctx["acked_alerts"] == 1
    assert ctx["by_severity"] == {"CRITICAL": 2, "HIGH": 1, "MEDIUM": 2}
    assert ctx["by_issue_type"]["heartbeat_silence"] == 2
    assert ctx["by_issue_type"]["control_spike"] == 2
    assert digest["signature"] == f"morning_digest:{window.isoformat()}"


def test_morning_digest_ignores_existing_digest_rows(session):
    """Prior digest in the table must not feed back into the next digest."""
    from ai_rogue_detector import generate_morning_digest, _digest_window_start
    from db import MascotAlertModel
    now = datetime(2026, 4, 26, 15, 30, 0)  # 08:00-16:00 bucket
    window = _digest_window_start(now)
    # One real alert in window
    session.add(MascotAlertModel(
        severity="HIGH", issue_type="heartbeat_silence",
        agent_id="ag_a", title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature="heartbeat_silence:ag_a",
        created_at=window + timedelta(hours=2),
    ))
    # Prior digest from earlier today, also in the same window
    session.add(MascotAlertModel(
        severity="INFO", issue_type="morning_digest",
        agent_id=None, title="t", message="m",
        action_cta_json="[]", context_json="{}",
        signature=f"morning_digest:{window.isoformat()}",
        created_at=window + timedelta(hours=4),
    ))
    session.commit()

    digest = generate_morning_digest(session, now=now)
    assert digest is not None
    # Only the single non-digest row should count.
    assert digest["context"]["total_alerts"] == 1
    assert "heartbeat_silence" in digest["context"]["by_issue_type"]
    assert "morning_digest" not in digest["context"]["by_issue_type"]


def test_digest_window_start_snaps_to_8h_boundary():
    from ai_rogue_detector import _digest_window_start, DIGEST_WINDOW_HOURS
    assert DIGEST_WINDOW_HOURS == 8
    samples = [
        (datetime(2026, 4, 26, 0, 1, 0), datetime(2026, 4, 26, 0, 0, 0)),
        (datetime(2026, 4, 26, 7, 59, 59), datetime(2026, 4, 26, 0, 0, 0)),
        (datetime(2026, 4, 26, 8, 0, 0), datetime(2026, 4, 26, 8, 0, 0)),
        (datetime(2026, 4, 26, 13, 30, 0), datetime(2026, 4, 26, 8, 0, 0)),
        (datetime(2026, 4, 26, 16, 0, 0), datetime(2026, 4, 26, 16, 0, 0)),
        (datetime(2026, 4, 26, 23, 59, 59), datetime(2026, 4, 26, 16, 0, 0)),
    ]
    for t, expected in samples:
        assert _digest_window_start(t) == expected
