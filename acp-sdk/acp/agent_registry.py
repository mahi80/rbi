"""ACP Agent Registry — per-machine cap enforcement for govern().

Tracks the distinct agent_names registered via govern() on this machine in
~/.acp/agents.json (override with ACP_HOME for tests / containers without a
HOME). The cap value comes from LicenseClient.max_agents:
    FREE (no key)         → 5
    PRO  (dashboard URL)  → 50
    DASHBOARD_MANAGED     → 999999 (effectively unlimited)
    server-validated key  → whatever the license server returns

Idempotent on existing names: re-registering the same name does not
increment the count and does not raise.

v59.6 — when `ACP_DASHBOARD_URL` is set, register_agent() also asks the
dashboard's `/api/license/check` endpoint whether the org-wide cap has
room. The local file is then a fast-path / offline cache; deleting it
no longer bypasses an enterprise cap because the server's accounting
is authoritative. Dashboard request timeouts cleanly fall through to
local enforcement so air-gapped deploys still work.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from .errors import ACPLicenseLimitError

logger = logging.getLogger("acp.agent_registry")

_REGISTRY_LOCK = threading.Lock()
_DASHBOARD_CHECK_TIMEOUT_SEC = 2.0


def _registry_path() -> Path:
    home = Path(os.environ.get("ACP_HOME") or (Path.home() / ".acp"))
    return home / "agents.json"


def _load() -> dict:
    p = _registry_path()
    if not p.exists():
        return {"agents": []}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "agents" not in data:
            return {"agents": []}
        return data
    except (OSError, json.JSONDecodeError):
        return {"agents": []}


def _save(data: dict) -> None:
    p = _registry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp.replace(p)


def list_agent_names() -> list[str]:
    """Return the persistent set of agent_names registered on this machine."""
    with _REGISTRY_LOCK:
        data = _load()
    return [a["name"] for a in data.get("agents", []) if "name" in a]


def _server_check_can_onboard(dashboard_url: str) -> tuple[bool, int | None, str | None]:
    """Ask the dashboard whether the org has cap headroom.

    Returns ``(can_onboard, agents_remaining, error)``.

    On any HTTP/network failure returns ``(True, None, error_string)`` —
    callers fall through to local enforcement so an unreachable dashboard
    can't lock out an air-gapped deploy.
    """
    import json as _json
    import urllib.error
    import urllib.request

    base = dashboard_url.rstrip("/")
    url = f"{base}/api/license/check"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=_DASHBOARD_CHECK_TIMEOUT_SEC) as resp:
            if resp.status != 200:
                return True, None, f"dashboard returned HTTP {resp.status}"
            payload = _json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        return True, None, f"{type(e).__name__}: {e}"

    can_onboard = bool(payload.get("can_onboard", True))
    raw_remaining = payload.get("agents_remaining")
    remaining = int(raw_remaining) if isinstance(raw_remaining, (int, float)) else None
    return can_onboard, remaining, None


def register_agent(
    name: str,
    max_agents: int,
    *,
    dashboard_url: str | None = None,
) -> int:
    """Register `name` (idempotent) and enforce the max_agents cap.

    Returns the new total count of distinct agent_names after registration.
    Raises ACPLicenseLimitError if registering a previously-unseen `name`
    would push the count above `max_agents`.

    When `dashboard_url` (or the `ACP_DASHBOARD_URL` env var) is set, also
    asks the dashboard's `/api/license/check` endpoint for org-wide cap
    headroom and raises ACPLicenseLimitError if the server says the cap
    is exhausted. Dashboard timeouts / errors fall through to local
    enforcement so offline deploys still function.
    """
    with _REGISTRY_LOCK:
        data = _load()
        agents = data.setdefault("agents", [])
        existing = {a.get("name") for a in agents}
        if name in existing:
            return len(agents)

        # v59.6 — server-side cap check (authoritative when reachable).
        # Closes the "delete ~/.acp/agents.json to bypass the cap" gap.
        effective_dashboard = dashboard_url or os.environ.get("ACP_DASHBOARD_URL", "")
        if effective_dashboard:
            can_onboard, remaining, err = _server_check_can_onboard(effective_dashboard)
            if err:
                logger.debug(
                    "[ACP] dashboard cap check unreachable (%s); falling back to "
                    "local enforcement", err,
                )
            elif not can_onboard:
                msg = (
                    f"ACP dashboard refused agent registration for '{name}': "
                    f"org-wide cap exhausted"
                )
                if remaining is not None:
                    msg += f" (agents_remaining={remaining})"
                msg += (
                    ". Increase the seat count on your license or contact "
                    "your ACP administrator."
                )
                raise ACPLicenseLimitError(msg)

        if len(agents) >= max_agents:
            raise ACPLicenseLimitError(
                f"ACP Community tier permits {max_agents} distinct agent names "
                f"per machine; registering '{name}' would be #{len(agents) + 1}. "
                f"Upgrade at https://acpgovernance.com/upgrade or set "
                f"ACP_LICENSE_KEY to an enterprise license."
            )
        agents.append({
            "name": name,
            "first_seen": datetime.now(timezone.utc).isoformat(),
        })
        _save(data)
        return len(agents)
