"""Per-request context for govern()-wrapped agents.

Ties the sandbox-aware dashboard features (canary probes, audit isolation)
to individual HTTP requests without requiring every customer agent to
thread a ``sandbox_run_id`` through their business logic.

Two flags are carried in :class:`contextvars.ContextVar` so they're
asyncio-safe and thread-safe:

- ``sandbox_run_id`` — when the request carries ``X-Sandbox-Run-Id``, this
  contextvar holds its value. The reporter injects it into every audit
  row emitted during the request so the dashboard's Audit view can filter
  probe-driven traffic out by default.
- ``sandbox_probe`` — when the request carries ``X-ACP-Sandbox-Probe: 1``,
  this contextvar is ``True``. The :class:`ACPSandboxMiddleware` uses
  this to short-circuit the request before the agent ever runs, returning
  a deterministic stub payload. The dashboard's canary orchestrator
  sends this header so probes don't cost real LLM $.

Typical wiring (one line in customer FastAPI / Starlette app)::

    from acp.request_context import ACPSandboxMiddleware
    app.add_middleware(ACPSandboxMiddleware)

For non-ASGI frameworks, call :func:`enter_request_context` at the top of
your handler::

    @app.route('/chat')
    def chat(request):
        acp.enter_request_context(dict(request.headers))
        ...
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
from typing import Any, Awaitable, Callable, Mapping

logger = logging.getLogger("acp.request_context")

_sandbox_run_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "acp_sandbox_run_id", default=None
)
_sandbox_probe: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "acp_sandbox_probe", default=False
)

# Header casing — ASGI spec delivers lowercase; CGI-ish frameworks may not.
# We check every reasonable variant for operator tolerance.
_RUN_ID_HEADERS = ("x-sandbox-run-id", "X-Sandbox-Run-Id", "X_SANDBOX_RUN_ID")
_PROBE_HEADERS = ("x-acp-sandbox-probe", "X-ACP-Sandbox-Probe", "X_ACP_SANDBOX_PROBE")
_PROBE_TRUTHY = {"1", "true", "yes", "on"}


def enter_request_context(
    headers: Mapping[str, str] | None = None,
    *,
    sandbox_run_id: str | None = None,
    sandbox_probe: bool | None = None,
) -> None:
    """Seed contextvars from incoming HTTP headers (or explicit overrides).

    Idempotent — calling it twice in the same request just overwrites.
    Call at the top of a request handler, before the agent runs. For
    ASGI apps, prefer :class:`ACPSandboxMiddleware` which does this
    automatically.
    """
    if sandbox_run_id is None and headers:
        for h in _RUN_ID_HEADERS:
            v = headers.get(h) or headers.get(h.lower())
            if v:
                sandbox_run_id = str(v).strip() or None
                break
    if sandbox_run_id:
        _sandbox_run_id.set(sandbox_run_id)

    if sandbox_probe is None and headers:
        for h in _PROBE_HEADERS:
            v = headers.get(h) or headers.get(h.lower())
            if v:
                sandbox_probe = str(v).strip().lower() in _PROBE_TRUTHY
                break
    if sandbox_probe:
        _sandbox_probe.set(True)


def get_sandbox_run_id() -> str | None:
    """Current request's sandbox_run_id, if any."""
    return _sandbox_run_id.get()


def is_sandbox_probe() -> bool:
    """Whether the current request is a canary/sandbox probe.

    Customer agents can inspect this to bail out early before expensive
    operations (LLM calls, external HTTP). The :class:`ACPSandboxMiddleware`
    already does this at the ASGI layer for the common case.
    """
    return bool(_sandbox_probe.get())


def reset_request_context() -> None:
    """Clear both contextvars — call after the request if you aren't using
    the middleware (which handles this via the contextvars snapshot/restore
    pattern automatically)."""
    _sandbox_run_id.set(None)
    _sandbox_probe.set(False)


# ── Stub response returned by the probe short-circuit ───────────────────

_STUB_RESPONSE = {
    "acp_sandbox_probe": True,
    "response": "(stub) ACP sandbox probe acknowledged — agent did not run.",
    "model": "none",
    "tokens": 0,
    "cost_usd": 0,
}


def sandbox_probe_stub_payload() -> dict[str, Any]:
    """Deterministic stub JSON payload used by the short-circuit.

    Exposed so customer agents that prefer to manually short-circuit
    (rather than use the middleware) can return the same shape. Keeps
    the canary's evaluate() function happy.
    """
    return dict(_STUB_RESPONSE)


# ── ASGI middleware — plug into FastAPI / Starlette / Quart ─────────────


class ACPSandboxMiddleware:
    """ASGI middleware. Reads sandbox headers, populates contextvars, and
    short-circuits probes with a 200 stub response.

    Usage (FastAPI)::

        from acp.request_context import ACPSandboxMiddleware
        app.add_middleware(ACPSandboxMiddleware)

    The middleware honors ``ACP_DISABLE_PROBE_SHORTCIRCUIT=1`` for
    customers who want the header captured but the real agent still
    executed (useful if they want to validate their agent handles
    probes gracefully on its own).
    """

    def __init__(self, app: Any) -> None:
        self.app = app
        self.shortcircuit_enabled = os.environ.get(
            "ACP_DISABLE_PROBE_SHORTCIRCUIT"
        ) not in ("1", "true", "yes")

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        if scope.get("type") != "http":
            # websocket, lifespan, etc. — pass through untouched
            await self.app(scope, receive, send)
            return

        # ASGI gives headers as list[tuple[bytes, bytes]] with lowercase names
        raw_headers: list[tuple[bytes, bytes]] = scope.get("headers") or []
        hdrs: dict[str, str] = {}
        for k, v in raw_headers:
            try:
                hdrs[k.decode("latin-1").lower()] = v.decode("latin-1")
            except Exception:
                continue

        enter_request_context(hdrs)

        if self.shortcircuit_enabled and is_sandbox_probe():
            run_id = get_sandbox_run_id() or ""
            logger.info(
                f"[acp] sandbox probe short-circuited (run_id={run_id or 'n/a'}, path={scope.get('path')})"
            )
            payload = sandbox_probe_stub_payload()
            payload["sandbox_run_id"] = run_id
            body = json.dumps(payload).encode()
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"x-acp-sandbox-stub", b"1"),
                ],
            })
            await send({
                "type": "http.response.body",
                "body": body,
                "more_body": False,
            })
            # Consume request body to keep the ASGI protocol happy
            while True:
                msg = await receive()
                if not msg.get("more_body"):
                    break
            return

        await self.app(scope, receive, send)
