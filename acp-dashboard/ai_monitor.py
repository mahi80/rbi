"""Q monitor SLM (AEGIS mascot, push-mode) — turns raw control/agent events into user-facing alerts.

Inputs:   {event_type, event_data, recent_events?}
Outputs:  {severity, issue_type, action, message, quick_actions[]}

v55.4 — defaults to a LOCAL model via Ollama (gemma3:4b) so no narration
data leaves the VM. When ACP_OLLAMA_URL is set, the SLM calls run as
plain HTTP POSTs to ollama:11434/api/chat. Falls back to the Groq
client if `ACP_NARRATION_PROVIDER=groq` is set OR if Ollama is
unreachable AND a GROQ_API_KEY is present. Bottom layer is the
deterministic rule-based response in `_fallback()` so the mascot always
has something to say.

Cached in-process per (event_type, hashed-data) for 60 seconds.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from typing import Any

logger = logging.getLogger("acp.ai_monitor")

# ── Provider config ──────────────────────────────────────────────────────
# Ordered preference: ACP_NARRATION_PROVIDER hard-pins one provider.
# Default behaviour: try Ollama if URL set, then Groq if key set, then
# rule-based fallback.
_PROVIDER_PIN = os.environ.get("ACP_NARRATION_PROVIDER", "").strip().lower()
_TIMEOUT_SEC = float(os.environ.get("AI_MONITOR_TIMEOUT_SEC", "10"))
_CACHE_TTL = int(os.environ.get("AI_MONITOR_CACHE_TTL", "60"))

# Ollama (default; local, private)
_OLLAMA_URL = os.environ.get("ACP_OLLAMA_URL", "").strip().rstrip("/")
_OLLAMA_MODEL = os.environ.get("ACP_OLLAMA_MODEL", "gemma3:4b")

# Groq (legacy / fallback only — unused when ACP_OLLAMA_URL is set and
# the local model is healthy).
_GROQ_KEY = os.environ.get("GROQ_API_KEY", "").strip()
_GROQ_MODEL = os.environ.get("AI_MONITOR_MODEL", "llama-3.1-8b-instant")

try:
    from groq import Groq
    _groq_client: Any = Groq(api_key=_GROQ_KEY) if _GROQ_KEY else None
except Exception:  # noqa: BLE001
    _groq_client = None

_SYSTEM_PROMPT_FALLBACK = """You are Q, an autonomous AI governance monitor watching 36 active controls (Q1-Q36) on the AEGIS platform.
Given a control event, respond with TERSE JSON only — no preamble, no markdown, no code fences.

Schema:
{
  "severity": "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO",
  "issue_type": "short_snake_case",
  "action": "one-sentence recommendation, imperative",
  "message": "one or two sentences, first-person, casual but precise",
  "quick_actions": [
    {"label": "short verb phrase", "href": "/path"} or
    {"label": "short verb phrase", "action": "kill_agent", "agent_id": "..."}
  ]
}

Rules:
- CRITICAL: agent killed/blocked, license breach, data exfil, audit chain break, supply-chain compromise
- HIGH: budget breach, repeated policy violations, red team fail, tier escalation, scheduler lag
- MEDIUM: drift rising, pending approval >1h, heartbeat late, alert fatigue, inattentive operator
- LOW: info-level status, approvals granted, threat intel pulse
- Max 3 quick_actions
- Keep message under 180 characters

Recognized issue_types (v59.7) — use these vocabulary tokens when narrating:
- Agent state: heartbeat_silence, fresh_incident, control_spike, budget_runaway, undeclared_subagent,
  threat_detection_open, cyber_risk_critical, cyber_risk_jump, cyber_risk_component_dominant,
  relaxation_opportunity, threat_intel_pulse, morning_digest, correlated_pattern, tier_escalated
- Q1-Q36 enforcement: pii_blocked (Q25), residency_blocked (Q26), incident_paged (Q27),
  mcp_drift (Q36), agent_auth_failed (Q20), memory_retention_breach (Q31)
- Platform health: audit_chain_break, license_invalid, license_expiring, seats_approaching_cap,
  approval_stalled, approval_avalanche, scheduler_lag, scheduler_failed,
  q_self_degraded
- Supply-chain (Vercel/Context.ai class): upstream_vendor_incident, vendor_reputation_drop,
  oauth_grant_high_risk, infostealer_indicator, supply_chain_compromise_suspect
- Operator + Q meta: alert_fatigue_suspect, inattentive_operator, genome_regret"""


# v56.1 — _SYSTEM_PROMPT now reads from the active mascot_config genome
# (key="slm_system_prompt") on every call. The fallback above is used
# only when the genome is unreachable. v56.2's evolver will eventually
# mutate the prompt itself; for now mascot_evolver.mutable_keys()
# excludes it so the seed-row prompt stays stable.
def _system_prompt() -> str:
    try:
        from mascot_genome import get_value as _g
        val = _g("slm_system_prompt", _SYSTEM_PROMPT_FALLBACK)
        if isinstance(val, str) and val.strip():
            return val
    except Exception:
        pass
    return _SYSTEM_PROMPT_FALLBACK


# Module-level alias kept for any importer that still reads the constant
# (currently nothing does outside this module).
_SYSTEM_PROMPT = _SYSTEM_PROMPT_FALLBACK

# In-process cache: {key: (expires_at, response_dict)}.
# Single-key dict ops are GIL-atomic in CPython, but a clear_cache()
# (testing helper, also called on genome rotation) racing with a
# concurrent _cache_put can leave the cache inconsistent — the lock
# ensures a clear is observed atomically by all readers/writers.
_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def _cache_key(event_type: str, data: dict) -> str:
    h = hashlib.md5(
        (event_type + "|" + json.dumps(data, sort_keys=True, default=str)).encode()
    ).hexdigest()
    return f"{event_type}:{h}"


def _cache_get(key: str) -> dict | None:
    with _cache_lock:
        entry = _cache.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if expires_at < time.time():
            _cache.pop(key, None)
            return None
    return value


def _cache_put(key: str, value: dict) -> None:
    with _cache_lock:
        _cache[key] = (time.time() + _CACHE_TTL, value)


# ── Rule-based fallback (covers every known event type) ──────────────────
def _fallback(event_type: str, event_data: dict) -> dict:
    data = event_data or {}
    subtype = data.get("type")
    agent_id = data.get("agent_id")
    agent_name = data.get("name") or data.get("agent_name") or "an agent"

    if event_type == "control_fired":
        control = data.get("control_name") or data.get("control_id") or "a control"
        sev = (data.get("severity") or "MEDIUM").upper()
        return {
            "severity": sev if sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO") else "MEDIUM",
            "issue_type": "control_fired",
            "action": f"Review {control} details.",
            "message": f"{control} just fired on {agent_name}. Worth a look.",
            "quick_actions": _ga_for_agent(agent_id, default_label="Open agent"),
        }

    if event_type == "agent_alert":
        if subtype == "killed":
            return {
                "severity": "CRITICAL",
                "issue_type": "agent_killed",
                "action": f"Investigate why {agent_name} was killed.",
                "message": f"{agent_name} was killed. Pulling up its monitor.",
                "quick_actions": _ga_for_agent(agent_id, default_label="Open monitor"),
            }
        if subtype == "paused":
            return {
                "severity": "HIGH",
                "issue_type": "agent_paused",
                "action": "Resume or investigate.",
                "message": f"{agent_name} is paused. Check recent audit log for why.",
                "quick_actions": _ga_for_agent(agent_id, default_label="Open monitor"),
            }
        if subtype == "over_budget":
            return {
                "severity": "HIGH",
                "issue_type": "budget_breach",
                "action": "Tighten cost cap or pause agent.",
                "message": f"{agent_name} is over its cost budget.",
                "quick_actions": [
                    {"label": "Open cost page", "href": "/cost"},
                    *(_ga_for_agent(agent_id, default_label="Open agent") if agent_id else []),
                ][:3],
            }
        if subtype == "blocked":
            return {
                "severity": "CRITICAL",
                "issue_type": "agent_blocked",
                "action": "Review the blocking policy.",
                "message": f"{agent_name} hit a blocking governance rule.",
                "quick_actions": _ga_for_agent(agent_id, default_label="Open monitor"),
            }
        if subtype == "stopping":
            return {
                "severity": "MEDIUM",
                "issue_type": "agent_stopping",
                "action": "Monitor shutdown.",
                "message": f"{agent_name} is shutting down.",
                "quick_actions": _ga_for_agent(agent_id, default_label="Open monitor"),
            }

    if event_type == "approval_created":
        return {
            "severity": "MEDIUM",
            "issue_type": "approval_pending",
            "action": "Review and decide.",
            "message": f"New approval needed for {data.get('agent') or agent_name}.",
            "quick_actions": [{"label": "Open approvals", "href": "/approvals"}],
        }

    if event_type == "approval_resolved":
        status = data.get("status", "resolved")
        return {
            "severity": "LOW",
            "issue_type": f"approval_{status}",
            "action": "No action needed.",
            "message": f"Approval {status}. Nice.",
            "quick_actions": [{"label": "Open approvals", "href": "/approvals"}],
        }

    # Generic fallback
    return {
        "severity": "INFO",
        "issue_type": event_type or "unknown",
        "action": "Check governance map.",
        "message": "Something happened. Taking a look.",
        "quick_actions": [{"label": "Open governance map", "href": "/governance-map"}],
    }


def _ga_for_agent(agent_id: str | None, default_label: str) -> list[dict]:
    if not agent_id:
        return [{"label": "Open governance map", "href": "/governance-map"}]
    return [
        {"label": default_label, "href": f"/agents/{agent_id}/monitor"},
        {"label": "Kill agent", "action": "kill_agent", "agent_id": agent_id},
    ]


# ── Provider implementations ─────────────────────────────────────────────

def _validate_payload(parsed: dict) -> dict:
    """Minimal validation common to every provider. Raises on missing keys."""
    if not all(k in parsed for k in ("severity", "issue_type", "action", "message")):
        raise ValueError("missing required keys")
    parsed.setdefault("quick_actions", [])
    parsed["quick_actions"] = (parsed.get("quick_actions") or [])[:3]
    return parsed


def _ollama_chat(payload: dict) -> dict | None:
    """POST to Ollama's /api/chat with `format: json`. Returns the parsed
    response dict on success; None on any failure (caller falls back)."""
    if not _OLLAMA_URL:
        return None
    try:
        import urllib.request
        body = json.dumps({
            "model": _OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": json.dumps(payload, default=str)},
            ],
            "format": "json",
            "stream": False,
            "options": {
                "temperature": 0.2,
                "num_predict": 400,
            },
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{_OLLAMA_URL}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=_TIMEOUT_SEC) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        raw = (data.get("message") or {}).get("content") or "{}"
        result = _validate_payload(json.loads(raw))
        result["narration_provider"] = "ollama"
        return result
    except Exception as e:  # noqa: BLE001
        logger.warning("ollama narration failed (%s); will fall back", e)
        return None


def _groq_chat(payload: dict) -> dict | None:
    """POST to Groq's chat-completions endpoint. Returns the parsed
    response dict on success; None on any failure."""
    if _groq_client is None:
        return None
    try:
        completion = _groq_client.chat.completions.create(  # type: ignore[attr-defined]
            model=_GROQ_MODEL,
            messages=[
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": json.dumps(payload, default=str)},
            ],
            temperature=0.2,
            max_tokens=400,
            response_format={"type": "json_object"},
            timeout=_TIMEOUT_SEC,
        )
        raw = completion.choices[0].message.content or "{}"
        result = _validate_payload(json.loads(raw))
        result["narration_provider"] = "groq"
        return result
    except Exception as e:  # noqa: BLE001
        logger.warning("groq narration failed (%s); will fall back", e)
        return None


def _provider_chain() -> list:
    """Order in which providers are attempted. Pinned via env or auto."""
    if _PROVIDER_PIN == "ollama":
        return [_ollama_chat]
    if _PROVIDER_PIN == "groq":
        return [_groq_chat]
    if _PROVIDER_PIN in ("fallback", "none", "off"):
        return []
    # Default: prefer Ollama if configured, else Groq if configured.
    chain: list = []
    if _OLLAMA_URL:
        chain.append(_ollama_chat)
    if _groq_client is not None:
        chain.append(_groq_chat)
    return chain


# ── Public API ────────────────────────────────────────────────────────────
def summarize_event(
    event_type: str,
    event_data: dict,
    recent_events: list[dict] | None = None,
) -> dict:
    """Return an alert dict. Tries Ollama → Groq → rule-based, in that
    order, depending on what's configured. v55.4 — Ollama (local) is
    the default; nothing leaves the VM unless the operator explicitly
    pins ACP_NARRATION_PROVIDER=groq."""
    key = _cache_key(event_type, event_data or {})
    cached = _cache_get(key)
    if cached:
        return cached

    payload = {
        "event_type": event_type,
        "event_data": event_data or {},
        "recent_events": (recent_events or [])[-5:],
    }

    for provider in _provider_chain():
        result = provider(payload)
        if result is not None:
            _cache_put(key, result)
            return result

    # Bottom layer: deterministic rule-based response.
    # v59.6 — surface that we're on the deterministic floor so the
    # operator UI (Watch tab chip) can show "running on rules" instead
    # of silently looking like a normal SLM-narrated alert.
    result = _fallback(event_type, event_data)
    result["narration_provider"] = "rules"
    _cache_put(key, result)
    return result


def clear_cache() -> None:
    """Testing helper. Also called on genome rotation so cached
    narrations from the previous prompt can't leak into the new world."""
    with _cache_lock:
        _cache.clear()
