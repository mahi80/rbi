"""Human-in-the-Loop pause detection — cross-framework.

Re-exports the detector from `pause_signals` so callers can simply:

    from acp.hitl import is_hitl_pause
"""
from acp.hitl.pause_signals import is_hitl_pause, PauseKind

__all__ = ["is_hitl_pause", "PauseKind"]
