"""Mascot genome — v56.1.

The genome is the union of every evolvable detector knob (severity
cutoffs, ratio thresholds, cyber-risk component weights, threat-rule
floors, SLM system prompt). It lives in the ``mascot_config`` table
versioned, with exactly one row active at a time.

Every detector that used to read a hardcoded constant now calls
``get_value(key, default)`` through this module. The cache lives for
30 s (one scan tick); explicit ``invalidate()`` is exposed for the
promote endpoint so a freshly-promoted genome takes effect on the
NEXT tick rather than waiting up to 30 s.

DEFAULT_GENOME is the fallback when the DB is unavailable, when a
key is missing from the active row, or when the row hasn't been
seeded yet (first-ever scan after a fresh install). It MUST mirror
the values shipped in alembic 032's seed row — keep both in sync.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

logger = logging.getLogger("acp.mascot_genome")

# ── DEFAULT_GENOME ───────────────────────────────────────────────────────
# Single source of truth for the values the seed row in alembic 032
# inserted. If you change a default here, change it there too — and
# write a v56.x migration to push the new default into the active row
# (or just let the next evolution tick discover it).

DEFAULT_GENOME: dict[str, Any] = {
    # Severity cutoffs
    "heartbeat_severity_high_cutoff_sec": 300,
    "heartbeat_severity_critical_cutoff_sec": 900,
    "spike_severity_high_ratio": 3.0,
    "spike_severity_critical_ratio": 5.0,
    "budget_severity_high_ratio": 3.0,
    "budget_severity_critical_ratio": 4.0,

    # Detector windows + thresholds
    "control_spike_window_minutes": 10,
    "control_spike_ratio_threshold": 3.0,
    "control_spike_min_count": 3,
    "budget_runaway_ratio_threshold": 2.0,
    "budget_runaway_min_recent_usd": 0.10,
    "undeclared_subagent_window_minutes": 10,
    "threat_detection_window_minutes": 15,
    "critical_cyber_risk_recent_window_minutes": 30,
    "cyber_risk_critical_threshold": 81,
    "cyber_risk_jump_points": 20,
    "cyber_risk_jump_window_minutes": 60,

    # cyber_risk component weights (must sum to 1.0)
    "weight_autonomy_blast": 0.25,
    "weight_injection_24h": 0.15,
    "weight_pii_exposure": 0.20,
    "weight_mcp_trust": 0.15,
    "weight_drift": 0.10,
    "weight_cost_anomaly": 0.05,
    "weight_hallucination": 0.05,
    "weight_untrusted_deps": 0.05,

    # cold-start
    "cold_start_blend_days": 7,
    "cold_start_audit_threshold": 100,

    # threat_detection
    "tool_call_abuse_floor": 50,
    "tool_call_abuse_ratio": 5.0,
    "threat_dedup_window_hours": 6,
    "threat_lookback_minutes": 5,
    "threat_ttl_days": 90,

    # SLM persona — kept here so the genome is the single source of truth.
    # NOT in mutable_keys for v56.2 (string mutation is harder; v56.3
    # may add LLM-driven prompt mutation).
    "slm_system_prompt": (
        "You are Q, an autonomous AI governance monitor watching 36 active controls (Q1-Q36) on the AEGIS platform.\n"
        "(Yes, Q like the Star Trek character — omniscient observer of the operator's agents.)\n"
        "Given a control event, respond with TERSE JSON only — no preamble, no markdown, no code fences.\n"
        "\n"
        "Schema:\n"
        "{\n"
        '  "severity": "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO",\n'
        '  "issue_type": "short_snake_case",\n'
        '  "action": "one-sentence recommendation, imperative",\n'
        '  "message": "one or two sentences, first-person, casual but precise",\n'
        '  "quick_actions": [\n'
        '    {"label": "short verb phrase", "href": "/path"} or\n'
        '    {"label": "short verb phrase", "action": "kill_agent", "agent_id": "..."}\n'
        "  ]\n"
        "}\n"
        "\n"
        "Rules:\n"
        "- CRITICAL: agent killed/blocked, license breach, data exfil, audit chain break, supply-chain compromise\n"
        "- HIGH: budget breach, repeated policy violations, red team fail, tier escalation, scheduler lag\n"
        "- MEDIUM: drift rising, pending approval >1h, heartbeat late, alert fatigue, inattentive operator\n"
        "- LOW: info-level status, approvals granted, threat intel pulse\n"
        "- Max 3 quick_actions\n"
        "- Keep message under 180 characters\n"
        "- Voice: first-person 'I', confident and curious, mildly Q-like wit but never theatrical.\n"
        "  Disambiguate: when you mean a Q-control (Q1-Q36), say 'Q14' or 'Q-control 14'; when\n"
        "  you mean yourself, just say 'I'. Never refer to yourself as 'Q' inside the message body.\n"
        "\n"
        "Recognized issue_types (v59.7) — use these vocabulary tokens when narrating:\n"
        "- Agent state: heartbeat_silence, fresh_incident, control_spike, budget_runaway,\n"
        "  undeclared_subagent, threat_detection_open, cyber_risk_critical, cyber_risk_jump,\n"
        "  cyber_risk_component_dominant, relaxation_opportunity, threat_intel_pulse,\n"
        "  morning_digest, correlated_pattern, tier_escalated\n"
        "- Q1-Q36 enforcement: pii_blocked (Q25), residency_blocked (Q26), incident_paged (Q27),\n"
        "  mcp_drift (Q36), agent_auth_failed (Q20), memory_retention_breach (Q31)\n"
        "- Platform health: audit_chain_break, license_invalid, license_expiring,\n"
        "  seats_approaching_cap, approval_stalled, approval_avalanche, scheduler_lag,\n"
        "  scheduler_failed, q_self_degraded\n"
        "- Supply-chain (Vercel/Context.ai class): upstream_vendor_incident,\n"
        "  vendor_reputation_drop, oauth_grant_high_risk, infostealer_indicator,\n"
        "  supply_chain_compromise_suspect\n"
        "- Operator + Q meta: alert_fatigue_suspect, inattentive_operator, genome_regret"
    ),
}


# ── Cache ────────────────────────────────────────────────────────────────

_CACHE_TTL_SEC = 30  # one scan tick
_lock = threading.Lock()
_cache: dict[str, Any] = {}
_cache_loaded_at: float = 0.0


def invalidate() -> None:
    """Force the next get_value/get_active_genome to re-read the DB.
    Called by the promote endpoint so a freshly-activated genome takes
    effect on the very next scan tick rather than 30 s later."""
    global _cache, _cache_loaded_at
    with _lock:
        _cache = {}
        _cache_loaded_at = 0.0


def _load_active_from_db() -> dict[str, Any]:
    """Read the active mascot_config row's genome. Returns the
    DEFAULT_GENOME when DB is unavailable or no active row exists.

    Catches BaseException because the session factory propagates
    RuntimeError when `ACP_DATABASE_URL` is unset (test fixtures hit
    this path). We never want a config-load failure to crash a scan
    tick — fail-quiet to defaults.
    """
    try:
        # v59.6 — was `from app import _db_session`, which created a
        # module-level cycle (app → schedulers → mascot_genome → app).
        # `db.get_session()` owns its own PersistentAgentStore singleton
        # so background modules never have to reach back into `app.py`.
        from db import MascotConfigModel, get_session
        with get_session() as s:
            row = (
                s.query(MascotConfigModel)
                .filter(MascotConfigModel.is_active.is_(True))
                .order_by(MascotConfigModel.version.desc())
                .first()
            )
            if not row:
                logger.warning("mascot_genome: no active row; using DEFAULT_GENOME")
                return dict(DEFAULT_GENOME)
            genome = dict(DEFAULT_GENOME)
            try:
                import json
                stored = json.loads(row.genome_json or "{}") or {}
            except Exception:
                stored = {}
            genome.update(stored)
            return genome
    except BaseException as e:  # noqa: BLE001 — see docstring
        logger.warning("mascot_genome: DB load failed (%s); using DEFAULT_GENOME", e)
        return dict(DEFAULT_GENOME)


def _maybe_refresh_locked() -> None:
    """Caller must hold _lock. Refreshes _cache if TTL elapsed."""
    global _cache, _cache_loaded_at
    now = time.time()
    if not _cache or (now - _cache_loaded_at) > _CACHE_TTL_SEC:
        _cache = _load_active_from_db()
        _cache_loaded_at = now


def get_active_genome(refresh: bool = False) -> dict[str, Any]:
    """Return a copy of the active genome. Cached for 30 s.

    `refresh=True` skips the cache (for tests + the promote endpoint)."""
    with _lock:
        if refresh:
            invalidate()
        _maybe_refresh_locked()
        return dict(_cache)


def get_value(key: str, default: Any = None) -> Any:
    """Single-key accessor. Falls back through:
        1. live mascot_config active row (cached 30 s)
        2. DEFAULT_GENOME hardcoded fallback
        3. caller-provided ``default``
    """
    with _lock:
        _maybe_refresh_locked()
        if key in _cache:
            return _cache[key]
    if key in DEFAULT_GENOME:
        return DEFAULT_GENOME[key]
    return default


def set_genome_for_test(genome: dict[str, Any]) -> None:
    """Test helper — substitute the cache directly. Bypasses DB.
    Always-True for the cache flag so the real DB load isn't triggered.
    Use ``invalidate()`` to clear after a test."""
    global _cache, _cache_loaded_at
    with _lock:
        _cache = dict(DEFAULT_GENOME)
        _cache.update(genome)
        _cache_loaded_at = time.time()


__all__ = [
    "DEFAULT_GENOME",
    "get_active_genome",
    "get_value",
    "invalidate",
    "set_genome_for_test",
]
