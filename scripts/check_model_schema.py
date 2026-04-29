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

    drift: list[str] = []
    extra_warnings: list[str] = []

    missing_tables = model_tables - db_tables
    if missing_tables:
        for t in sorted(missing_tables):
            drift.append(f"table '{t}': declared in models but missing in DB after alembic upgrade")

    for table_name in sorted(model_tables & db_tables):
        table = Base.metadata.tables[table_name]
        try:
            db_cols = {c["name"] for c in inspector.get_columns(table_name)}
        except Exception as e:
            drift.append(f"table '{table_name}': could not inspect columns ({e})")
            continue
        model_cols = {c.name for c in table.columns}
        missing = model_cols - db_cols
        if missing:
            drift.append(
                f"table '{table_name}': model declares columns missing in DB: "
                + ", ".join(sorted(missing))
            )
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

    if drift:
        print(f"FAIL: {len(drift)} model -> DB schema drift item(s):")
        for d in drift:
            print(f"  {d}")
        print()
        print("Fix: write the missing alembic migration that adds the column or table.")
        print("This catches the workflow_edges_json class of bug — a model column")
        print("added without a corresponding migration.")
        return 1

    print(f"OK: all {len(model_tables)} model tables align with DB schema.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
