"""The six walkers and the time-boxed, hop-limited walk driver."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .graph import BlastGraph, Edge
from .sources import TelemetrySource

# alert keys that seed each entity type (vendor vocabularies from the training data + eval cases)
SEED_KEYS = {
    "account": ("user_id", "user", "actor_id", "principal_id", "caller_id", "userPrincipalName", "user_upn", "AccountName",
                "actor", "operator", "principal", "recipient", "Recipient"),
    "host": ("host", "hostname", "device", "DeviceName", "location", "src_host", "device_id", "endpoint_id", "unit_hostname"),
    "ip": ("source_ip", "client_ip", "ip_client", "clientIP", "src_ip", "ip", "from_ip"),
    "bank_account": ("account", "beneficiary_account", "acct"),
    "session": ("session_id", "session_token_hash"),
}


def seeds_from(alert: dict) -> list[tuple[str, str]]:
    """(id, type) pairs found in the alert (top level and one level of nesting)."""
    out: list[tuple[str, str]] = []
    def scan(d: dict, depth: int):
        for k, v in d.items():
            if isinstance(v, dict):
                if depth < 2:
                    scan(v, depth + 1)
                continue
            if not isinstance(v, (str, int)) or v in ("", None):
                continue
            for typ, keys in SEED_KEYS.items():
                if k in keys:
                    out.append((str(v)[:80], typ))
    scan(alert, 0)
    seen = set(); uniq = []
    for s in out:
        if s not in seen:
            seen.add(s); uniq.append(s)
    return uniq


@dataclass
class Walker:
    name: str
    seed_types: tuple[str, ...]
    step: Callable[[TelemetrySource, str, str, int], list[Edge]]   # (source, node_id, node_type, window) -> edges
    hops: int = 2


# ---- the six walkers: each step says what to ask the source for a node of a given type
def _identity(src, nid, ntype, w):
    if ntype in ("account", "account_privileged"):
        return src.sessions_for_user(nid, w) + src.devices_for_user(nid, w) + src.groups_and_roles(nid) + src.consented_apps(nid, w)
    return []


def _endpoint(src, nid, ntype, w):
    if ntype in ("host", "server", "device_managed", "device_unmanaged", "jump_host", "file_server"):
        return src.process_children(nid, w) + src.lateral_from(nid, w) + src.files_written(nid, w)
    if ntype in ("account", "account_privileged"):
        return src.hosts_for_user(nid, w)
    return []


def _network(src, nid, ntype, w):
    if ntype in ("host", "server", "ip", "device_managed", "device_unmanaged", "jump_host"):
        return src.flows_from(nid, w) + src.dns_from(nid, w)
    if ntype in ("account", "account_privileged", "admin_role"):
        return src.rules_touched_by(nid, w)
    return []


def _cloud(src, nid, ntype, w):
    if ntype in ("account", "account_privileged", "cloud_role", "access_key", "admin_role"):
        return src.keys_and_roles(nid, w) + src.resources_touched(nid, w)
    return []


def _data(src, nid, ntype, w):
    if ntype in ("account", "account_privileged"):
        return src.tables_queried(nid, w) + src.downloads(nid, w)
    return []


def _transaction(src, nid, ntype, w):
    if ntype in ("bank_account", "beneficiary_account", "mule_account"):
        return src.beneficiaries(nid, w) + src.fan_in(nid, w) + src.linked_accounts(nid)
    return []


DEFAULT_WALKERS: dict[str, Walker] = {
    "identity": Walker("identity", ("account",), _identity),
    "endpoint": Walker("endpoint", ("host", "account"), _endpoint),
    "network": Walker("network", ("host", "ip", "account"), _network),
    "cloud": Walker("cloud", ("account",), _cloud),
    "data": Walker("data", ("account",), _data),
    "transaction": Walker("transaction", ("bank_account",), _transaction),
}


@dataclass
class WalkReport:
    graph: BlastGraph
    elapsed_ms: int
    per_walker: dict[str, dict] = field(default_factory=dict)


def run_walkers(alert: dict, source: TelemetrySource, *, walkers: dict[str, Walker] | None = None,
                hops: int = 2, window_min: int = 120, max_seconds: float = 10.0,
                max_nodes: int = 400, guard: Any = None) -> WalkReport:
    """Seed from the alert, then expand hop by hop; every walker is time-boxed by the shared
    wall clock and each is a governed tool call (``walker.<name>``) when a guard is given."""
    walkers = walkers or DEFAULT_WALKERS
    g = BlastGraph(); t0 = time.time()
    for nid, ntype in seeds_from(alert):
        g.seed(nid, ntype)
    report: dict[str, dict] = {}
    for name, w in walkers.items():
        if guard is not None:
            try:
                guard.pre_tool_call(f"walker.{name}", {"alert_id": str(alert.get("id", "?")), "walker": name})
            except Exception as e:  # noqa: BLE001 — governance block (incl. pause-gate) skips the walker
                report[name] = {"skipped": f"governance: {str(e)[:100]}", "edges": 0}; continue
        added = 0; t1 = time.time(); truncated = False
        for hop in range(min(hops, w.hops)):
            frontier = [n for n in g.frontier(hop) if n.type in w.seed_types or hop > 0]
            for n in frontier:
                if time.time() - t0 > max_seconds or len(g.nodes) >= max_nodes:
                    truncated = True; break
                try:
                    added += g.add(w.step(source, n.id, n.type, window_min))
                except Exception as e:  # noqa: BLE001 — one bad query is a note, not a failed walk
                    report.setdefault(name, {})["error"] = f"{type(e).__name__}: {str(e)[:100]}"
            if truncated:
                break
        g.walkers_run.append(name)
        if truncated:
            g.truncated.append(name)
        report[name] = {**report.get(name, {}), "edges": added, "elapsed_ms": int((time.time() - t1) * 1000), "truncated": truncated}
        if guard is not None:
            try:
                guard.post_tool_call(f"walker.{name}", result={"edges": added}, success=True)
            except Exception:  # noqa: BLE001
                pass
    return WalkReport(g, int((time.time() - t0) * 1000), report)


__all__ = ["DEFAULT_WALKERS", "SEED_KEYS", "WalkReport", "Walker", "run_walkers", "seeds_from"]
