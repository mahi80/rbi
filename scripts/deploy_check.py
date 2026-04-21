"""Pre-flight deploy check for the ACP dashboard.

Runs a battery of readiness checks before you bring a dashboard container up
in a new environment. Catches the classes of bugs this project has actually
hit in production deploys:

  - Duplicate Alembic revision IDs (two files claiming the same revision)
  - Live DB without an alembic_version row (happens when earlier deploys let
    SQLAlchemy create_all seed the schema but never alembic-stamped it)
  - docker.sock not mounted / Docker SDK missing (blocks Docker-in-Docker
    probe mode)
  - Terraform CLI missing (blocks the IaC scanner)
  - PostgreSQL / Redis unreachable (misconfigured DATABASE_URL / REDIS_URL)

Usage
    python scripts/deploy_check.py
    python scripts/deploy_check.py --strict            # WARN also fails exit
    python scripts/deploy_check.py --json              # machine-readable

Exit code: 0 if all checks OK (or only WARN, unless --strict). 1 otherwise.

The script reads config from the same env vars the dashboard container does,
so running it locally against a staging DB needs the same ACP_DATABASE_URL
/ ACP_REDIS_URL exports in your shell.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# ─── terminal colouring (disabled when not a TTY) ──────────────────────────

_TTY = sys.stdout.isatty()
RED = "\033[31m" if _TTY else ""
GRN = "\033[32m" if _TTY else ""
YEL = "\033[33m" if _TTY else ""
DIM = "\033[2m" if _TTY else ""
RST = "\033[0m" if _TTY else ""

OK_MARK = "\u2713"
WARN_MARK = "!"
FAIL_MARK = "\u2717"


@dataclass
class CheckResult:
    name: str
    status: str  # "ok" | "warn" | "fail"
    detail: str = ""
    hint: str = ""


@dataclass
class Report:
    results: list[CheckResult] = field(default_factory=list)

    def add(self, name: str, status: str, detail: str = "", hint: str = "") -> None:
        self.results.append(CheckResult(name, status, detail, hint))

    def worst(self) -> str:
        priority = {"fail": 2, "warn": 1, "ok": 0}
        return max((r.status for r in self.results), key=lambda s: priority.get(s, 0), default="ok")

    def print_human(self) -> None:
        counts = {"ok": 0, "warn": 0, "fail": 0}
        for r in self.results:
            counts[r.status] = counts.get(r.status, 0) + 1
            if r.status == "ok":
                print(f"  {GRN}{OK_MARK}{RST} {r.name}{(': ' + DIM + r.detail + RST) if r.detail else ''}")
            elif r.status == "warn":
                print(f"  {YEL}{WARN_MARK}{RST} {r.name}{(': ' + DIM + r.detail + RST) if r.detail else ''}")
                if r.hint:
                    print(f"      {DIM}\u2192 {r.hint}{RST}")
            else:
                print(f"  {RED}{FAIL_MARK}{RST} {r.name}{(': ' + DIM + r.detail + RST) if r.detail else ''}")
                if r.hint:
                    print(f"      {DIM}\u2192 {r.hint}{RST}")
        print()
        if counts["fail"]:
            print(f"{RED}FAIL{RST} \u2014 {counts['fail']} check(s) failed, {counts['warn']} warning(s)")
        elif counts["warn"]:
            print(f"{YEL}WARN{RST} \u2014 {counts['warn']} warning(s), 0 failures")
        else:
            print(f"{GRN}OK{RST} \u2014 {len(self.results)} check(s) passed")

    def print_json(self) -> None:
        print(json.dumps({
            "worst": self.worst(),
            "results": [r.__dict__ for r in self.results],
        }, indent=2))


# ─── individual checks ─────────────────────────────────────────────────────

def check_python_version(rep: Report) -> None:
    ver = sys.version_info
    detail = f"{ver.major}.{ver.minor}.{ver.micro}"
    if ver >= (3, 12):
        rep.add("python version \u2265 3.12", "ok", detail)
    elif ver >= (3, 10):
        rep.add(
            "python version \u2265 3.12", "warn",
            detail + " (container image uses 3.12)",
            hint="Install Python 3.12+ on the host or rely on the container.",
        )
    else:
        rep.add(
            "python version \u2265 3.12", "fail",
            detail,
            hint="Upgrade to Python 3.12+ before running this script on the host.",
        )


def check_required_packages(rep: Report) -> None:
    # Name -> import-as module. Only deps that the dashboard needs at runtime.
    pkgs = {
        "fastapi": "fastapi",
        "sqlalchemy": "sqlalchemy",
        "alembic": "alembic",
        "psycopg2": "psycopg2",
        "redis": "redis",
        "docker": "docker",   # for Docker-in-Docker probe mode
    }
    missing: list[str] = []
    for label, mod in pkgs.items():
        try:
            __import__(mod)
        except ImportError:
            missing.append(label)
    if not missing:
        rep.add("required python packages", "ok", ", ".join(pkgs))
    else:
        rep.add(
            "required python packages", "fail",
            f"missing: {', '.join(missing)}",
            hint="pip install -r acp-dashboard/requirements.txt",
        )


def _find_versions_dir(repo_root: Path) -> Path | None:
    """Locate alembic/versions/ whether the script is being run from the
    repo root, inside the dashboard container (WORKDIR=/app), or from
    acp-dashboard itself."""
    candidates = [
        repo_root / "acp-dashboard" / "alembic" / "versions",
        repo_root / "alembic" / "versions",
        Path("/app/acp-dashboard/alembic/versions"),
        Path("/app/alembic/versions"),
        Path.cwd() / "acp-dashboard" / "alembic" / "versions",
        Path.cwd() / "alembic" / "versions",
    ]
    for p in candidates:
        if p.is_dir():
            return p
    return None


def check_alembic_chain(rep: Report, repo_root: Path) -> None:
    """Scan alembic/versions/ for duplicate revision IDs and missing links.
    This catches the 'Multiple head revisions' error *before* container startup."""
    versions_dir = _find_versions_dir(repo_root)
    if versions_dir is None:
        rep.add(
            "alembic versions directory", "fail",
            "not found on any expected path",
            hint="Run from the project root, inside the dashboard container, or from acp-dashboard/.",
        )
        return

    rev_re = re.compile(r"^revision\s*(?:[:=]?\s*str\s*)?[:=]\s*['\"]([^'\"]+)['\"]", re.M)
    down_re = re.compile(r"^down_revision\s*(?:[^=]*?)=\s*['\"]?([^'\"\s]+)['\"]?", re.M)

    by_rev: dict[str, list[str]] = {}
    edges: dict[str, str | None] = {}
    for f in sorted(versions_dir.glob("*.py")):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        m_rev = rev_re.search(text)
        if not m_rev:
            continue
        rev = m_rev.group(1)
        by_rev.setdefault(rev, []).append(f.name)
        m_down = down_re.search(text)
        down = m_down.group(1) if m_down else None
        if down in {"None", "none", ""}:
            down = None
        edges[rev] = down

    dupes = {r: fs for r, fs in by_rev.items() if len(fs) > 1}
    if dupes:
        human = "; ".join(f"{r}: {', '.join(fs)}" for r, fs in dupes.items())
        rep.add(
            "alembic revision IDs unique", "fail",
            human,
            hint="Delete or renumber the duplicate so `alembic upgrade head` resolves a single head.",
        )
        return

    # Check that every down_revision points at an existing revision.
    orphans = [(r, d) for r, d in edges.items() if d and d not in edges]
    if orphans:
        human = "; ".join(f"{r} \u2192 {d}" for r, d in orphans)
        rep.add(
            "alembic chain intact", "fail",
            f"dangling down_revision: {human}",
            hint="Add the missing parent migration or correct the down_revision.",
        )
        return

    # Multiple heads (same down_revision)
    child_count: dict[str | None, int] = {}
    for d in edges.values():
        child_count[d] = child_count.get(d, 0) + 1
    branches = [d for d, n in child_count.items() if d is not None and n > 1]
    if branches:
        rep.add(
            "alembic single chain", "warn",
            f"branch(es) detected at {', '.join(branches)}",
            hint="Merge the branches with `alembic merge` or prune redundant revisions.",
        )
        return

    heads = [r for r in edges if not any(edges[x] == r for x in edges)]
    rep.add(
        "alembic revision chain",
        "ok",
        f"{len(by_rev)} revisions, head={heads[0] if len(heads) == 1 else heads}",
    )


def check_postgres(rep: Report) -> None:
    url = os.getenv("ACP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        rep.add(
            "PostgreSQL reachable", "warn",
            "ACP_DATABASE_URL unset",
            hint="Export ACP_DATABASE_URL=postgresql://user:pass@host:5432/db before running.",
        )
        return
    try:
        from sqlalchemy import create_engine, text
    except ImportError:
        rep.add("PostgreSQL reachable", "fail", "sqlalchemy not installed")
        return
    try:
        eng = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        safe_url = re.sub(r"://([^:]+):[^@]+@", r"://\1:***@", url)
        rep.add("PostgreSQL reachable", "ok", safe_url)
    except Exception as e:
        rep.add(
            "PostgreSQL reachable", "fail",
            str(e)[:140],
            hint="Verify ACP_DATABASE_URL, network, pg_hba.conf, and that the DB is up.",
        )


def check_alembic_stamped(rep: Report) -> None:
    """Catches the 'create_all seeded schema but alembic_version empty' case
    that crash-looped the container in this session's v9 first-boot."""
    url = os.getenv("ACP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        rep.add("alembic_version populated", "warn", "skipped (no DB URL)")
        return
    try:
        from sqlalchemy import create_engine, text
        eng = create_engine(url, connect_args={"connect_timeout": 5})
        with eng.connect() as conn:
            tables = conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public'"
            )).scalars().all()
            if "alembic_version" not in tables:
                if "agents" in tables:
                    rep.add(
                        "alembic_version populated", "fail",
                        "agents table exists but alembic_version does not",
                        hint="Run: docker exec <container> sh -c 'alembic stamp <latest_rev> && alembic upgrade head'",
                    )
                else:
                    rep.add(
                        "alembic_version populated", "warn",
                        "fresh DB (no public tables yet)",
                        hint="First container start will run `alembic upgrade head` automatically.",
                    )
                return
            row = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
            if row and row[0]:
                rep.add("alembic_version populated", "ok", f"at revision {row[0]}")
            else:
                rep.add(
                    "alembic_version populated", "fail",
                    "alembic_version table exists but is empty",
                    hint="Stamp it: alembic stamp <the_revision_matching_your_schema>",
                )
    except Exception as e:
        rep.add("alembic_version populated", "warn", f"query failed: {str(e)[:100]}")


def check_redis(rep: Report) -> None:
    url = os.getenv("ACP_REDIS_URL") or os.getenv("REDIS_URL")
    if not url:
        rep.add(
            "Redis reachable", "warn",
            "ACP_REDIS_URL unset",
            hint="Redis is optional but enables heartbeat buffering. Set ACP_REDIS_URL if desired.",
        )
        return
    try:
        import redis
    except ImportError:
        rep.add("Redis reachable", "fail", "redis package not installed")
        return
    try:
        client = redis.Redis.from_url(url, socket_connect_timeout=5)
        pong = client.ping()
        if pong:
            safe_url = re.sub(r"://([^:]+):[^@]+@", r"://\1:***@", url)
            rep.add("Redis reachable", "ok", safe_url)
        else:
            rep.add("Redis reachable", "fail", "ping returned falsy")
    except Exception as e:
        rep.add("Redis reachable", "fail", str(e)[:140])


def check_docker(rep: Report) -> None:
    """Only relevant if SANDBOX_MODE=docker is intended. Otherwise a WARN."""
    want_dind = os.getenv("SANDBOX_MODE", "audit_log").lower() == "docker"
    try:
        import docker as docker_sdk
    except ImportError:
        rep.add(
            "Docker SDK present", "warn",
            "pip docker not installed",
            hint="pip install docker  # needed only if SANDBOX_MODE=docker",
        )
        return
    try:
        client = docker_sdk.from_env()
        alive = client.ping()
    except Exception as e:
        status = "fail" if want_dind else "warn"
        rep.add(
            "Docker daemon reachable", status,
            str(e)[:140],
            hint="Mount /var/run/docker.sock into the dashboard container. Only required for SANDBOX_MODE=docker.",
        )
        return
    if alive:
        rep.add(
            "Docker daemon reachable", "ok",
            "via /var/run/docker.sock" + ("" if want_dind else " (DinD not enabled)"),
        )
    else:
        rep.add("Docker daemon reachable", "fail", "ping returned falsy")


def check_terraform(rep: Report) -> None:
    """Used by the IaC scanner module. WARN if missing — scanner just
    gracefully returns no findings."""
    tf_bin = shutil.which("terraform")
    if not tf_bin:
        rep.add(
            "terraform CLI", "warn",
            "not on PATH",
            hint="Install Terraform \u2265 1.5 if you want the Terraform IaC scanner to run.",
        )
        return
    try:
        result = subprocess.run(
            [tf_bin, "version", "-json"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            try:
                v = json.loads(result.stdout).get("terraform_version", "?")
            except Exception:
                v = "?"
            rep.add("terraform CLI", "ok", f"{tf_bin} \u2192 {v}")
        else:
            rep.add("terraform CLI", "warn", f"{tf_bin} exit={result.returncode}")
    except subprocess.TimeoutExpired:
        rep.add("terraform CLI", "warn", "`terraform version` timed out")
    except Exception as e:
        rep.add("terraform CLI", "warn", str(e)[:120])


# ─── main ──────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--strict", action="store_true", help="WARN-level results also fail the exit code")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--no-db", action="store_true", help="skip Postgres + Redis checks")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    rep = Report()

    if not args.json:
        print(f"{DIM}Running pre-flight deploy checks from {repo_root}{RST}\n")

    checks: list[tuple[str, Callable[..., None]]] = [
        ("python_version", lambda: check_python_version(rep)),
        ("required_packages", lambda: check_required_packages(rep)),
        ("alembic_chain", lambda: check_alembic_chain(rep, repo_root)),
    ]
    if not args.no_db:
        checks.append(("postgres", lambda: check_postgres(rep)))
        checks.append(("alembic_stamped", lambda: check_alembic_stamped(rep)))
        checks.append(("redis", lambda: check_redis(rep)))
    checks.append(("docker", lambda: check_docker(rep)))
    checks.append(("terraform", lambda: check_terraform(rep)))

    for _, fn in checks:
        try:
            fn()
        except Exception as e:
            rep.add(fn.__name__ if hasattr(fn, "__name__") else "unknown", "fail", f"unhandled: {e}")

    if args.json:
        rep.print_json()
    else:
        rep.print_human()

    worst = rep.worst()
    if worst == "fail":
        return 1
    if worst == "warn" and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
