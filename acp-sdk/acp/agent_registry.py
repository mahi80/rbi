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
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from .errors import ACPLicenseLimitError

_REGISTRY_LOCK = threading.Lock()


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


def register_agent(name: str, max_agents: int) -> int:
    """Register `name` (idempotent) and enforce the max_agents cap.

    Returns the new total count of distinct agent_names after registration.
    Raises ACPLicenseLimitError if registering a previously-unseen `name`
    would push the count above `max_agents`.
    """
    with _REGISTRY_LOCK:
        data = _load()
        agents = data.setdefault("agents", [])
        existing = {a.get("name") for a in agents}
        if name in existing:
            return len(agents)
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
