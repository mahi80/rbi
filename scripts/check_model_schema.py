#!/usr/bin/env python3
"""check_model_schema.py — verify SQLAlchemy models match the DB schema after alembic upgrade.

Run AFTER `alembic upgrade head` against a fresh database. Detects model-vs-migration
drift: a column declared on a SQLAlchemy model that no migration adds will fail this
check.

Concrete example: agents.workflow_edges_json was added to AgentModel but no alembic
revision adds it. vm-mirofish prod was hand-patched at some point so it works there,
but fresh DBs hit `column "agents.workflow_edges_json" does not exist` (DR smoke-test
2026-04-27 row 4 documented this exact failure). This check would have caught the
drift before it shipped.

Run locally:
    docker run -d --name acp-test-pg -p 5432:5432 \\
        -e POSTGRES_USER=acp -e POSTGRES_PASSWORD=acp -e POSTGRES_DB=acp \\
        postgres:16-alpine
    cd acp-dashboard
    ACP_DATABASE_URL=postgresql://acp:acp@localhost:5432/acp alembic upgrade head
    cd ..
    ACP_DATABASE_URL=postgresql://acp:acp@localhost:5432/acp \\
        python scripts/check_model_schema.py
    docker rm -f acp-test-pg

CI: see .github/workflows/acp-verifier.yml::alembic-schema.

Reports two classes:
  - FAIL (blocking): model declares a table or column that's missing in the DB
                     post-upgrade — i.e. a migration is missing.
  - WARN (non-blocking): DB has columns the model doesn't reference — likely
                         from un-revoked migrations or dropped fields. Worth
                         eyeballing but not a CI gate.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DASHBOARD = REPO / "acp-dashboard"

# alembic env.py imports `from db import Base` with no relative path; it
# assumes the working dir is acp-dashboard/. Add it to sys.path so this
# script works from anywhere in the repo.
sys.path.insert(0, str(DASHBOARD))

from db import Base  # type: ignore  # noqa: E402

from sqlalchemy import create_engine, inspect  # noqa: E402

# Known model -> migration drift on `main`. Items here are surfaced as
# ACKNOWLEDGED in the check output but don't fail CI. The intent is that
# the check fires on NEW drift, while existing tech debt is visible without
# blocking. Each item should be cleared by writing the missing migration
# and removing the entry from this set.
#
# Format: "<table>" for a missing table, "<table>.<column>" for a column.
KNOWN_DRIFT: set[str] = {
    # Documented in CLAUDE.md DR smoke-test 2026-04-27 row 4 — the
    # canonical workflow_edges_json bug. vm-mirofish PG was hand-patched
    # so prod works; fresh DBs (DR, dev) hit "column does not exist".
    # Tracked as v59.5.5 follow-up.
    "agents.workflow_edges_json",
    "onboarding_requests.workflow_edges_json",
    # Same drift class — model column added without a migration.
    "agents.updated_at",
    "notification_config.updated_at",
    # Whole-table drift — ComplaintModel declared but no migration creates
    # the `complaints` table. Frontend has /api/complaints hooks so this
    # has been hand-patched in prod.
    "complaints",
}


def main() -> int:
    db_url = os.environ.get("ACP_DATABASE_URL")
    if not db_url:
        print("FATAL: ACP_DATABASE_URL not set", file=sys.stderr)
        return 2

    try:
        engine = create_engine(db_url)
        inspector = inspect(engine)
        db_tables = set(inspector.get_table_names())
    except Exception as e:
        print(f"FATAL: could not connect to {db_url!r}: {e}", file=sys.stderr)
        return 2

    model_tables = set(Base.metadata.tables.keys())

    new_drift: list[str] = []
    acknowledged: list[str] = []
    extra_warnings: list[str] = []

    missing_tables = model_tables - db_tables
    for t in sorted(missing_tables):
        msg = f"table '{t}': declared in models but missing in DB after alembic upgrade"
        if t in KNOWN_DRIFT:
            acknowledged.append(msg)
        else:
            new_drift.append(msg)

    for table_name in sorted(model_tables & db_tables):
        table = Base.metadata.tables[table_name]
        try:
            db_cols = {c["name"] for c in inspector.get_columns(table_name)}
        except Exception as e:
            new_drift.append(f"table '{table_name}': could not inspect columns ({e})")
            continue
        model_cols = {c.name for c in table.columns}
        missing = sorted(model_cols - db_cols)
        if missing:
            for col in missing:
                msg = f"table '{table_name}': model column '{col}' missing in DB"
                if f"{table_name}.{col}" in KNOWN_DRIFT:
                    acknowledged.append(msg)
                else:
                    new_drift.append(msg)
        extra = db_cols - model_cols
        if extra:
            extra_warnings.append(
                f"table '{table_name}': DB has columns not declared in model: "
                + ", ".join(sorted(extra))
            )

    print(f"Models declared: {len(model_tables)} tables")
    print(f"DB tables found: {len(db_tables)} (incl. alembic_version)")
    print()

    if extra_warnings:
        print("WARN (non-blocking) — DB columns the model doesn't declare:")
        for w in extra_warnings:
            print(f"  {w}")
        print()

    if acknowledged:
        print(f"ACKNOWLEDGED — {len(acknowledged)} known drift item(s) (KNOWN_DRIFT in this script):")
        for a in acknowledged:
            print(f"  {a}")
        print("  -> Clear by writing the missing migration and removing from KNOWN_DRIFT.")
        print()

    if new_drift:
        print(f"FAIL: {len(new_drift)} NEW model -> DB schema drift item(s):")
        for d in new_drift:
            print(f"  {d}")
        print()
        print("Fix: write the missing alembic migration that adds the column or table.")
        print("This catches the workflow_edges_json class of bug — a model column")
        print("added without a corresponding migration. If this drift is intentional")
        print("for now, add it to KNOWN_DRIFT in this script with a one-line reason.")
        return 1

    print(f"OK: all {len(model_tables)} model tables align with DB schema "
          f"(or are in KNOWN_DRIFT).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
