"""threat_intel_fetched — v58.3 live threat-intel ingestion cache.

Revision ID: 033
Revises: 032
Create Date: 2026-04-26

Backs the v58.3 daily fetcher that supplements the static
``seed/ai_threat_intel.json`` with advisories pulled from public
sources (GitHub Security Advisories API, OWASP feeds). Off by default —
``ACP_THREAT_INTEL_FETCH=1`` opts in. Banking customers concerned about
egress keep the static seed; everyone else gets fresh advisories every
24 h.

Schema:
  * `id`        — natural key from the source (e.g. GHSA-xxxx, OWASP-LLM-XX)
  * `source`    — fetcher that wrote this row (github_advisories, owasp, …)
  * `severity`  — CRITICAL / HIGH / MEDIUM / LOW (filtered at fetch time)
  * `category`  — the seed JSON's category vocabulary so match_agent
                  can filter both seed + fetched uniformly
  * `data_json` — full advisory dict (id, title, summary, url, acp_control,
                  published, framework_hints) — same shape as seed entries
  * `fetched_at`— last time this row was upserted
  * `expires_at`— when this row falls out of the active set (90d default)

Idempotent: rows are upserted by ``id`` so refetching the same advisory
just refreshes ``fetched_at`` + ``data_json``.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "033"
down_revision: Union[str, None] = "032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "threat_intel_fetched",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("source", sa.String(64), nullable=False, index=True),
        sa.Column("severity", sa.String(16), nullable=False, index=True),
        sa.Column("category", sa.String(64), nullable=False, index=True),
        sa.Column("data_json", sa.Text, nullable=False),
        sa.Column("fetched_at", sa.DateTime, nullable=False,
                  server_default=sa.text("CURRENT_TIMESTAMP"), index=True),
        sa.Column("expires_at", sa.DateTime, nullable=True, index=True),
    )


def downgrade() -> None:
    op.drop_table("threat_intel_fetched")
