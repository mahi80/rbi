"""ACP Plugins — Extension system for custom governance controls.

Register custom controls that integrate with ACPGuard:

    from acp.plugins import register_plugin

    def my_custom_check(tool_name, args, context):
        if args.get("dangerous"):
            return {"allowed": False, "reason": "Custom check blocked"}
        return {"allowed": True}

    register_plugin("my_check", my_custom_check)
"""

from typing import Any, Callable

_plugins: dict[str, Callable] = {}


def register_plugin(name: str, check_fn: Callable[..., dict[str, Any]]) -> None:
    """Register a custom governance plugin."""
    _plugins[name] = check_fn


def get_plugin(name: str) -> Callable | None:
    """Get a registered plugin by name."""
    return _plugins.get(name)


def list_plugins() -> list[str]:
    """List all registered plugin names."""
    return list(_plugins.keys())


__all__ = ["register_plugin", "get_plugin", "list_plugins"]
