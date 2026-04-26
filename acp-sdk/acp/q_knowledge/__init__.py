"""Q's bundled knowledge — ships with the SDK so a client-premises install
already has Q's full operator/CISO knowledge base, even when the dashboard
isn't running.

The canonical file is ``acp/q_knowledge/ai_guide.md`` (47 KB as of v0.4.0).
It contains: the 33 Q-control catalogue, the 11 detector classes, the
Q-control × compliance-framework matrix, the RBI FREE-AI 26-recommendation
deep-dive, the MITRE ATLAS attack-technique catalogue, the AEGIS-additive
stack diagram, the operator FAQ, and the CISO objection-handling Q&A.

Two ways to consume it:

    >>> from acp.q_knowledge import get_guide
    >>> text = get_guide()       # full text, ~47 KB
    >>> len(text)
    46994

    >>> from acp.q_knowledge import GUIDE_PATH
    >>> GUIDE_PATH               # absolute Path to the .md
    PosixPath('/.../site-packages/acp/q_knowledge/ai_guide.md')

The dashboard's ``ai_assistant.py`` prefers this SDK-bundled copy when
present (so a single SDK upgrade refreshes Q's knowledge across every
client install) and falls back to the dashboard's local copy
otherwise.
"""
from __future__ import annotations

from pathlib import Path

GUIDE_PATH: Path = Path(__file__).parent / "ai_guide.md"


def get_guide() -> str:
    """Return the bundled Q guide text. Empty string if missing
    (defensive — never raises so importers don't crash on unexpected
    install layouts)."""
    try:
        return GUIDE_PATH.read_text(encoding="utf-8")
    except Exception:
        return ""


__all__ = ["GUIDE_PATH", "get_guide"]
