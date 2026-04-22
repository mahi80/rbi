"""Regenerate docs/controls/matrix-auto.md from acp-sdk CONTROL_REGISTRY.

Run from repo root:

    python scripts/build_control_matrix.py

Or wire into CI so the doc is rebuilt on every merge to main. Never
hand-edit matrix-auto.md — edits will be lost on the next regen.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make the acp-sdk importable regardless of how this script is invoked.
_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT / "acp-sdk"))

from acp.controls import CONTROL_REGISTRY, all_q_numbers  # noqa: E402


OUT = _REPO_ROOT / "docs" / "controls" / "matrix-auto.md"


def _row(meta) -> str:
    def _cell(s: str) -> str:
        return s or "—"
    return (
        f"| **{meta.q_number}** "
        f"| {_cell(meta.short_name)} "
        f"| `{meta.class_name}` "
        f"| {meta.category} "
        f"| {_cell(meta.rbi_recommendation)} "
        f"| {_cell(meta.eu_ai_act_article)} "
        f"| {_cell(meta.owasp_llm)} "
        f"| {_cell(meta.nist_function)} "
        f"| {_cell(meta.uk_principle)} |"
    )


def build_markdown() -> str:
    lines: list[str] = []
    lines.append("# ACP Control Matrix — cross-framework compliance mapping")
    lines.append("")
    lines.append(
        "**Auto-generated from `acp-sdk/acp/controls/_meta.py`. "
        "Do not hand-edit — run `python scripts/build_control_matrix.py` "
        "to regenerate.**"
    )
    lines.append("")
    lines.append(
        "Rows are the 35 ACP controls (Q1-Q35). Columns are the four "
        "compliance frameworks ACP maps into. A dash (—) means the "
        "control has no explicit mapping in that framework — it may "
        "still provide supporting evidence but isn't the primary "
        "attestation source."
    )
    lines.append("")

    # Master cross-framework table
    lines.append(
        "| Q | Control | Class | Category | RBI FREE-AI | EU AI Act | "
        "OWASP LLM | NIST AI RMF | UK AI |"
    )
    lines.append(
        "|---|---|---|---|---|---|---|---|---|"
    )
    for q in all_q_numbers():
        lines.append(_row(CONTROL_REGISTRY[q]))

    # Per-control detail section — each Q gets a subsection with description
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Per-control detail")
    lines.append("")
    for q in all_q_numbers():
        m = CONTROL_REGISTRY[q]
        lines.append(f"### {m.q_number} — {m.short_name} (`{m.class_name}`)")
        lines.append("")
        lines.append(f"**Category**: {m.category}")
        lines.append("")
        lines.append(m.description)
        lines.append("")
        mapping_rows = [
            ("RBI FREE-AI", m.rbi_recommendation),
            ("EU AI Act", m.eu_ai_act_article),
            ("OWASP LLM Top 10", m.owasp_llm),
            ("NIST AI RMF", m.nist_function),
            ("UK AI Framework", m.uk_principle),
        ]
        nonempty = [(k, v) for k, v in mapping_rows if v]
        if nonempty:
            lines.append("| Framework | Mapping |")
            lines.append("|---|---|")
            for k, v in nonempty:
                lines.append(f"| {k} | {v} |")
        else:
            lines.append(
                "*No explicit compliance mapping — typically observability / "
                "reliability / operations controls that support attestation "
                "indirectly.*"
            )
        if m.aliases:
            lines.append("")
            lines.append(
                "**Aliases**: "
                + ", ".join(f"`{a}`" for a in m.aliases)
            )
        lines.append("")

    lines.append("")
    lines.append(
        "_Generated with scripts/build_control_matrix.py from "
        "`acp.controls.CONTROL_REGISTRY` (single source of truth)._"
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    content = build_markdown()
    OUT.write_text(content, encoding="utf-8")
    size = OUT.stat().st_size
    print(f"wrote {OUT} ({size} bytes, {len(CONTROL_REGISTRY)} controls)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
