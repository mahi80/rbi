"""EU AI Act Compliance Pack — Sprint 2 (zip + 12 PDFs).

Public surface:
    generate_pack(agent_id, exported_by) -> tuple[bytes, str, dict]
        Returns (zip_bytes, filename, metadata).

The ``acp-dashboard/eu_ai_act.py`` module is the data layer (article map,
classifier, scorecard). This package is the rendering layer — it consumes
that data + live evidence and produces the actual artifact bundle.
"""
from __future__ import annotations

from .generator import generate_pack

__all__ = ["generate_pack"]
