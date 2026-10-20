"""ACPDashboardReporter — Connects any ACP-governed agent to the central dashboard.

This is the bridge between an agent running anywhere (EC2, Lambda, Databricks,
Azure, on-prem) and the ACP Dashboard that monitors it.

Usage:
    from acp import ACPConfig, ACPGuard
    from acp.reporter import ACPDashboardReporter

    config = ACPConfig(agent_name="my-agent", ...)
    guard = ACPGuard(config)

    reporter = ACPDashboardReporter(guard, dashboard_url="https://acp.company.com")
    reporter.start()

    # ... agent runs with guard.pre_tool_call / post_tool_call ...

    reporter.stop()

Environment variables:
    ACP_DASHBOARD_URL — Dashboard base URL (e.g. https://acp.company.com)
    ACP_AGENT_ID      — Pre-assigned agent ID (skip registration)
    ACP_HEARTBEAT_SEC — Heartbeat interval in seconds (default: 10)
"""

from __future__ import annotations

import atexit
import logging
import os
import threading
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .guard import ACPGuard

logger = logging.getLogger("acp.reporter")


class ACPDashboardReporter:
    """Reports agent metrics to the ACP Dashboard via heartbeat API.

    Handles:
      - One-time registration (POST /api/agents/register)
      - Periodic heartbeat (POST /api/agents/{id}/heartbeat)
      - Graceful shutdown with final status
      - Auto-reconnect on network failures
    """

    def __init__(
        self,
        guard: ACPGuard,
        dashboard_url: str | None = None,
        heartbeat_sec: int | None = None,
        framework: str | None = None,
        endpoint: str | None = None,
        process_name: str | None = None,
        extra_config: dict[str, Any] | None = None,
    ):
        self.guard = guard
        self.dashboard_url = (
            dashboard_url
            or os.environ.get("ACP_DASHBOARD_URL", "")
        ).rstrip("/")
        self.heartbeat_sec = heartbeat_sec or int(os.environ.get("ACP_HEARTBEAT_SEC", "10"))
        self.framework = framework or os.environ.get("ACP_FRAMEWORK", "custom")
        self.endpoint = endpoint or os.environ.get("ACP_AGENT_ENDPOINT", "")
        self.process_name = process_name or os.environ.get("ACP_PROCESS_NAME", "")
        self.process_type = os.environ.get("ACP_PROCESS_TYPE", "")
        self.extra_config = extra_config or {}
        self._api_key = os.environ.get("ACP_API_KEY", "")

        self.agent_id: str | None = os.environ.get("ACP_AGENT_ID")
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._registered = False
        self._registration_error: str = ""
        self._registration_attempts: int = 0
        self._last_heartbeat_at: float | None = None
        self._fetched_governance_config: dict | None = None
        self._pending_audit: list[dict] = []
        self._audit_lock = threading.Lock()
        self._pending_traces: list[dict] = []
        self._trace_lock = threading.Lock()
        self._tool_starts: dict[str, float] = {}

    def start(self) -> str | None:
        """Register with dashboard and start background heartbeat.

        Returns the agent_id on success, None if dashboard is unreachable.
        """
        if not self.dashboard_url:
            logger.warning("[Reporter] ACP_DASHBOARD_URL not set — heartbeat disabled")
            return None

        # Loud warning if API key missing — without it the first call to
        # /api/agents/register returns 401 and the SDK gives up silently.
        # Developers waste time wondering why their agent doesn't appear.
        if not self._api_key:
            logger.warning(
                "[Reporter] ACP_API_KEY not set — dashboard will reject register/heartbeat "
                "with 401. Get the key from the onboarding Setup Instructions panel."
            )

        # Register if no agent_id
        if not self.agent_id:
            self.agent_id = self._register()

        if not self.agent_id:
            logger.warning(
                "[Reporter] Registration failed — heartbeat disabled",
                extra={"acp_error": self._registration_error, "acp_attempts": self._registration_attempts},
            )
            return None

        self._registered = True
        self._session_id = None

        # Pull the dashboard's canonical governance_config so policies the
        # operator set in the wizard (disabled_controls, tool allowlist,
        # budget_mode, etc.) take effect immediately — instead of the SDK
        # running with whichever defaults govern() happened to be called with.
        fetched = self.fetch_governance_config()
        if fetched:
            try:
                self._apply_fetched_governance_config(fetched)
                logger.info(
                    "[Reporter] Governance config synced from dashboard",
                    extra={"acp_agent_id": self.agent_id,
                           "acp_enabled_controls": len(fetched.get("enabled_controls", []) or []),
                           "acp_disabled_controls": fetched.get("disabled_controls") or [],
                           "acp_tool_default_deny": (fetched.get("tool_permissions") or {}).get("default_deny"),
                           "acp_tool_allowlist_size": len((fetched.get("tool_permissions") or {}).get("allowlist") or [])},
                )
            except Exception as e:
                logger.warning(f"[Reporter] Failed to apply fetched config: {e}")

        # Register as event handler to capture tool call events for audit log
        self.guard.on_event(self._on_acp_event)

        # Create session in dashboard
        self._create_session()

        # Start background heartbeat thread
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._heartbeat_loop,
            name=f"acp-heartbeat-{self.guard.config.agent_name}",
            daemon=True,
        )
        self._thread.start()

        # Send final heartbeat on process exit
        atexit.register(self._shutdown)

        logger.info(
            f"[Reporter] Started: {self.guard.config.agent_name} → "
            f"{self.dashboard_url} (every {self.heartbeat_sec}s)"
        )
        return self.agent_id

    def stop(self, status: str = "stopped") -> None:
        """Stop heartbeat and send final status."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

        # Close session with final metrics
        if self._registered:
            self._close_session(status)

        # Final heartbeat with stopped status
        if self._registered and self.agent_id:
            self._send_heartbeat(status_override=status)
            logger.info(f"[Reporter] Stopped: {self.agent_id}")

    def _on_acp_event(self, event: Any) -> None:
        """Capture tool call events for audit log with full context."""
        _tool_key = event.data.get("tool", "")
        _duration_ms = 0
        if event.event_type == "tool_call_start":
            self._tool_starts[_tool_key] = event.timestamp
        elif event.event_type == "tool_call_end":
            _start = self._tool_starts.pop(_tool_key, None)
            if _start:
                _duration_ms = max(0, int((event.timestamp - _start) * 1000))
        if event.event_type in ("tool_call_start", "tool_call_end"):
            # Pull sandbox context off the current request (contextvar) so
            # audit rows emitted while handling a probe get tagged with
            # the dashboard's sandbox_run_id. Dashboard's /api/audit/batch
            # writes this into audit_log.sandbox_run_id (migration 017)
            # so the production Audit view can filter probe traffic out
            # by default.
            try:
                from .request_context import get_sandbox_run_id
                _sandbox_run_id = get_sandbox_run_id()
            except Exception:
                _sandbox_run_id = None

            entry = {
                "agent_id": self.agent_id or "",
                "agent_name": self.guard.config.agent_name,
                "tool_name": event.data.get("tool", ""),
                "bu": self.guard.config.tenant.business_unit,
                "process_name": self.process_name,
                "process_type": self.process_type,
                "session_id": self._session_id or "",
                "user_role": event.data.get("user_role", "default"),
                "allowed": event.data.get("success", True) if event.event_type == "tool_call_end" else True,
                "reason": event.data.get("error", "") or "",
                "args": event.data.get("args", {}),
                "result_summary": str(event.data.get("result", ""))[:500] if event.event_type == "tool_call_end" else "",
                "cost_usd": event.data.get("cost_usd", 0) or event.data.get("total_cost", 0) or 0,
                "tokens": event.data.get("tokens", 0) or event.data.get("tokens_used", 0) or 0,
                "iteration": event.data.get("iteration", 0),
                "duration_ms": event.data.get("duration_ms", 0) or _duration_ms,
                "span_type": event.data.get("span_type", "tool_call"),
                "framework": event.data.get("framework", "") or self.framework or "",
                "tier": self.guard.config.autonomy.default_tier.value,
                "timestamp": event.timestamp,
                "sandbox_run_id": _sandbox_run_id,  # NULL in production traffic
            }
            with self._audit_lock:
                self._pending_audit.append(entry)

        # Capture trace spans for deep logging
        if event.event_type == "tool_call_end":
            trace_entry = {
                "span_id": f"sp_{event.timestamp:.0f}_{id(event) % 10000:04d}",
                "trace_id": self._session_id or "",
                "parent_id": event.data.get("parent_id"),
                "agent_id": self.agent_id or "",
                "agent_name": self.guard.config.agent_name,
                "session_id": self._session_id or "",
                "bu": self.guard.config.tenant.business_unit,
                "process_name": self.process_name,
                "name": event.data.get("tool", ""),
                "span_type": event.data.get("span_type", "tool_call"),
                "llm_model": event.data.get("llm_model", ""),
                "llm_prompt": str(event.data.get("llm_prompt", ""))[:5000],
                "llm_response": str(event.data.get("llm_response", ""))[:5000],
                "prompt_tokens": event.data.get("prompt_tokens", 0),
                "completion_tokens": event.data.get("completion_tokens", 0),
                "total_tokens": event.data.get("tokens", 0) or event.data.get("tokens_used", 0) or 0,
                "input_data": event.data.get("args", {}),
                "output_data": {"result": str(event.data.get("result", ""))[:2000]},
                "status": "completed" if event.data.get("success", True) else "failed",
                "error": event.data.get("error"),
                "cost_usd": event.data.get("cost_usd", 0) or 0,
                "duration_ms": event.data.get("duration_ms", 0) or _duration_ms,
                "metadata": {},
            }
            with self._trace_lock:
                self._pending_traces.append(trace_entry)

    def _flush_traces(self) -> None:
        """Send buffered trace spans to dashboard."""
        with self._trace_lock:
            if not self._pending_traces:
                return
            batch = self._pending_traces[:]
            self._pending_traces.clear()

        try:
            import httpx
            with httpx.Client(timeout=5, headers={"X-API-Key": self._api_key}) as client:
                client.post(f"{self.dashboard_url}/api/traces/batch", json=batch)
        except Exception as e:
            logger.debug(f"[Reporter] Trace flush failed: {e}")

    def _flush_audit(self) -> None:
        """Send buffered audit entries to dashboard."""
        with self._audit_lock:
            if not self._pending_audit:
                return
            batch = self._pending_audit[:]
            self._pending_audit.clear()

        try:
            import httpx
            with httpx.Client(timeout=5, headers={"X-API-Key": self._api_key}) as client:
                client.post(
                    f"{self.dashboard_url}/api/audit/batch",
                    json=batch,
                )
        except Exception as e:
            logger.debug(f"[Reporter] Audit flush failed: {e}")

    def _register(self) -> str | None:
        """POST /api/agents/register to get an agent_id.

        Retries with exponential backoff on transient failures. On 409
        Conflict (agent already registered under the same agent_code),
        falls back to looking up the existing agent_id by agent_code so
        the heartbeat loop can still attach to the pre-created row.
        """
        try:
            import httpx
        except ImportError:
            logger.error("[Reporter] httpx not installed. pip install httpx")
            self._registration_error = "httpx missing"
            return None

        config = self.guard.config
        # Build governance_config from current guard config
        gc = {}
        gc["loop_guard"] = {"max_iterations": config.loop_guard.max_iterations, "token_budget": config.loop_guard.token_budget}
        gc["cost"] = {"budget_per_task_usd": config.cost.budget_per_task_usd, "budget_mode": config.cost.budget_mode}
        gc["autonomy"] = {"default_tier": config.autonomy.default_tier.value}
        if hasattr(config, "security"):
            gc["security"] = {"data_classification": getattr(config.security, "data_classification", "INTERNAL")}
        if hasattr(config, "sla"):
            gc["sla"] = {"latency_target_sec": config.sla.latency_p95_sec if hasattr(config.sla, "latency_p95_sec") else 5.0}

        payload = {
            "agent_code": getattr(self.guard, "_agent_code", None),
            "name": config.agent_name,
            "bu": config.tenant.business_unit,
            "framework": self.framework,
            "endpoint": self.endpoint,
            "max_iterations": config.loop_guard.max_iterations,
            "cost_budget": config.cost.budget_per_task_usd,
            "token_budget": config.loop_guard.token_budget,
            "autonomy_tier": config.autonomy.default_tier.value,
            "require_approval": bool(config.autonomy.require_approval_for),
            "process_name": self.process_name,
            "process_type": self.process_type,
            "license_key": os.environ.get("ACP_LICENSE_KEY", ""),
            "org_fingerprint": self._get_org_fingerprint(),
            "governance_config": gc,
            **self.extra_config,
        }

        max_attempts = 3
        last_err = ""
        for attempt in range(max_attempts):
            self._registration_attempts = attempt + 1
            try:
                with httpx.Client(timeout=10, headers={"X-API-Key": self._api_key}) as client:
                    resp = client.post(f"{self.dashboard_url}/api/agents/register", json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        agent_id = data.get("agent_id")
                        if agent_id:
                            self._registration_error = ""
                            # Dashboard dedupes by (name, bu) — surface whether
                            # this is a fresh register or a re-register so
                            # demo operators can tell which happened.
                            is_dedup = bool(data.get("deduplicated", False))
                            logger.info(
                                f"[Reporter] Registered ({'deduplicated — reusing existing' if is_dedup else 'new'})",
                                extra={"agent": config.agent_name, "agent_id": agent_id,
                                       "attempts": self._registration_attempts,
                                       "deduplicated": is_dedup},
                            )
                            return agent_id
                        last_err = f"response missing agent_id: {data}"
                    elif resp.status_code == 409:
                        # Agent already exists under this agent_code — look it up.
                        linked = self._link_by_agent_code(client, payload.get("agent_code"))
                        if linked:
                            logger.info(
                                "[Reporter] Linked to existing agent",
                                extra={"agent": config.agent_name, "agent_id": linked,
                                       "agent_code": payload.get("agent_code")},
                            )
                            self._registration_error = ""
                            return linked
                        last_err = f"409 Conflict, link lookup failed: {resp.text[:200]}"
                    elif 500 <= resp.status_code < 600:
                        last_err = f"{resp.status_code} server error: {resp.text[:200]}"
                    else:
                        last_err = f"{resp.status_code}: {resp.text[:200]}"
                        break  # 4xx other than 409 — don't retry
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"

            if attempt < max_attempts - 1:
                backoff = 2 ** attempt  # 1s, 2s, 4s
                logger.warning(
                    f"[Reporter] Registration attempt {attempt + 1}/{max_attempts} failed: {last_err} — retrying in {backoff}s",
                )
                time.sleep(backoff)

        self._registration_error = last_err
        logger.error(
            "[Reporter] Registration failed after retries",
            extra={"acp_agent": config.agent_name, "acp_attempts": max_attempts, "acp_error": last_err},
        )
        return None

    def _link_by_agent_code(self, client: Any, agent_code: str | None) -> str | None:
        """Look up an existing agent_id by agent_code.

        Used when register returns 409 Conflict (the agent was already
        created by onboarding or a previous run). Keeps the SDK able to
        attach and heartbeat even against older dashboard builds whose
        /register endpoint isn't idempotent.
        """
        if not agent_code:
            return None
        try:
            r = client.get(f"{self.dashboard_url}/api/agents", params={"agent_code": agent_code})
            if r.status_code == 200:
                body = r.json()
                rows = body if isinstance(body, list) else body.get("agents", [])
                for row in rows:
                    if (row.get("agent_code") or "").upper() == agent_code.upper():
                        return row.get("id") or row.get("agent_id")
        except Exception as e:
            logger.debug(f"[Reporter] link_by_agent_code failed: {e}")
        return None

    def fetch_governance_config(self) -> dict | None:
        """GET the dashboard's stored governance_config for this agent.

        Called after successful registration so the live SDK honours the
        policies an operator configured via the onboarding wizard
        (enabled_controls, disabled_controls, tool_permissions.allowlist,
        tool_permissions.default_deny, budget_mode, etc.) instead of
        falling back to local defaults. Best-effort: a 404 or network
        failure leaves the SDK on whatever config it had at construction.
        """
        if not self.dashboard_url or not self.agent_id:
            return None
        try:
            import httpx
            with httpx.Client(timeout=5, headers={"X-API-Key": self._api_key}) as client:
                r = client.get(f"{self.dashboard_url}/api/agents/{self.agent_id}/governance-config")
                if r.status_code == 200:
                    body = r.json()
                    gc = body.get("governance_config") if isinstance(body, dict) else None
                    if gc is None and isinstance(body, dict):
                        gc = body  # some endpoints return the config dict directly
                    if isinstance(gc, dict):
                        self._fetched_governance_config = gc
                        return gc
                else:
                    logger.debug(f"[Reporter] Governance-config fetch: HTTP {r.status_code}")
        except Exception as e:
            logger.debug(f"[Reporter] Governance-config fetch failed: {e}")
        return None

    def _apply_fetched_governance_config(self, gc: dict) -> None:
        """Merge a governance_config dict (from dashboard) into the live guard.

        Only mutates fields the dashboard actually provides — anything absent
        is left at whatever value ``govern()`` set up. This is intentionally
        lenient: the wizard stores a flat shape (``max_iterations``,
        ``cost_budget``) while older templates use a nested shape
        (``loop_guard.max_iterations``, ``cost.budget_per_task_usd``), so we
        read both and prefer the nested-if-present variant.
        """
        config = self.guard.config

        # ── Loop guard ──
        lg = gc.get("loop_guard") or {}
        max_iter = lg.get("max_iterations", gc.get("max_iterations"))
        token_budget = lg.get("token_budget", gc.get("token_budget"))
        if isinstance(max_iter, int) and max_iter > 0:
            config.loop_guard.max_iterations = max_iter
        if isinstance(token_budget, int) and token_budget > 0:
            config.loop_guard.token_budget = token_budget

        # ── Cost ──
        cost = gc.get("cost") or {}
        budget = cost.get("budget_per_task_usd", gc.get("cost_budget"))
        if isinstance(budget, (int, float)) and budget > 0:
            config.cost.budget_per_task_usd = float(budget)
        mode = cost.get("budget_mode")
        if isinstance(mode, str):
            config.cost.budget_mode = mode

        # ── Tool permissions (Q30) ──
        tp = gc.get("tool_permissions") or {}
        if "default_deny" in tp:
            config.tool_permissions.default_deny = bool(tp["default_deny"])
        allowlist = tp.get("allowlist")
        if isinstance(allowlist, list):
            config.tool_permissions.allowlist = [str(t) for t in allowlist]
        denylist = tp.get("denylist")
        if isinstance(denylist, list):
            config.tool_permissions.denylist = [str(t) for t in denylist]

        # ── Disabled controls ──
        disabled = gc.get("disabled_controls")
        if isinstance(disabled, list) and disabled:
            # Merge without duplicates, preserving anything govern() already set.
            existing = set(getattr(config, "disabled_controls", []) or [])
            config.disabled_controls = sorted(existing.union({str(q) for q in disabled}))

        # Let any live _ToolPermissionControl pick up the new allow/deny list.
        try:
            from .guard import _ToolPermissionControl
            from .controls.tool_permissions import AgentToolPolicy
            for ctrl in getattr(self.guard, "_controls", []) or []:
                if isinstance(ctrl, _ToolPermissionControl) and ctrl._matrix is not None:
                    ctrl._matrix.default_deny = config.tool_permissions.default_deny
                    ctrl._matrix.register_agent(
                        config.agent_name,
                        AgentToolPolicy(
                            allow_list=list(config.tool_permissions.allowlist or []),
                            deny_list=list(config.tool_permissions.denylist or []),
                            bu=config.tenant.business_unit,
                        ),
                    )
        except Exception as e:
            logger.debug(f"[Reporter] Could not re-wire Q30 matrix live: {e}")

    def registration_status(self) -> dict:
        """Structured snapshot of the SDK ↔ dashboard link state.

        Hosting apps can surface this in their own /health endpoint so
        ops can tell whether a running agent is actually being observed
        by the dashboard (vs. silently running un-reported).
        """
        thread_alive = bool(self._thread and self._thread.is_alive())
        return {
            "registered": bool(self._registered),
            "agent_id": self.agent_id,
            "agent_code": getattr(self.guard, "_agent_code", None),
            "dashboard_url": self.dashboard_url,
            "heartbeat_active": thread_alive and not self._stop_event.is_set(),
            "heartbeat_interval_sec": self.heartbeat_sec,
            "last_heartbeat_at": self._last_heartbeat_at,
            "registration_attempts": self._registration_attempts,
            "registration_error": self._registration_error,
            "fetched_governance_config": bool(self._fetched_governance_config),
        }

    def _heartbeat_loop(self) -> None:
        """Background thread: send heartbeat every N seconds."""
        while not self._stop_event.is_set():
            self._send_heartbeat()
            self._flush_audit()
            self._flush_traces()
            self._stop_event.wait(self.heartbeat_sec)

    def _send_heartbeat(self, status_override: str | None = None) -> bool:
        """POST /api/agents/{id}/heartbeat with current metrics."""
        if not self.agent_id or not self.dashboard_url:
            return False

        try:
            import httpx

            config = self.guard.config
            metrics = self.guard.get_metrics()
            controls_status = metrics.pop("controls_status", {})

            payload = {
                "status": status_override or metrics.get("status", "active"),
                "iterations": metrics.get("iterations", 0),
                "cost_usd": round(metrics.get("cost_usd", 0), 4),
                "tool_calls": metrics.get("tool_calls", 0),
                "override_rate": round(metrics.get("override_rate", 0), 4),
                "accuracy": 0,  # computed externally
                "pending_approvals": 0,
                # Include agent metadata for auto-registration (if agent_id not in dashboard)
                "agent_name": config.agent_name,
                "bu": config.tenant.business_unit,
                "framework": self.framework,
                "max_iterations": config.loop_guard.max_iterations,
                "cost_budget": config.cost.budget_per_task_usd,
                "token_budget": config.loop_guard.token_budget,
                "autonomy_tier": config.autonomy.default_tier.value if hasattr(config.autonomy.default_tier, "value") else str(config.autonomy.default_tier),
                "is_workflow": bool(self.extra_config.get("is_workflow")),
                "sub_agents": self.extra_config.get("sub_agents", []),
                "org_fingerprint": self._get_org_fingerprint(),
                # Control-specific metrics from wired controls
                "controls_status": controls_status,
            }

            with httpx.Client(timeout=5, headers={"X-API-Key": self._api_key}) as client:
                resp = client.post(
                    f"{self.dashboard_url}/api/agents/{self.agent_id}/heartbeat",
                    json=payload,
                )
                if resp.status_code == 200:
                    self._last_heartbeat_at = time.time()
                    data = resp.json()
                    # Check if dashboard sent a stop/pause command
                    action = data.get("action")
                    if action == "stop":
                        force = data.get("force", False)
                        logger.warning(f"[Reporter] {'KILL' if force else 'STOP'} command received: {data.get('reason', '')}")
                        self._handle_stop_command(force=force)
                    elif action == "pause":
                        logger.warning(f"[Reporter] PAUSE command received — governance controls suspended")
                        self.guard._paused = True
                    elif action is None and getattr(self.guard, '_paused', False):
                        logger.info("[Reporter] RESUME — governance controls re-activated")
                        self.guard._paused = False
                    return True
                elif resp.status_code == 423 and self._is_pause_gate(resp):
                    # v0.7.2 — honour the dashboard pause-gate. The dashboard
                    # answers 423 Locked with {"status": "paused", ...} when Q
                    # auto-paused this agent (threat-impact scan, v59.5) or an
                    # operator set paused_at. Until this fix the SDK only logged
                    # the 423 and kept calling tools, so the automatic kill
                    # switch never reached the agent. Treat it exactly like the
                    # 200 + {"action": "pause"} path: every governed tool call
                    # raises ACP-150 and should_continue() returns False until
                    # the dashboard unpauses and the next 200 (action=None)
                    # resumes us through the branch above.
                    self._last_heartbeat_at = time.time()
                    if not getattr(self.guard, '_paused', False):
                        reason = self._pause_reason(resp)
                        logger.warning(
                            f"[Reporter] PAUSED by governance dashboard (423 Locked)"
                            f"{': ' + reason if reason else ''} — tool calls blocked until unpause"
                        )
                        self.guard._paused = True
                    return True
                else:
                    logger.warning(f"[Reporter] Heartbeat {resp.status_code}: {resp.text[:100]}")
                    return False

        except ImportError:
            return False
        except Exception as e:
            logger.debug(f"[Reporter] Heartbeat error: {e}")
            return False

    @staticmethod
    def _is_pause_gate(resp: Any) -> bool:
        """True when a 423 is the agent pause-gate (``{"status": "paused"}``).

        The dashboard also answers 423 for the license gate
        (``{"status": "license_gate_blocked"}``); that one keeps its previous
        log-only behaviour so a license problem never silently stops an agent.
        """
        try:
            return (resp.json() or {}).get("status") == "paused"
        except Exception:
            return False

    @staticmethod
    def _pause_reason(resp: Any) -> str:
        try:
            data = resp.json() or {}
        except Exception:
            return ""
        reason = data.get("paused_reason") or data.get("reason") or ""
        by = data.get("paused_by") or ""
        return f"{reason} (by {by})" if reason and by else (reason or by)

    def _handle_stop_command(self, force: bool = False) -> None:
        """Handle stop/kill command from dashboard.

        force=False: Graceful shutdown (SIGTERM) — agent finishes current task then exits
        force=True:  Kill (SIGKILL) — agent terminated immediately (rogue behavior)
        """
        import os
        import signal
        if force:
            logger.warning("[Reporter] FORCE KILL — rogue agent termination")
            self._running = False
            try:
                self._send_heartbeat(status_override="killed")
            except Exception:
                pass
            os.kill(os.getpid(), signal.SIGKILL)
        else:
            logger.warning("[Reporter] Initiating graceful shutdown...")
            self._running = False
            try:
                self._send_heartbeat(status_override="stopped")
            except Exception:
                pass
            try:
                os.kill(os.getpid(), signal.SIGTERM)
            except Exception:
                pass

    def _create_session(self) -> None:
        """Create a session in the dashboard when agent starts."""
        if not self.dashboard_url or not self.agent_id:
            return
        try:
            import httpx
            config = self.guard.config
            with httpx.Client(timeout=5, headers={"X-API-Key": self._api_key}) as client:
                resp = client.post(
                    f"{self.dashboard_url}/api/sessions",
                    json={
                        "agent_id": self.agent_id,
                        "agent_name": config.agent_name,
                        "bu": config.tenant.business_unit,
                    },
                )
                data = resp.json()
                self._session_id = data.get("session_id")
                logger.info(f"[Reporter] Session created: {self._session_id}")
        except Exception as e:
            logger.debug(f"[Reporter] Session create error: {e}")

    def _close_session(self, status: str = "completed") -> None:
        """Close the session with final metrics."""
        if not self.dashboard_url or not self._session_id:
            return
        try:
            import httpx
            metrics = self.guard.get_metrics()
            with httpx.Client(timeout=5, headers={"X-API-Key": self._api_key}) as client:
                client.post(
                    f"{self.dashboard_url}/api/sessions/{self._session_id}/close",
                    json={
                        "status": status,
                        "iterations": metrics.get("iterations", 0),
                        "cost_usd": metrics.get("cost_usd", 0),
                        "tokens_used": metrics.get("tokens_used", 0),
                        "tool_calls": metrics.get("tool_calls", 0),
                        "decisions_count": metrics.get("decisions", 0),
                        "override_rate": metrics.get("override_rate", 0),
                    },
                )
                logger.info(f"[Reporter] Session closed: {self._session_id} ({status})")
        except Exception as e:
            logger.debug(f"[Reporter] Session close error: {e}")

    def _shutdown(self) -> None:
        """atexit handler — send final heartbeat."""
        if self._registered and not self._stop_event.is_set():
            self.stop(status="stopped")

    @property
    def is_connected(self) -> bool:
        """True if registered and heartbeat thread is running."""
        return self._registered and self._thread is not None and self._thread.is_alive()

    def _get_org_fingerprint(self) -> str:
        """Get org fingerprint from license client if available."""
        try:
            lc = getattr(self.guard, "_license_client", None)
            if lc and hasattr(lc, "_org_fingerprint"):
                return lc._org_fingerprint
        except Exception:
            pass
        return ""
