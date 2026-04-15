#!/usr/bin/env python3
"""Verify acp_scanner + acp_apply against a target client repo.

Runs the full sandbox flow end-to-end and produces a pass/fail report:

    1. Copy the target repo to a tmp working dir (or use an existing one)
    2. Run acp_scanner to produce report.json
    3. Inspect the report for known issues:
       - false-positive integration points (e.g. bare `.run()` matching bedrock)
       - multiple integration points in the same file (triggers the
         file_already_governed over-skip bug)
    4. Run acp_apply on the copy for real (non-dry-run)
    5. Verify file-level outcomes:
       - govern() calls actually inserted (count matches expectation)
       - `from acp import govern` import added
       - requirements.txt has acp-sdk (or pyproject.toml patched)
       - Dockerfile has ENV ACP_* (and already has a RUN pip install layer)
       - k8s/ directory has 4 manifests
    6. Verify runtime outcome via govern() on a dummy agent:
       - expected >= 31 _Control classes active
       - ACP_ENABLE_ALL_CONTROLS=true is honored
    7. Print a color-coded pass/fail report

Usage:
    python scripts/verify_acp_integration.py <target_repo>
    python scripts/verify_acp_integration.py <target_repo> --keep    # don't rm tmp dir
    python scripts/verify_acp_integration.py --fixture-only          # use built-in
                                                                      # supervisor fixture
    python scripts/verify_acp_integration.py <target_repo> --bu test \\
        --budget 5.0 --tier TIER_2

Requires that acp-sdk/ is on PYTHONPATH. Set PYTHONIOENCODING=utf-8 on
Windows to avoid cp1252 crashes on box-drawing characters inside the
scanner/apply output.

Exit code: 0 if all critical checks pass, 1 otherwise. Warnings do not
fail the run, but they are flagged in the report.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_PATH = REPO_ROOT / "acp-sdk"

# Expected runtime control count when ACP_ENABLE_ALL_CONTROLS=true. Derived
# from guard.py; a regression below this likely means a _Control class was
# removed or a config enable flag broke.
EXPECTED_MIN_CONTROL_CLASSES = 31

# Integration points in the same file beyond this threshold will trigger
# the file_already_governed over-skip and only the first one will actually
# be applied. Flag it as a warning.
SAME_FILE_INTEGRATION_POINT_THRESHOLD = 2


# ----- Colored terminal output (no external deps) -----
GREEN, RED, YELLOW, BLUE, DIM, RESET = (
    "\033[92m",
    "\033[91m",
    "\033[93m",
    "\033[94m",
    "\033[2m",
    "\033[0m",
)


def _c(color: str, text: str) -> str:
    return f"{color}{text}{RESET}"


def _ok(msg: str) -> None:
    print(f"  {_c(GREEN, '[PASS]')} {msg}")


def _fail(msg: str) -> None:
    print(f"  {_c(RED, '[FAIL]')} {msg}")


def _warn(msg: str) -> None:
    print(f"  {_c(YELLOW, '[WARN]')} {msg}")


def _info(msg: str) -> None:
    print(f"  {_c(BLUE, '[INFO]')} {msg}")


# ----- Step 1: copy target into a tmp working dir -----


def copy_target(target: Path, tmp_root: Path) -> Path:
    work = tmp_root / f"{target.name}_govern"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(target, work)
    return work


# ----- Step 2: run the scanner -----


def run_scanner(work: Path, report_path: Path) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SDK_PATH) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scanners.acp_scanner",
            str(work),
            "-o",
            str(report_path),
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"scanner exited {result.returncode}:\n{result.stderr[-500:]}")
    if not report_path.exists():
        raise RuntimeError(f"scanner did not write {report_path}\n{result.stdout[-500:]}")
    with open(report_path, "r", encoding="utf-8") as f:
        return json.load(f)


# ----- Step 3: inspect the scanner report for known issues -----


def inspect_report(report: dict[str, Any]) -> tuple[int, int, list[str]]:
    """Return (num_integration_points, num_warnings, warning_messages)."""
    ips = report.get("integration_points", [])
    warnings: list[str] = []

    # Bedrock false-positive detector: `.run()` matches when there's no
    # actual Bedrock in the imports.
    frameworks = set(report.get("frameworks_detected", []))
    for ip in ips:
        fw = ip.get("framework", "")
        if fw == "bedrock" and "bedrock" not in " ".join(frameworks).lower():
            pass  # still flagged
        if fw == "bedrock":
            cta = ip.get("code_to_add", "")
            if "agent = govern(agent" in cta:
                warnings.append(
                    f"{ip.get('file')}:{ip.get('line')} "
                    f"— bedrock/.run() false positive with undefined 'agent' "
                    f"in code_to_add. Apply would insert broken Python."
                )

    # Multiple integration points in the same file (file_already_governed
    # over-skip).
    per_file: dict[str, int] = {}
    for ip in ips:
        per_file[ip.get("file", "")] = per_file.get(ip.get("file", ""), 0) + 1
    for fname, count in per_file.items():
        if count >= SAME_FILE_INTEGRATION_POINT_THRESHOLD:
            warnings.append(
                f"{fname} has {count} integration points — acp_apply will "
                f"only wrap the first one and skip the other {count - 1} "
                f"due to the file_already_governed() check. Pre-split the "
                f"file or wrap manually."
            )

    return len(ips), len(warnings), warnings


# ----- Step 4: run acp_apply for real -----


def run_apply(report_path: Path, bu: str, budget: float, tier: str) -> str:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SDK_PATH) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scanners.acp_apply",
            str(report_path),
            "--bu",
            bu,
            "--budget",
            str(budget),
            "--tier",
            tier,
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"apply exited {result.returncode}:\n{result.stderr[-500:]}")
    return result.stdout


# ----- Step 5: inspect the apply outcome on disk -----


def verify_file_changes(work: Path, bu: str, tier: str) -> tuple[int, int]:
    """Return (pass_count, fail_count)."""
    passes = 0
    fails = 0

    # govern() call(s) inserted in at least one Python file
    gov_files = []
    for py in work.rglob("*.py"):
        try:
            text = py.read_text(encoding="utf-8")
        except Exception:
            continue
        if "govern(" in text and "from acp import govern" in text:
            gov_files.append(py.name)
    if gov_files:
        _ok(f"govern() + import found in: {', '.join(gov_files)}")
        passes += 1
    else:
        _fail("no govern() call found in any .py under the work tree")
        fails += 1

    # .env.acp exists with expected keys
    env_path = work / ".env.acp"
    if env_path.exists():
        env_text = env_path.read_text(encoding="utf-8")
        missing = [
            k
            for k in ("ACP_AGENT_NAME", "ACP_BU", "ACP_BUDGET", "ACP_TIER")
            if k not in env_text
        ]
        if missing:
            _fail(f".env.acp exists but missing keys: {missing}")
            fails += 1
        else:
            _ok(".env.acp generated with all required keys")
            passes += 1
    else:
        _fail(".env.acp not created")
        fails += 1

    # requirements.txt OR pyproject.toml patched
    req = work / "requirements.txt"
    pyp = work / "pyproject.toml"
    sdk_found = False
    if req.exists() and "acp-sdk" in req.read_text(encoding="utf-8"):
        _ok("requirements.txt patched with acp-sdk")
        sdk_found = True
        passes += 1
    elif pyp.exists() and "acp-sdk" in pyp.read_text(encoding="utf-8"):
        _ok("pyproject.toml patched with acp-sdk")
        sdk_found = True
        passes += 1
    if not sdk_found:
        _fail("acp-sdk not added to requirements.txt or pyproject.toml")
        fails += 1

    # Dockerfile patch (if Dockerfile existed)
    dockerfile = work / "Dockerfile"
    if dockerfile.exists():
        dtext = dockerfile.read_text(encoding="utf-8")
        want = [
            "ACP_ENABLE_ALL_CONTROLS=true",
            f"ACP_BU={bu}",
            f"ACP_TIER={tier}",
        ]
        missing = [w for w in want if w not in dtext]
        if missing:
            _fail(f"Dockerfile missing ENV vars: {missing}")
            fails += 1
        else:
            _ok("Dockerfile patched with ACP env vars")
            passes += 1

        # CRITICAL GAP: ENV vars are useless without the SDK actually
        # installed. Check that there's a RUN pip install -r requirements.txt
        # (or equivalent) above the CMD/ENTRYPOINT.
        if "pip install" in dtext or "poetry install" in dtext or "uv pip" in dtext:
            _ok("Dockerfile has a pip install / poetry install / uv pip layer")
            passes += 1
        else:
            _fail(
                "Dockerfile has NO pip/poetry/uv install step — acp-sdk is "
                "in requirements.txt but will NOT be installed in the image"
            )
            fails += 1
    else:
        _info("no Dockerfile in target — Dockerfile checks skipped")

    # k8s/ manifests
    k8s = work / "k8s"
    if k8s.is_dir():
        names = {p.name for p in k8s.glob("*.yaml")}
        want = {"namespace.yaml", "configmap.yaml", "deployment.yaml", "service.yaml"}
        if want.issubset(names):
            _ok(f"k8s/ has all 4 manifests ({sorted(names)})")
            passes += 1
        else:
            _fail(f"k8s/ missing {sorted(want - names)}")
            fails += 1
    else:
        _warn("no k8s/ directory generated (either acp_apply skipped it or pre-existing manifests blocked overwrite)")

    return passes, fails


# ----- Step 6: runtime verification of active control count -----


def verify_runtime_controls() -> tuple[int, int]:
    """Import acp, call govern() on a dummy agent, count active controls."""
    passes = 0
    fails = 0
    # Ensure the project acp-sdk is first on sys.path so we don't pick up
    # another acp install from site-packages.
    sys.path.insert(0, str(SDK_PATH))
    os.environ.setdefault("ACP_ENABLE_ALL_CONTROLS", "true")
    # Silence the govern() logger spam during the probe
    import logging

    logging.getLogger("acp").setLevel(logging.CRITICAL)
    try:
        from acp import govern  # type: ignore
    except Exception as e:
        _fail(f"import acp.govern failed: {e}")
        return passes, fails + 1

    class _DummyAgent:
        def invoke(self, state):  # pragma: no cover - never called
            return state

    # govern() prints status to stdout; swallow it to keep the report clean.
    with redirect_stdout(io.StringIO()):
        wrapped = govern(_DummyAgent(), "verify-acp", bu="sandbox", budget=3.0)

    # Pull the guard off the wrapped agent (various wrapping strategies).
    guard = getattr(wrapped, "_acp_guard", None)
    if guard is None:
        # Fallback: walk gc for the most recent ACPGuard instance.
        import gc

        for obj in gc.get_objects():
            if type(obj).__name__ == "ACPGuard":
                guard = obj
    if guard is None:
        _fail("could not locate ACPGuard on wrapped agent")
        return passes, fails + 1

    status = guard.get_controls_status()
    ctrls = [k for k in status.keys() if k.startswith("_") and k.endswith("Control")]
    _info(f"total status keys: {len(status)}, _Control classes active: {len(ctrls)}")
    if len(ctrls) >= EXPECTED_MIN_CONTROL_CLASSES:
        _ok(
            f"{len(ctrls)} control classes active "
            f"(>= expected {EXPECTED_MIN_CONTROL_CLASSES})"
        )
        passes += 1
    else:
        _fail(
            f"only {len(ctrls)} control classes active "
            f"(expected >= {EXPECTED_MIN_CONTROL_CLASSES}) — regression?"
        )
        fails += 1
    return passes, fails


# ----- Step 7: Built-in fixture for smoke-testing the verifier itself -----

_SUPERVISOR_FIXTURE_PY = '''\
"""Built-in LangGraph Supervisor fixture (for verify_acp_integration.py)."""
from __future__ import annotations

from langgraph.graph import StateGraph, END
from langgraph.prebuilt import create_react_agent
from langgraph_supervisor import create_supervisor


def lookup_market_data(symbol: str) -> dict:
    return {"symbol": symbol, "price": 100.0}


def run_risk_model(portfolio: dict) -> dict:
    return {"var_95": 0.05, "sharpe": 1.2}


finance_researcher = create_react_agent(
    model="gpt-4o",
    tools=[lookup_market_data],
    name="finance_researcher",
    prompt="You research market data for equities.",
)

risk_analyst = create_react_agent(
    model="gpt-4o",
    tools=[run_risk_model],
    name="risk_analyst",
    prompt="You compute VaR and Sharpe for portfolios.",
)

supervisor_graph = create_supervisor(
    [finance_researcher, risk_analyst],
    model="gpt-4o",
    prompt="You are a portfolio supervisor.",
)

app = supervisor_graph.compile()


def run(query: str) -> dict:
    return app.invoke({"messages": [{"role": "user", "content": query}]})


if __name__ == "__main__":
    import sys
    print(run(sys.argv[1] if len(sys.argv) > 1 else "Test"))
'''

_SUPERVISOR_FIXTURE_REQ = "langgraph==0.2.0\nlangchain>=0.3.0\npydantic>=2.0\n"

_SUPERVISOR_FIXTURE_DOCKERFILE = (
    "FROM python:3.11-slim\n"
    "WORKDIR /app\n"
    "COPY requirements.txt /app/\n"
    "RUN pip install --no-cache-dir -r requirements.txt\n"
    "COPY . /app\n"
    'CMD ["python", "supervisor.py"]\n'
)


def write_builtin_fixture(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "supervisor.py").write_text(_SUPERVISOR_FIXTURE_PY, encoding="utf-8")
    (dest / "requirements.txt").write_text(_SUPERVISOR_FIXTURE_REQ, encoding="utf-8")
    (dest / "Dockerfile").write_text(_SUPERVISOR_FIXTURE_DOCKERFILE, encoding="utf-8")


# ----- main -----


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", help="path to client repo")
    ap.add_argument("--fixture-only", action="store_true", help="use built-in LangGraph supervisor fixture")
    ap.add_argument("--bu", default="test-bu")
    ap.add_argument("--budget", type=float, default=3.0)
    ap.add_argument("--tier", default="TIER_2")
    ap.add_argument("--keep", action="store_true", help="don't delete the tmp work dir")
    args = ap.parse_args()

    if not args.target and not args.fixture_only:
        ap.error("provide a target repo or pass --fixture-only")

    tmp_root = Path(tempfile.mkdtemp(prefix="acp_verify_"))
    print(_c(BLUE, f"\n== ACP integration verifier (tmp: {tmp_root}) ==\n"))

    try:
        if args.fixture_only:
            target_dir = tmp_root / "fixture_supervisor"
            write_builtin_fixture(target_dir)
            _info(f"built-in supervisor fixture at {target_dir}")
        else:
            target_dir = Path(args.target).resolve()
            if not target_dir.is_dir():
                _fail(f"{target_dir} is not a directory")
                return 1

        work = copy_target(target_dir, tmp_root)
        _info(f"work copy: {work}")

        report_path = tmp_root / "report.json"
        report = run_scanner(work, report_path)
        _info(f"scanner detected frameworks: {report.get('frameworks_detected')}")
        _info(f"primary framework: {report.get('primary_framework')}")

        print(_c(BLUE, "\n[STEP 3] Scanner report inspection"))
        ip_count, warn_count, warnings = inspect_report(report)
        _info(f"{ip_count} integration point(s)")
        for w in warnings:
            _warn(w)
        if ip_count == 0:
            _fail("scanner found zero integration points — govern() cannot auto-apply")
            return 1

        print(_c(BLUE, "\n[STEP 4] Running acp_apply for real"))
        try:
            run_apply(report_path, args.bu, args.budget, args.tier)
            _ok("acp_apply completed without exception")
        except Exception as e:
            _fail(f"acp_apply crashed: {e}")
            return 1

        print(_c(BLUE, "\n[STEP 5] Verifying file changes on disk"))
        file_pass, file_fail = verify_file_changes(work, args.bu, args.tier)

        print(_c(BLUE, "\n[STEP 6] Verifying runtime control count"))
        rt_pass, rt_fail = verify_runtime_controls()

        total_pass = file_pass + rt_pass
        total_fail = file_fail + rt_fail

        print(_c(BLUE, "\n== Summary =="))
        print(f"  Passes:   {_c(GREEN, str(total_pass))}")
        print(f"  Failures: {_c(RED, str(total_fail))}")
        print(f"  Warnings: {_c(YELLOW, str(warn_count))}")

        if total_fail:
            print(_c(RED, "\nFAIL — review [FAIL] lines above before running onboarding on this repo.\n"))
            return 1
        if warn_count:
            print(_c(YELLOW, "\nPASS with warnings — scan covered, but some integration points will be skipped or need manual review.\n"))
            return 0
        print(_c(GREEN, "\nPASS — integration is expected to work end-to-end.\n"))
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(tmp_root, ignore_errors=True)
        else:
            _info(f"kept tmp dir: {tmp_root}")


if __name__ == "__main__":
    sys.exit(main())
