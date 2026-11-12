"""Q36: MCP Server Trust & Attestation.

Every agent that talks to an MCP server inherits that server's tool
supply chain. Q20 AgentAuthenticator authenticates the *agent*; Q36
mirrors the same shape for the *server* an agent connects to.

Threat model covered:

1. URL hijack — attacker swaps MCP URL in env/DNS/proxy.
2. Tool drift — legitimate server ships a new tool definition overnight
   that the agent starts using silently.
3. Supply-chain compromise — upstream server image tampered; tool
   definitions unchanged but execution behaviour differs.
4. Cross-tenant poisoning — shared MCP server returns tool results
   tainted by another tenant's request.

Three enforcement modes:

* ``strict``  — only URLs on the allowlist for the BU/agent are accepted;
  everything else is rejected immediately (banking, regulated).
* ``tofu``    — trust on first use: fingerprint + manifest are pinned on
  first connection, any subsequent mismatch blocks + escalates until an
  operator approves (enterprise default).
* ``observe`` — log everything, never block (dev / non-prod).

Usage:

    from acp.controls.mcp_trust import MCPServerTrust
    trust = MCPServerTrust(mode="tofu", guard=self)
    trust.check_connection(
        agent_id="agent_123",
        bu="fin-bu",
        mcp_url="https://mcp.example.com",
        tls_fingerprint_sha256="ab:cd:...",
        tool_manifest_sha256="3c5d...",
    )
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

logger = logging.getLogger("acp.mcp_trust")

Mode = Literal["strict", "tofu", "observe"]
Status = Literal["trusted", "pending", "drifted", "blocked"]


@dataclass
class MCPServerRecord:
    """One (agent_id, mcp_url) trust record.

    The record is keyed by (agent_id, mcp_url) because the same MCP
    server may be trusted for one agent but not another — per-agent BU
    policies diverge in multi-tenant deployments.
    """

    agent_id: str
    bu: str
    mcp_url: str
    tls_fingerprint: str = ""
    tool_manifest: str = ""
    status: Status = "pending"
    first_seen_at: float = 0.0
    last_seen_at: float = 0.0
    approved_by: str = ""
    approved_at: float = 0.0
    notes: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.agent_id, self.mcp_url)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "bu": self.bu,
            "mcp_url": self.mcp_url,
            "tls_fingerprint": self.tls_fingerprint,
            "tool_manifest": self.tool_manifest,
            "status": self.status,
            "first_seen_at": self.first_seen_at,
            "last_seen_at": self.last_seen_at,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
            "notes": self.notes,
        }


class MCPServerBlocked(Exception):
    """Raised when an MCP connection is rejected by policy.

    ``reason`` is a short machine-readable tag:
    ``not_on_allowlist`` / ``fingerprint_drift`` / ``manifest_drift`` /
    ``malformed_url`` / ``missing_manifest`` / ``scan_verdict``.
    """

    def __init__(self, mcp_url: str, reason: str, details: str = ""):
        self.mcp_url = mcp_url
        self.reason = reason
        self.details = details
        super().__init__(f"[Q36] MCP server blocked: {mcp_url} ({reason}) — {details}")


class MCPServerTrust:
    """Per-(agent, MCP server) trust store with three enforcement modes.

    Usage on an ACPGuard that already owns an incident_manager:

        guard._mcp_trust = MCPServerTrust(mode="tofu", guard=guard)

    Then call ``check_connection()`` at every MCP handshake. The control
    raises ``MCPServerBlocked`` on policy violation (strict & tofu
    drift) and emits audit + incident rows for every state change.
    """

    VALID_MODES = ("strict", "tofu", "observe")

    def __init__(
        self,
        mode: Mode = "tofu",
        allowlist: dict[str, Iterable[str]] | None = None,
        *,
        guard: Any | None = None,
    ) -> None:
        if mode not in self.VALID_MODES:
            raise ValueError(f"Invalid mode '{mode}'. Must be one of {self.VALID_MODES}")
        self.mode: Mode = mode
        self.allowlist: dict[str, list[str]] = {
            bu: list(urls) for bu, urls in (allowlist or {}).items()
        }
        self.guard = guard
        self._records: dict[tuple[str, str], MCPServerRecord] = {}
        self._scan_verdicts: dict[str, dict[str, Any]] = {}      # mcp_url -> pre-install scan verdict

    # ── Mode control (hot-reload support) ──────────────────────

    def set_mode(self, mode: Mode) -> None:
        """Switch enforcement mode at runtime.

        Operators use this during incident response — flip to ``observe``
        while debugging a false positive, then back to ``tofu`` once the
        legitimate server's manifest is re-pinned.
        """
        if mode not in self.VALID_MODES:
            raise ValueError(f"Invalid mode '{mode}'. Must be one of {self.VALID_MODES}")
        old = self.mode
        self.mode = mode
        logger.info(
            f"[Q36] Mode changed: {old} → {mode}",
            extra={"event": "control_action", "acp_control_q": "Q36"},
        )

    # ── Allowlist management ──────────────────────────────────

    def add_allowed(self, bu: str, url_pattern: str) -> None:
        """Add a URL (or fnmatch glob) to the allowlist for a BU."""
        self.allowlist.setdefault(bu, []).append(url_pattern)

    def remove_allowed(self, bu: str, url_pattern: str) -> bool:
        """Remove a URL pattern; returns True if it was present."""
        urls = self.allowlist.get(bu, [])
        if url_pattern in urls:
            urls.remove(url_pattern)
            return True
        return False

    def is_allowed(self, bu: str, mcp_url: str) -> bool:
        """fnmatch-based allowlist check.

        Supports globs like ``https://*.internal.acme.com`` so ops teams
        don't have to enumerate every subdomain.
        """
        for pattern in self.allowlist.get(bu, []):
            if pattern == mcp_url or fnmatch.fnmatchcase(mcp_url, pattern):
                return True
        return False

    # ── Main entry point ──────────────────────────────────────

    # ── Pre-install scan verdicts (scanners/scan_skills.py, SkillSpector) ──

    def set_scan_verdict(self, mcp_url: str, recommendation: str, *, risk_score: int | None = None,
                         tool: str = "skillspector") -> None:
        """Record what a pre-install scan said about an MCP server or the skill that ships it.
        ``DO_NOT_INSTALL`` blocks every later ``check_connection`` for that URL (strict and tofu); ``SAFE`` or
        ``CAUTION`` is kept for the record and lifts an earlier block."""
        rec = str(recommendation or "").upper()
        if rec not in ("SAFE", "CAUTION", "DO_NOT_INSTALL"):
            raise ValueError("recommendation must be SAFE, CAUTION or DO_NOT_INSTALL")
        self._scan_verdicts[mcp_url] = {"recommendation": rec, "risk_score": risk_score, "tool": tool,
                                        "recorded_at": time.time()}
        self._emit_audit(action="scan_verdict", agent_id="", bu="", mcp_url=mcp_url, reason=rec.lower())

    def scan_verdict(self, mcp_url: str) -> dict[str, Any] | None:
        v = self._scan_verdicts.get(mcp_url)
        return dict(v) if v else None

    def check_connection(
        self,
        *,
        agent_id: str,
        bu: str,
        mcp_url: str,
        tls_fingerprint_sha256: str = "",
        tool_manifest_sha256: str = "",
    ) -> MCPServerRecord:
        """Validate an MCP server connection against policy.

        Behaviour by mode:

        * ``strict``  — reject unless ``mcp_url`` is on ``allowlist[bu]``.
        * ``tofu``    — pin fingerprint + manifest on first call; block on
          any subsequent mismatch (fingerprint OR manifest) until operator
          approval.
        * ``observe`` — record everything, never raise.

        Returns the stored record. Raises ``MCPServerBlocked`` on policy
        violation (except in observe mode).
        """
        if not mcp_url or not mcp_url.startswith(("http://", "https://")):
            self._emit_audit(
                action="block",
                agent_id=agent_id,
                bu=bu,
                mcp_url=mcp_url or "",
                reason="malformed_url",
            )
            if self.mode == "observe":
                return self._record_or_create(agent_id, bu, mcp_url or "", status="blocked")
            raise MCPServerBlocked(mcp_url or "", "malformed_url", "URL must start with http:// or https://")

        # A pre-install scan said DO_NOT_INSTALL: no mode trusts it, an allowlist entry included. Observe mode
        # records the block and lets the call through, as it does for every other violation.
        verdict = self._scan_verdicts.get(mcp_url)
        if verdict and verdict.get("recommendation") == "DO_NOT_INSTALL":
            detail = f"{verdict.get('tool', 'scan')} risk score {verdict.get('risk_score')}"
            rec = self._record_or_create(agent_id, bu, mcp_url, status="blocked")
            rec.status = "blocked"
            rec.notes = f"pre-install scan: DO_NOT_INSTALL ({detail})"
            rec.last_seen_at = time.time()
            if not rec.first_seen_at:
                rec.first_seen_at = rec.last_seen_at
            self._emit_audit(action="block", agent_id=agent_id, bu=bu, mcp_url=mcp_url, reason="scan_verdict")
            if self.mode == "observe":
                return rec
            self._page_incident(agent_id, bu, mcp_url, "MCP_SERVER_UNTRUSTED", f"pre-install scan: DO_NOT_INSTALL ({detail})")
            raise MCPServerBlocked(mcp_url, "scan_verdict", f"pre-install scan says DO_NOT_INSTALL ({detail})")

        key = (agent_id, mcp_url)
        record = self._records.get(key)
        now = time.time()

        # Strict mode — allowlist is the only gate.
        if self.mode == "strict":
            return self._check_strict(agent_id, bu, mcp_url, tls_fingerprint_sha256, tool_manifest_sha256, now)

        # Observe — log and return; never raise.
        if self.mode == "observe":
            return self._check_observe(agent_id, bu, mcp_url, tls_fingerprint_sha256, tool_manifest_sha256, now)

        # TOFU — pin on first use, block on drift.
        return self._check_tofu(record, agent_id, bu, mcp_url, tls_fingerprint_sha256, tool_manifest_sha256, now)

    # ── Per-mode handlers ─────────────────────────────────────

    def _check_strict(
        self,
        agent_id: str,
        bu: str,
        mcp_url: str,
        tls_fp: str,
        manifest: str,
        now: float,
    ) -> MCPServerRecord:
        if not self.is_allowed(bu, mcp_url):
            self._emit_audit(action="block", agent_id=agent_id, bu=bu, mcp_url=mcp_url, reason="not_on_allowlist")
            self._page_incident(agent_id, bu, mcp_url, "MCP_SERVER_UNTRUSTED", f"strict mode; URL not on allowlist for BU={bu}")
            raise MCPServerBlocked(mcp_url, "not_on_allowlist", f"strict mode; URL not on allowlist for BU={bu}")

        rec = self._record_or_create(agent_id, bu, mcp_url)
        rec.tls_fingerprint = tls_fp or rec.tls_fingerprint
        rec.tool_manifest = manifest or rec.tool_manifest
        rec.status = "trusted"
        rec.last_seen_at = now
        if not rec.first_seen_at:
            rec.first_seen_at = now
        self._emit_audit(action="allow", agent_id=agent_id, bu=bu, mcp_url=mcp_url, reason="on_allowlist")
        return rec

    def _check_observe(
        self,
        agent_id: str,
        bu: str,
        mcp_url: str,
        tls_fp: str,
        manifest: str,
        now: float,
    ) -> MCPServerRecord:
        rec = self._record_or_create(agent_id, bu, mcp_url)
        rec.tls_fingerprint = tls_fp or rec.tls_fingerprint
        rec.tool_manifest = manifest or rec.tool_manifest
        rec.last_seen_at = now
        if not rec.first_seen_at:
            rec.first_seen_at = now
        rec.status = "trusted"  # observe == nothing is ever blocked
        self._emit_audit(action="observe", agent_id=agent_id, bu=bu, mcp_url=mcp_url, reason="observe_mode")
        return rec

    def _check_tofu(
        self,
        record: MCPServerRecord | None,
        agent_id: str,
        bu: str,
        mcp_url: str,
        tls_fp: str,
        manifest: str,
        now: float,
    ) -> MCPServerRecord:
        # TOFU requires a manifest hash — without it we can't detect drift.
        if not manifest:
            self._emit_audit(action="block", agent_id=agent_id, bu=bu, mcp_url=mcp_url, reason="missing_manifest")
            raise MCPServerBlocked(mcp_url, "missing_manifest", "TOFU requires tool_manifest_sha256 on every connection")

        if record is None:
            # First-use pin — explicit allowlist entry upgrades status to
            # trusted, otherwise status stays ``pending`` so operators can
            # approve before the pin becomes sticky.
            rec = self._record_or_create(agent_id, bu, mcp_url)
            rec.tls_fingerprint = tls_fp
            rec.tool_manifest = manifest
            rec.first_seen_at = now
            rec.last_seen_at = now
            rec.status = "trusted" if self.is_allowed(bu, mcp_url) else "pending"
            self._emit_audit(
                action="tofu_pinned",
                agent_id=agent_id,
                bu=bu,
                mcp_url=mcp_url,
                reason=f"first_seen; status={rec.status}",
            )
            return rec

        # Existing record — check for drift.
        record.last_seen_at = now

        fingerprint_drift = (
            record.tls_fingerprint
            and tls_fp
            and record.tls_fingerprint != tls_fp
        )
        manifest_drift = record.tool_manifest != manifest

        if fingerprint_drift and record.status != "trusted":
            # Record is pending/blocked AND fingerprint changed — treat as
            # escalated drift signal.
            pass  # falls through to manifest-drift handling

        if fingerprint_drift:
            record.status = "blocked"
            self._emit_audit(
                action="fingerprint_drift",
                agent_id=agent_id,
                bu=bu,
                mcp_url=mcp_url,
                reason=f"expected={record.tls_fingerprint[:16]}... got={tls_fp[:16]}...",
            )
            self._page_incident(
                agent_id, bu, mcp_url,
                "MCP_SERVER_UNTRUSTED",
                f"TLS fingerprint drift — pinned={record.tls_fingerprint[:16]}..., now={tls_fp[:16]}...",
            )
            raise MCPServerBlocked(mcp_url, "fingerprint_drift", f"pinned={record.tls_fingerprint[:16]}... got={tls_fp[:16]}...")

        if manifest_drift:
            record.status = "drifted"
            diff = f"pinned={record.tool_manifest[:16]}..., now={manifest[:16]}..."
            self._emit_audit(
                action="manifest_drift",
                agent_id=agent_id,
                bu=bu,
                mcp_url=mcp_url,
                reason=diff,
            )
            self._page_incident(
                agent_id, bu, mcp_url,
                "MCP_MANIFEST_DRIFT",
                f"Tool manifest hash changed — {diff}. Review diff before approving.",
            )
            raise MCPServerBlocked(mcp_url, "manifest_drift", diff)

        # No drift — connection accepted.
        if record.status == "pending" and self.is_allowed(bu, mcp_url):
            # Allowlist updated since first use — promote to trusted.
            record.status = "trusted"

        self._emit_audit(
            action="allow",
            agent_id=agent_id,
            bu=bu,
            mcp_url=mcp_url,
            reason=f"status={record.status}",
        )
        return record

    # ── Operator approval ─────────────────────────────────────

    def approve(self, agent_id: str, mcp_url: str, operator_email: str, notes: str = "") -> bool:
        """Transition a pending/drifted/blocked record to trusted.

        Called from the dashboard ``/mcp-trust`` page when an operator
        has reviewed the manifest diff and signed off.
        """
        rec = self._records.get((agent_id, mcp_url))
        if rec is None:
            return False
        rec.status = "trusted"
        rec.approved_by = operator_email
        rec.approved_at = time.time()
        rec.notes = notes or rec.notes
        self._emit_audit(
            action="approve",
            agent_id=agent_id,
            bu=rec.bu,
            mcp_url=mcp_url,
            reason=f"approved_by={operator_email}",
        )
        return True

    def re_pin(self, agent_id: str, mcp_url: str, new_manifest: str, new_fingerprint: str = "") -> bool:
        """Re-pin the manifest (or fingerprint) after operator approval.

        Use this when an intentional server upgrade happens and the new
        state should become the new trusted baseline.
        """
        rec = self._records.get((agent_id, mcp_url))
        if rec is None:
            return False
        rec.tool_manifest = new_manifest
        if new_fingerprint:
            rec.tls_fingerprint = new_fingerprint
        rec.status = "trusted"
        self._emit_audit(
            action="re_pinned",
            agent_id=agent_id,
            bu=rec.bu,
            mcp_url=mcp_url,
            reason="manifest/fingerprint re-pinned",
        )
        return True

    # ── Read helpers ──────────────────────────────────────────

    def get(self, agent_id: str, mcp_url: str) -> MCPServerRecord | None:
        return self._records.get((agent_id, mcp_url))

    def list_records(self, *, bu: str | None = None, status: Status | None = None) -> list[MCPServerRecord]:
        out = list(self._records.values())
        if bu is not None:
            out = [r for r in out if r.bu == bu]
        if status is not None:
            out = [r for r in out if r.status == status]
        return out

    def pending_approvals(self) -> list[MCPServerRecord]:
        return self.list_records(status="pending") + self.list_records(status="drifted")

    # ── Internal helpers ──────────────────────────────────────

    def _record_or_create(self, agent_id: str, bu: str, mcp_url: str, status: Status = "pending") -> MCPServerRecord:
        key = (agent_id, mcp_url)
        rec = self._records.get(key)
        if rec is None:
            rec = MCPServerRecord(agent_id=agent_id, bu=bu, mcp_url=mcp_url, status=status)
            self._records[key] = rec
        return rec

    def _emit_audit(self, *, action: str, agent_id: str, bu: str, mcp_url: str, reason: str) -> None:
        """Fire a guard-bus audit row.

        Every state transition emits one row so the dashboard Audit page
        and compliance exports carry a full Q36 timeline. State-changing
        actions also push the current record to the dashboard's
        ``/api/mcp-trust/ingest`` endpoint so operators can review
        pending/drifted records on the dedicated page.
        """
        try:
            from ..observability._audit_emit import emit_tool_audit
            emit_tool_audit(
                self.guard,
                tool_name=f"q36_mcp_trust.{action}",
                args={
                    "agent_id": agent_id,
                    "bu": bu,
                    "mcp_url": mcp_url,
                    "mode": self.mode,
                },
                result={"reason": reason},
                success=action in ("allow", "approve", "tofu_pinned", "observe", "re_pinned"),
                span_type="control_decision",
                error=reason if action in ("block", "fingerprint_drift", "manifest_drift") else None,
                extra_metadata={"acp_control_q": "Q36"},
            )
        except Exception:
            # Telemetry must never break enforcement.
            pass

        # Push state transitions to the dashboard so operators see drifts on
        # the /mcp-trust page. Skip ``allow`` (happy path) to avoid one HTTP
        # call per MCP hit — dashboard only cares about deltas.
        if action in ("allow", "observe"):
            return
        self._push_dashboard(agent_id=agent_id, bu=bu, mcp_url=mcp_url, action=action)

    def _push_dashboard(self, *, agent_id: str, bu: str, mcp_url: str, action: str) -> None:
        """Best-effort upsert to /api/mcp-trust/ingest."""
        import os
        dashboard_url = (os.environ.get("ACP_DASHBOARD_URL", "") or "").rstrip("/")
        api_key = os.environ.get("ACP_API_KEY", "") or ""
        if not dashboard_url:
            return
        rec = self._records.get((agent_id, mcp_url))
        if rec is None:
            return
        try:
            import httpx
            payload = rec.to_dict()
            payload["mode"] = self.mode
            with httpx.Client(timeout=3, headers={"X-API-Key": api_key}) as client:
                client.post(f"{dashboard_url}/api/mcp-trust/ingest", json=payload)
        except Exception as e:
            logger.debug(f"[Q36] dashboard push failed ({action}): {e}")

    def _page_incident(self, agent_id: str, bu: str, mcp_url: str, incident_type: str, details: str) -> None:
        """Auto-create a Q27 incident when a block or drift is detected.

        Falls back silently if the guard doesn't carry an incident
        manager — enforcement still happens, it just doesn't page.
        """
        mgr = getattr(self.guard, "_incident_manager", None)
        if mgr is None:
            return
        try:
            mgr.report(
                incident_type,
                agent_id=agent_id,
                bu=bu,
                details=f"MCP server {mcp_url}: {details}",
                title=f"{incident_type} on {mcp_url}",
            )
        except Exception as e:
            logger.error(f"[Q36] Failed to page incident {incident_type}: {e}")


# ── Convenience helpers ──────────────────────────────────────


def compute_manifest_sha256(tool_definitions: list[dict[str, Any]]) -> str:
    """Canonicalise + SHA-256 an MCP server's tool manifest.

    The manifest is sorted by tool name (and keys within each tool) so
    the hash is stable across different serialisation orderings.
    """
    canonical = json.dumps(
        sorted(tool_definitions, key=lambda t: t.get("name", "")),
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
