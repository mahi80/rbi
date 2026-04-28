"""Thread-safe WebSocket event broadcaster — v59.6.

Owns the main-event-loop reference + the WebSocket manager so background
modules (sandbox_runner, scanners, schedulers) can push WS events from
sync contexts WITHOUT importing `app`. Closes the last circular import
in the dashboard's module graph (was: sandbox → app → schedulers →
sandbox).

App.py registers the loop + ws_manager at FastAPI startup via
``set_runtime(loop, ws_manager)``; everything else just calls
``broadcast_event_threadsafe(event_type, data)``.

No-op until ``set_runtime`` is called, so importing this module before
the app boots is safe (e.g. the FastAPI startup decorator runs after
imports complete).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

logger = logging.getLogger("acp.events")

# Set by `app._capture_main_loop` at FastAPI startup. Background-thread
# callers schedule coroutines onto this loop via run_coroutine_threadsafe.
_main_loop: asyncio.AbstractEventLoop | None = None

# Set by app at startup. We keep an opaque reference (it's the
# `ConnectionManager` defined in app.py) and only ever call its
# `.broadcast(payload)` coroutine — no other coupling.
_ws_manager: Any = None


def set_runtime(loop: asyncio.AbstractEventLoop, ws_manager: Any) -> None:
    """Register the running event loop + WebSocket manager.

    Called once from app.py's startup hook. Subsequent calls overwrite,
    which is fine in dev/reload — the live loop wins.
    """
    global _main_loop, _ws_manager
    _main_loop = loop
    _ws_manager = ws_manager


def get_main_loop() -> asyncio.AbstractEventLoop | None:
    return _main_loop


async def _broadcast_event(event_type: str, data: dict) -> None:
    """Async helper — runs ON the main loop. Bridges to ws_manager.broadcast."""
    if _ws_manager is None:
        return
    try:
        await _ws_manager.broadcast({
            "type": event_type, "data": data, "timestamp": time.time(),
        })
    except Exception as e:  # noqa: BLE001
        logger.warning("[ws] broadcast failed: %s", e)


def broadcast_event_threadsafe(event_type: str, data: dict) -> None:
    """Broadcast a WS event from a sync (non-async) context such as a
    background daemon thread. No-op if the loop isn't running yet."""
    loop = _main_loop
    if loop is None or not loop.is_running():
        return
    try:
        asyncio.run_coroutine_threadsafe(
            _broadcast_event(event_type, data), loop,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("[ws] threadsafe broadcast failed: %s", e)


__all__ = [
    "set_runtime",
    "get_main_loop",
    "broadcast_event_threadsafe",
]
