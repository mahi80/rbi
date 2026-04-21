"""Provider-SDK instrumentation patchers.

Each module exposes a single `patch()` function that monkey-patches the
relevant client class so every call to the LLM emits an `llm_call` span
via `acp.observability._emitter.emit_llm_span`.

Patchers are idempotent — calling `patch()` twice is safe. Each patcher
sets a `_acp_patched` attribute on the patched class to detect re-entry.
"""
