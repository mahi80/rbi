"""mascot_config — refresh active genome's `slm_system_prompt`.

Revision ID: 039
Revises: 038
Create Date: 2026-04-28

The active mascot_config row was seeded by alembic 032 with a stale
SLM persona prompt:
  - identity said "You are AEGIS" (the platform brand) instead of
    "You are Q" (the conversational mascot)
  - control count said "32 controls (Q1-Q35)" — registry has 36 active
    controls (Q1-Q36), so the count was off by 4

The Python-side `mascot_genome.DEFAULT_GENOME` and `ai_monitor` fallback
were corrected in v59.6, but those values only kick in when the DB
row's `slm_system_prompt` key is missing — and the seeded row had it
present-but-stale, so production kept using the old text.

This migration:
  1. Finds the active mascot_config row
  2. Loads its genome_json
  3. If `slm_system_prompt` matches the known-stale 032 seed exactly,
     replaces it with the corrected v59.6 string
  4. Otherwise leaves it alone (operator may have promoted a hand-tuned
     prompt; we don't want to clobber that)

Idempotent: re-running detects the corrected string and is a no-op.
"""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "039"
down_revision: Union[str, None] = "038"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Exact text seeded by alembic 032. Refusing to overwrite anything else
# protects an operator-promoted custom prompt.
_STALE_PROMPT_PREFIX = (
    "You are AEGIS, an autonomous AI governance monitor watching "
    "32 controls (Q1-Q35).\n"
)
_CORRECT_PROMPT_PREFIX = (
    "You are Q, an autonomous AI governance monitor watching "
    "36 active controls (Q1-Q36) on the AEGIS platform.\n"
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "mascot_config" not in inspector.get_table_names():
        return

    rows = bind.execute(sa.text(
        "SELECT id, genome_json FROM mascot_config WHERE is_active = TRUE"
    )).fetchall()

    for row in rows:
        row_id = row[0]
        try:
            genome = json.loads(row[1] or "{}") or {}
        except Exception:
            continue
        prompt = genome.get("slm_system_prompt", "")
        if not isinstance(prompt, str):
            continue
        # Only refresh when the prompt still starts with the stale
        # 032-seed prefix. Operator-tuned prompts (or already-corrected
        # ones) are left as-is.
        if not prompt.startswith(_STALE_PROMPT_PREFIX):
            continue
        genome["slm_system_prompt"] = (
            _CORRECT_PROMPT_PREFIX + prompt[len(_STALE_PROMPT_PREFIX):]
        )
        bind.execute(
            sa.text(
                "UPDATE mascot_config SET genome_json = :g WHERE id = :id"
            ),
            {"g": json.dumps(genome), "id": row_id},
        )


def downgrade() -> None:
    """Reverse the prefix swap. Same idempotency-by-prefix guard so a
    downgrade after an unrelated edit doesn't clobber operator state."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "mascot_config" not in inspector.get_table_names():
        return

    rows = bind.execute(sa.text(
        "SELECT id, genome_json FROM mascot_config WHERE is_active = TRUE"
    )).fetchall()
    for row in rows:
        row_id = row[0]
        try:
            genome = json.loads(row[1] or "{}") or {}
        except Exception:
            continue
        prompt = genome.get("slm_system_prompt", "")
        if not isinstance(prompt, str):
            continue
        if not prompt.startswith(_CORRECT_PROMPT_PREFIX):
            continue
        genome["slm_system_prompt"] = (
            _STALE_PROMPT_PREFIX + prompt[len(_CORRECT_PROMPT_PREFIX):]
        )
        bind.execute(
            sa.text(
                "UPDATE mascot_config SET genome_json = :g WHERE id = :id"
            ),
            {"g": json.dumps(genome), "id": row_id},
        )
