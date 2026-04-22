"""Shared test shim — a minimal Guard-shaped object that captures
emit_tool_audit() events without needing a real ACPGuard instance.

Previously duplicated in test_p1_controls.py; consolidated here in v24
so test_p2_controls.py can also reach for it when exercising controls
that emit audit rows (Q25) or wire into guard._incident_manager (Q29).
"""
from __future__ import annotations


class _Tenant:
    business_unit = "test-bu"


class _Config:
    agent_name = "test-agent"
    tenant = _Tenant()


class _FakeGuard:
    """Minimal guard substitute: exposes ``_emit`` + a config shim so
    emit_tool_audit() can walk guard.config.agent_name and
    guard.config.tenant.business_unit without crashing."""

    def __init__(self) -> None:
        self.events: list = []
        self.config = _Config()

    def _emit(self, event) -> None:
        self.events.append(event)


class _FakeIncidentManager:
    """Captures incidents that controls auto-report via
    guard._incident_manager.report(). Used by Q29/Q25 emission tests."""

    def __init__(self) -> None:
        self.reported: list[dict] = []

    def report(self, incident_type: str, **kwargs) -> None:
        self.reported.append({"incident_type": incident_type, **kwargs})


class _FakeGuardWithIncidents(_FakeGuard):
    """Guard shim with an attached _incident_manager — mirrors the
    v23 auto-wire that ACPGuard.__init__ does for real guards."""

    def __init__(self) -> None:
        super().__init__()
        self._incident_manager = _FakeIncidentManager()
