"""Telemetry sources the walkers query.

``TelemetrySource`` is the contract (one method per question a walker asks). ``MockTenant``
answers from a small deterministic world derived from the seed ids, so the walk, the graph and
the planner can be exercised end to end without a tenant — exactly the pattern the 1.2 vendor
connectors use. Real adapters (Sentinel KQL, Falcon/Defender APIs, CloudTrail Lake, Purview,
CBS) implement the same methods; the walkers do not change.

Every answer is a list of ``Edge``; a source that cannot answer a question returns ``[]``.
"""

from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime, timedelta
from typing import Protocol

from .graph import Edge


class TelemetrySource(Protocol):
    name: str

    # identity
    def sessions_for_user(self, user: str, window_min: int) -> list[Edge]: ...
    def devices_for_user(self, user: str, window_min: int) -> list[Edge]: ...
    def groups_and_roles(self, user: str) -> list[Edge]: ...
    def consented_apps(self, user: str, window_min: int) -> list[Edge]: ...
    # endpoint
    def process_children(self, host: str, window_min: int) -> list[Edge]: ...
    def lateral_from(self, host: str, window_min: int) -> list[Edge]: ...
    def hosts_for_user(self, user: str, window_min: int) -> list[Edge]: ...
    def files_written(self, host: str, window_min: int) -> list[Edge]: ...
    # network
    def flows_from(self, host_or_ip: str, window_min: int) -> list[Edge]: ...
    def dns_from(self, host_or_ip: str, window_min: int) -> list[Edge]: ...
    def rules_touched_by(self, principal: str, window_min: int) -> list[Edge]: ...
    # cloud
    def keys_and_roles(self, principal: str, window_min: int) -> list[Edge]: ...
    def resources_touched(self, principal: str, window_min: int) -> list[Edge]: ...
    # data
    def tables_queried(self, user: str, window_min: int) -> list[Edge]: ...
    def downloads(self, user: str, window_min: int) -> list[Edge]: ...
    # transaction
    def beneficiaries(self, account: str, window_min: int) -> list[Edge]: ...
    def fan_in(self, account: str, window_min: int) -> list[Edge]: ...
    def linked_accounts(self, account: str) -> list[Edge]: ...


class MockTenant:
    """Deterministic world: the same seed always yields the same neighbourhood, so tests and
    demos are reproducible. ``spread`` controls how compromised the world looks (0 = quiet)."""

    name = "mock-tenant"

    def __init__(self, *, spread: float = 0.5, seed: int = 7):
        self.spread = max(0.0, min(1.0, spread)); self._seed = seed
        self._t0 = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
        self.contained: set[str] = set()          # targets whose outgoing edges a containment action severed

    def mark_contained(self, action_type: str, target: str) -> None:
        """Reflect an executed action: the walkers stop seeing edges *from* that target."""
        if action_type in ("revoke_sessions", "lock_account", "isolate", "block", "kill_process", "rotate_credential",
                           "hold", "block_export", "force_logout"):
            self.contained.add(str(target))

    def _r(self, *parts: str) -> random.Random:
        h = hashlib.sha256(("|".join(parts) + f"|{self._seed}").encode()).hexdigest()
        return random.Random(int(h[:16], 16))

    def _ts(self, r: random.Random, back_min: int = 120) -> str:
        return (self._t0 - timedelta(minutes=r.randint(0, back_min))).isoformat()

    def _edges(self, a: str, rel: str, kinds: list[tuple[str, str]], n: int, r: random.Random, src: str) -> list[Edge]:
        out = []
        if a in self.contained:
            return out
        for i in range(n):
            label, typ = kinds[i % len(kinds)]
            out.append(Edge(a, rel, f"{label}-{r.randint(100, 999)}", self._ts(r), round(r.uniform(.6, 1.0), 2), src, typ))
        return out

    # ---- identity
    def sessions_for_user(self, user, window_min):
        r = self._r("sess", user); n = r.randint(1, 2 + int(4 * self.spread))
        return self._edges(user, "holds_session", [("sess", "session"), ("tok", "token")], n, r, "identity")

    def devices_for_user(self, user, window_min):
        r = self._r("dev", user); n = 1 + (1 if r.random() < self.spread else 0)
        kinds = [("LT", "device_managed")] + ([("BYOD", "device_unmanaged")] if self.spread > .4 else [])
        return self._edges(user, "logged_on_from", kinds, n, r, "identity")

    def groups_and_roles(self, user):
        r = self._r("grp", user)
        kinds = [("grp-retail-ops", "group")] + ([("role-cloud-admin", "admin_role")] if r.random() < self.spread * .6 else [])
        return [Edge(user, "member_of", k[0], self._ts(r), 1.0, "identity", k[1]) for k in kinds]

    def consented_apps(self, user, window_min):
        r = self._r("app", user)
        return self._edges(user, "consented", [("oauth-mailhelper", "oauth_app")], 1 if r.random() < self.spread * .5 else 0, r, "identity")

    # ---- endpoint
    def process_children(self, host, window_min):
        r = self._r("proc", host); n = r.randint(0, 1 + int(3 * self.spread))
        return self._edges(host, "spawned", [("proc-script", "host"), ("proc-archiver", "host")], n, r, "endpoint")

    def lateral_from(self, host, window_min):
        r = self._r("lat", host); n = r.randint(0, int(3 * self.spread))
        kinds = [("SRV", "server"), ("FS", "file_server"), ("DC", "domain_controller"), ("JMP", "jump_host")]
        return self._edges(host, "lateral_to", kinds, n, r, "endpoint")

    def hosts_for_user(self, user, window_min):
        r = self._r("uh", user); n = 1 + r.randint(0, int(2 * self.spread))
        return self._edges(user, "logged_on", [("LT", "host"), ("VDI", "host")], n, r, "endpoint")

    def files_written(self, host, window_min):
        r = self._r("fw", host); n = r.randint(0, int(2 * self.spread))
        return self._edges(host, "wrote", [("share-finance", "file_server")], n, r, "endpoint")

    # ---- network
    def flows_from(self, x, window_min):
        r = self._r("flow", x); n = r.randint(0, 1 + int(3 * self.spread))
        kinds = [("10.20.5", "server"), ("cbs-db", "core_banking_db"), ("10.41.9", "host")]
        return self._edges(x, "connected_to", kinds, n, r, "network")

    def dns_from(self, x, window_min):
        r = self._r("dns", x); n = r.randint(0, int(2 * self.spread))
        return self._edges(x, "resolved", [("young-domain", "domain")], n, r, "network")

    def rules_touched_by(self, principal, window_min):
        r = self._r("rule", principal); n = 1 if r.random() < self.spread * .4 else 0
        return self._edges(principal, "modified_rule", [("fw-rule", "firewall_rule")], n, r, "network")

    # ---- cloud
    def keys_and_roles(self, principal, window_min):
        r = self._r("key", principal); n = r.randint(0, 1 + int(2 * self.spread))
        return self._edges(principal, "assumed", [("role-deploy", "cloud_role"), ("akia", "access_key")], n, r, "cloud")

    def resources_touched(self, principal, window_min):
        r = self._r("res", principal); n = r.randint(0, 1 + int(2 * self.spread))
        kinds = [("bucket-logs", "bucket"), ("bucket-kyc", "storage_bucket_pii"), ("kms-main", "kms")]
        return self._edges(principal, "touched", kinds, n, r, "cloud")

    # ---- data
    def tables_queried(self, user, window_min):
        r = self._r("tbl", user); n = r.randint(0, 1 + int(2 * self.spread))
        return self._edges(user, "queried", [("tbl-customers", "table"), ("tbl-kyc", "table_pii")], n, r, "data")

    def downloads(self, user, window_min):
        r = self._r("dl", user); n = r.randint(0, int(2 * self.spread))
        return self._edges(user, "downloaded_from", [("sp-finance", "file_server")], n, r, "data")

    # ---- transaction
    def beneficiaries(self, account, window_min):
        r = self._r("ben", account); n = r.randint(0, 1 + int(2 * self.spread))
        kinds = [("ben", "beneficiary_account"), ("mule", "mule_account")]
        return self._edges(account, "sent_to", kinds, n, r, "transaction")

    def fan_in(self, account, window_min):
        r = self._r("fan", account); n = r.randint(0, int(3 * self.spread))
        return self._edges(account, "received_from", [("acct", "bank_account")], n, r, "transaction")

    def linked_accounts(self, account):
        r = self._r("link", account)
        return self._edges(account, "linked_to", [("acct", "bank_account")], 1 if r.random() < .5 else 0, r, "transaction")


__all__ = ["MockTenant", "TelemetrySource"]
