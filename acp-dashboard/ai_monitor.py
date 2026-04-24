"""AEGIS monitor SLM — turns raw control/agent events into user-facing alerts.

Inputs:   {event_type, event_data, recent_events?}
Outputs:  {severity, issue_type, action, message, quick_actions[]}

Uses Groq (gemma2-9b-it) with a 2s timeout and a rule-based fallback so the
mascot always has something to say even when the SLM is offline.

Cached in-process per (event_type, hashed-data) for 60 seconds.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from typing import Any

logger = logging.getLogger("acp.ai_monitor")

# ── SLM client (optional; code works without it) ─────────────────────────
# `gemma2-9b-it` was decommissioned on Groq. Default to a small, fast,
# still-supported model. Env var override wins.
_GROQ_KEY = os.environ.get("GROQ_API_KEY", "").strip()
_GROQ_MODEL = os.environ.get("AI_MONITOR_MODEL", "llama-3.1-8b-instant")
_TIMEOUT_SEC = float(os.environ.get("AI_MONITOR_TIMEOUT_SEC", "2.5"))
_CACHE_TTL = int(os.environ.get("AI_MONITOR_CACHE_TTL", "60"))

try:
    from groq import Groq
    _groq_client: Any = Groq(api_key=_GROQ_KEY) if _GROQ_KEY else None
except Exception:  # noqa: BLE001
    _groq_client = None

_SYSTEM_PROMPT = """You are AEGIS, an autonomous AI governance monitor watching 32 controls (Q1-Q35).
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
- CRITICAL: agent killed/blocked, license breach, data exfil
- HIGH: budget breach, repeated policy violations, red team fail
- MEDIUM: drift rising, pending approval >1h, heartbeat late
- LOW: info-level status, approvals granted
- Max 3 quick_actions
- Keep message under 180 characters"""

# In-process cache: {key: (expires_at, response_dict)}
_cache: dict[str, tuple[float, dict]] = {}


def _cache_key(event_type: str, data: dict) -> str:
    h = hashlib.md5(
        (event_type + "|" + json.dumps(data, sort_keys=True, default=str)).encode()
    ).hexdigest()
    return f"{event_type}:{h}"


def _cache_get(key: str) -> dict | None:
    entry = _cache.get(key)
    if not entry:
        return None
    expires_at, value = entry
    if expires_at < time.time():
        _cache.pop(key, None)
        return None
    return value


def _cache_put(key: str, value: dict) -> None:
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


# ── Public API ────────────────────────────────────────────────────────────
def summarize_event(
    event_type: str,
    event_data: dict,
    recent_events: list[dict] | None = None,
) -> dict:
    """Return an alert dict. Uses SLM if available, else rule-based fallback."""
    key = _cache_key(event_type, event_data or {})
    cached = _cache_get(key)
    if cached:
        return cached

    if _groq_client is None:
        result = _fallback(event_type, event_data)
        _cache_put(key, result)
        return result

    payload = {
        "event_type": event_type,
        "event_data": event_data or {},
        "recent_events": (recent_events or [])[-5:],
    }

    try:
        completion = _groq_client.chat.completions.create(  # type: ignore[attr-defined]
            model=_GROQ_MODEL,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(payload, default=str)},
            ],
            temperature=0.2,
            max_tokens=400,
            response_format={"type": "json_object"},
            timeout=_TIMEOUT_SEC,
        )
        raw = completion.choices[0].message.content or "{}"
        parsed = json.loads(raw)
        # Minimal validation — fall back if required keys missing
        if not all(k in parsed for k in ("severity", "issue_type", "action", "message")):
            raise ValueError("missing required keys")
        parsed.setdefault("quick_actions", [])
        # Clamp quick_actions to 3
        parsed["quick_actions"] = (parsed.get("quick_actions") or [])[:3]
        _cache_put(key, parsed)
        return parsed
    except Exception as e:  # noqa: BLE001
        logger.warning("ai_monitor SLM failed (%s); using fallback", e)
        result = _fallback(event_type, event_data)
        _cache_put(key, result)
        return result


def clear_cache() -> None:
    """Testing helper."""
    _cache.clear()
