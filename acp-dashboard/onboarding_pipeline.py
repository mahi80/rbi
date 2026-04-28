"""Sandbox-verify-then-PR pipeline orchestrator (v60).

The order matters. Today's `cio_approve_onboarding()` ran the steps in the
wrong sequence — it applied govern() and pushed the branch *first*, then
verified in the sandbox after. If apply broke the customer's runtime,
the broken diff was already on their GitHub by the time we noticed.

This module flips the order:

    CIO approves
        → status SANDBOX_VERIFYING (return immediately, async)
        → clone customer repo to a tempdir we own
        → apply_report() against the clone
        → run_sandbox(local_repo_path=...) — 30 ACP probes + customer pytest
        → wait for the run to finish
        → if green AND push_on_green:
              git push acp/govern-{code} + open PR
              status PR_OPEN  (terminal for v1; agent flips to ACTIVE)
        → if red:
              status SANDBOX_FAILED, last_error populated
              NO push, NO PR — temp dir kept for 24h debug retention
        → if push/PR fails on green sandbox:
              status PR_CREATE_FAILED, branch pushed but no PR yet
              POST /api/onboarding/{req_id}/retry-pr to retry just the PR step

Reused for the 6h loan-agent canary reverification by passing
``mode="reverify", push_on_green=False`` — same sandbox stack runs against
a fresh clone of the agent's current main; opens a GitHub issue (not PR)
on red so an existing canary isn't surprised by an unexpected PR.

This module never imports from app.py. The git helpers it needs are small
enough to duplicate; importing from app.py would create a cycle (app.py
imports this module to fire-and-forget the pipeline thread).
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Literal, Optional

logger = logging.getLogger("acp.onboarding_pipeline")

# Pipeline runs cap — protects the dashboard against a runaway customer
# image build (300s sandbox timeout * 30 probes worst-case is ~2.5h, cap
# the whole pipeline at 30 min).
PIPELINE_TIMEOUT_S = int(os.getenv("ACP_PIPELINE_TIMEOUT_SEC", "1800"))
SANDBOX_POLL_S = float(os.getenv("ACP_PIPELINE_POLL_SEC", "2.0"))
FAILED_TEMP_RETENTION_S = int(os.getenv("ACP_PIPELINE_FAILED_RETAIN_SEC", "86400"))  # 24 h

# Zip-upload safety caps (v60.1). Per-file and total caps protect against
# zipbombs; absolute path / .. traversal is a hard reject regardless of size.
ZIP_MAX_FILE_BYTES = int(os.getenv("ACP_ZIP_MAX_FILE_BYTES", str(50 * 1024 * 1024)))    # 50 MB per file
ZIP_MAX_TOTAL_BYTES = int(os.getenv("ACP_ZIP_MAX_TOTAL_BYTES", str(200 * 1024 * 1024))) # 200 MB total uncompressed
ZIP_MAX_FILES = int(os.getenv("ACP_ZIP_MAX_FILES", "10000"))


@dataclass
class PipelineResult:
    """Returned by run_pipeline() so the daemon-thread caller can log
    something useful even though it's not awaited synchronously."""
    request_id: str
    status: str  # PR_OPEN | SANDBOX_FAILED | PR_CREATE_FAILED | APPLY_FAILED
    pipeline_run_id: Optional[str]
    pr_url: Optional[str]
    applied_branch: Optional[str]
    last_error: str


# ─── zip-upload helpers (v60.1) ────────────────────────────────────────────


class ZipExtractError(Exception):
    """Raised by extract_zip_safe when the upload looks malicious or
    pathological. Distinct exception so the orchestrator can map it to
    APPLY_FAILED with a clear last_error instead of a generic crash."""


def extract_zip_safe(zip_bytes: bytes, dest_dir: str) -> int:
    """Extract a customer-uploaded zip to dest_dir with strict safety
    guards. Returns total uncompressed size in bytes.

    Guards:
      - Reject any entry whose normalized path escapes dest_dir (path
        traversal / absolute paths)
      - Reject if any single uncompressed file exceeds ZIP_MAX_FILE_BYTES
      - Reject if total uncompressed size exceeds ZIP_MAX_TOTAL_BYTES
      - Reject if entry count exceeds ZIP_MAX_FILES
      - Skip directories (they're materialised by file writes)
      - Skip symlinks (no symlink semantics for sandbox safety)
    """
    import zipfile

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as e:
        raise ZipExtractError(f"upload is not a valid zip file: {e!s}")

    abs_dest = os.path.realpath(dest_dir)
    if not os.path.isdir(abs_dest):
        os.makedirs(abs_dest, exist_ok=True)

    total = 0
    file_count = 0
    try:
        infos = zf.infolist()
        if len(infos) > ZIP_MAX_FILES:
            raise ZipExtractError(
                f"zip has {len(infos)} entries, exceeds cap of {ZIP_MAX_FILES}"
            )
        for info in infos:
            name = info.filename
            # Skip directories — they're created implicitly when files are written
            if name.endswith("/") or name.endswith("\\"):
                continue
            # Skip symlinks (high bit of external_attr indicates symlink on Unix)
            mode = (info.external_attr >> 16) & 0xFFFF
            if mode & 0o170000 == 0o120000:
                logger.warning(f"[zip] skipping symlink entry: {name!r}")
                continue
            # Path-traversal guard
            if name.startswith("/") or name.startswith("\\") or ":" in name[:3]:
                raise ZipExtractError(f"absolute path in zip: {name!r}")
            target = os.path.realpath(os.path.join(abs_dest, name))
            if not target.startswith(abs_dest + os.sep) and target != abs_dest:
                raise ZipExtractError(f"path traversal attempt: {name!r}")
            # Per-file size cap (uncompressed)
            if info.file_size > ZIP_MAX_FILE_BYTES:
                raise ZipExtractError(
                    f"{name!r} is {info.file_size} bytes uncompressed, "
                    f"exceeds per-file cap of {ZIP_MAX_FILE_BYTES}"
                )
            total += info.file_size
            if total > ZIP_MAX_TOTAL_BYTES:
                raise ZipExtractError(
                    f"total uncompressed size > {ZIP_MAX_TOTAL_BYTES} bytes "
                    f"after {file_count + 1} files — possible zipbomb"
                )
            os.makedirs(os.path.dirname(target) or abs_dest, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                # 64 KB chunks; same belt-and-braces against zipbomb decompression
                # — if the actual decompressed bytes exceed the declared file_size,
                # the per-file cap check above wouldn't catch it. So track here too.
                written = 0
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > ZIP_MAX_FILE_BYTES:
                        raise ZipExtractError(
                            f"{name!r} expanded beyond declared file_size "
                            f"(decompression bomb suspected)"
                        )
                    dst.write(chunk)
            file_count += 1
    finally:
        zf.close()

    if file_count == 0:
        raise ZipExtractError("zip contained no files")
    return total


def git_init_for_diff(extract_dir: str) -> tuple[bool, str]:
    """Make extract_dir into a git repo with one baseline commit, so we
    can `git diff HEAD` after apply_report() to capture the unified
    patch. Returns (ok, error). Identity is set at commit time only —
    no global git config touched.

    Empty repos can't commit without --allow-empty. We force the issue
    with `--allow-empty-message --allow-empty` so the apply diff will
    later show every file as "added".
    """
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "ACP Sandbox", "GIT_AUTHOR_EMAIL": "acp-sandbox@acpgovernance.com",
        "GIT_COMMITTER_NAME": "ACP Sandbox", "GIT_COMMITTER_EMAIL": "acp-sandbox@acpgovernance.com",
    }
    cmds = [
        ["git", "-C", extract_dir, "init", "-q"],
        # Use main as the default branch so older git versions don't warn
        ["git", "-C", extract_dir, "checkout", "-q", "-b", "acp-baseline"],
        ["git", "-C", extract_dir, "add", "-A"],
        ["git", "-C", extract_dir, "commit", "-q",
         "--allow-empty", "--allow-empty-message", "-m", "ACP baseline (pre-apply)"],
    ]
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env)
        except Exception as e:
            return False, f"git_init_for_diff: {cmd[3] if len(cmd) > 3 else cmd[-1]}: {e!s}"
        if r.returncode != 0:
            # `checkout -b` after init is a noop edge case on some git versions;
            # don't hard-fail if the issue is the branch already existing.
            if cmd[3] == "checkout" and "already exists" in r.stderr:
                continue
            return False, f"git_init_for_diff: {cmd[3]}: {r.stderr.strip()[:300]}"
    return True, ""


def synthesize_dockerfile_if_missing(extract_dir: str) -> bool:
    """If the customer's zip has no Dockerfile, write a minimal one in
    extract_dir so apply_clone mode can build an image. Returns True if a
    file was written.

    Heuristic: python:3.11 + pip install -r requirements.txt (if present)
    + uvicorn launching app:app on 8000. Suits the FastAPI/Flask majority
    of agents we see; non-Python or non-FastAPI projects need a real
    Dockerfile in the zip and will fail loudly here otherwise.

    The synthesized Dockerfile is NOT included in the patch bundle —
    we don't want to push noise into the customer's repo.
    """
    dockerfile_path = os.path.join(extract_dir, "Dockerfile")
    if os.path.exists(dockerfile_path):
        return False
    has_requirements = os.path.isfile(os.path.join(extract_dir, "requirements.txt"))
    install_step = "RUN pip install --no-cache-dir -r requirements.txt" if has_requirements else \
                   "RUN pip install --no-cache-dir fastapi uvicorn"
    content = f"""# Auto-generated by ACP sandbox-verify pipeline (v60.1) — NOT included in patch bundle
FROM python:3.11-slim
WORKDIR /app
COPY . /app
{install_step}
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
"""
    try:
        with open(dockerfile_path, "w", encoding="utf-8") as f:
            f.write(content)
        return True
    except Exception as e:
        logger.warning(f"[zip] failed to synthesize Dockerfile: {e!r}")
        return False


# ─── git plumbing — duplicated from app.py to avoid circular imports ────────

def _normalize_git_url(url: str, branch: str) -> tuple[str, str, str]:
    """Strip /tree/branch/subdir from web URLs. Returns (clone_url, branch, subdir).

    Mirrors app._normalize_git_url. Kept inline so this module has no
    runtime dependency on app.py (which imports *this* module).
    """
    m = re.match(r"(https?://github\.com/[^/]+/[^/]+)(?:/tree/([^/]+)(?:/(.+))?)?", url)
    if m:
        clone_url = m.group(1)
        if m.group(2):
            branch = m.group(2)
        return clone_url, branch, m.group(3) or ""
    m = re.match(r"(https?://[^/]*gitlab[^/]*/[^/]+/[^/]+)(?:/-/tree/([^/]+)(?:/(.+))?)?", url)
    if m:
        clone_url = m.group(1)
        if m.group(2):
            branch = m.group(2)
        return clone_url, branch, m.group(3) or ""
    return url, branch, ""


def _build_auth_url(url: str, token: str, provider: str) -> str:
    """Insert the customer's PAT into the clone URL. Mirrors app._build_auth_url."""
    if not token:
        return url
    if provider == "github":
        return url.replace("https://", f"https://{token}@")
    if provider == "gitlab":
        return url.replace("https://", f"https://oauth2:{token}@")
    if provider == "azure_devops":
        return url.replace("https://", f"https://pat:{token}@")
    if provider == "bitbucket":
        return url.replace("https://", f"https://x-token-auth:{token}@")
    return url.replace("https://", f"https://{token}@")


# ─── broadcast helper — best-effort WS push, not load-bearing ───────────────

def _broadcast(event: str, payload: dict) -> None:
    """Forward to the dashboard's WS broadcaster if available. Pipeline
    progress is purely additive; never raise from here."""
    try:
        from sandbox_runner import _broadcast as ws_broadcast
        ws_broadcast(event, payload)
    except Exception as e:
        logger.debug(f"[pipeline] broadcast {event!r} skipped: {e!r}")


# ─── status update helper ──────────────────────────────────────────────────

def _update_request(
    db_session_factory: Callable,
    req_id: str,
    **fields: Any,
) -> None:
    """Atomic update of OnboardingRequestModel. Caller passes the columns
    they want to set; we open one session, mutate, commit, close.

    Truncates `last_error` to 4000 chars to keep the row size sane.
    """
    try:
        from db import OnboardingRequestModel
        with db_session_factory() as s:
            onb = s.get(OnboardingRequestModel, req_id)
            if onb is None:
                logger.warning(f"[pipeline] request {req_id} disappeared mid-pipeline")
                return
            for k, v in fields.items():
                if k == "last_error" and isinstance(v, str):
                    v = v[:4000]
                setattr(onb, k, v)
            onb.updated_at = datetime.utcnow()
            s.commit()
    except Exception as e:
        logger.warning(f"[pipeline] update {req_id} failed: {e!r}")


# ─── apply_report — reuse the SDK's programmatic entry ──────────────────────

def _run_apply_report(
    scan_report: dict,
    apply_dir: str,
    bu: str,
    budget: float,
    governance_config: Optional[dict],
) -> tuple[bool, str]:
    """Write the scan report to a file in apply_dir, then invoke apply_report().

    Returns (ok, error_message). On success, error_message is empty.
    """
    import sys

    # The scanner's project_root must point to where files actually live, not
    # to the absolute path on the dashboard host (which differs from the path
    # on whoever ran the scan originally).
    report_copy = dict(scan_report)
    report_copy["project_root"] = apply_dir

    report_path = os.path.join(apply_dir, ".acp_pipeline_report.json")
    try:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report_copy, f)
    except Exception as e:
        return False, f"could not write scan report: {e!s}"

    # Find acp_apply — supports both prod (/app/acp-sdk) and dev layouts
    apply_fn = None
    for sdk_path in (
        "/app/acp-sdk/scanners",
        os.path.join(os.path.dirname(__file__), "..", "acp-sdk", "scanners"),
    ):
        try:
            if sdk_path not in sys.path:
                sys.path.insert(0, sdk_path)
            from acp_apply import apply_report as apply_fn  # noqa: F811
            break
        except ImportError:
            continue
    if apply_fn is None:
        return False, "acp_apply not importable — sdk path not on PYTHONPATH"

    try:
        apply_fn(
            report_path=report_path,
            bu=bu,
            budget=budget,
            tier="TIER_2",
            dry_run=False,
            backup=False,
            governance_config=governance_config,
        )
        return True, ""
    except Exception as e:
        logger.exception("[pipeline] apply_report raised")
        return False, f"apply_report failed: {e!s}"


# ─── sandbox wait — block on the run_sandbox daemon thread ─────────────────

def _wait_for_sandbox(
    db_session_factory: Callable,
    sandbox_run_id: str,
    deadline_ts: float,
) -> tuple[str, dict]:
    """Poll sandbox_test_runs until terminal status or deadline.

    Returns (overall_status, summary_dict). overall_status is one of
    "completed" / "failed" / "timeout". summary_dict carries the probe counts.
    """
    from db import SandboxTestRunModel, SandboxProbeResultModel
    while time.time() < deadline_ts:
        try:
            with db_session_factory() as s:
                run = s.get(SandboxTestRunModel, sandbox_run_id)
                if run is not None and run.status in ("completed", "failed"):
                    customer_total = customer_passed = customer_failed = 0
                    rows = s.query(SandboxProbeResultModel).filter_by(
                        run_id=sandbox_run_id
                    ).all()
                    for r in rows:
                        if (r.probe_kind or "acp") == "customer_pytest":
                            customer_total += 1
                            if r.status == "pass":
                                customer_passed += 1
                            elif r.status == "fail":
                                customer_failed += 1
                    return run.status, {
                        "total": run.total_probes,
                        "passed": run.passed_probes,
                        "failed": run.failed_probes,
                        "skipped": run.skipped_probes,
                        "customer_pytest_total": customer_total,
                        "customer_pytest_passed": customer_passed,
                        "customer_pytest_failed": customer_failed,
                        "error": run.error or "",
                    }
        except Exception as e:
            logger.warning(f"[pipeline] poll error: {e!r}")
        time.sleep(SANDBOX_POLL_S)
    return "timeout", {}


# ─── git push helper ───────────────────────────────────────────────────────

def _git_commit_and_push(
    repo_dir: str,
    branch_name: str,
    commit_msg: str,
) -> tuple[bool, str]:
    """checkout -b, add, commit, push. Returns (ok, error).

    Token is already baked into the remote URL by _build_auth_url at clone
    time, so no per-command auth env needed here.
    """
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "ACP Governance",
        "GIT_AUTHOR_EMAIL": "acp@acpgovernance.com",
        "GIT_COMMITTER_NAME": "ACP Governance",
        "GIT_COMMITTER_EMAIL": "acp@acpgovernance.com",
    }
    cmds = [
        ["git", "-C", repo_dir, "checkout", "-b", branch_name],
        ["git", "-C", repo_dir, "add", "-A"],
        ["git", "-C", repo_dir, "commit", "-m", commit_msg],
        ["git", "-C", repo_dir, "push", "-u", "origin", branch_name],
    ]
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
        except Exception as e:
            return False, f"git {cmd[2] if len(cmd) > 2 else cmd[-1]}: {e!s}"
        if r.returncode != 0:
            return False, f"git {cmd[2] if len(cmd) > 2 else cmd[-1]}: {r.stderr.strip()[:300]}"
    return True, ""


# ─── failed-temp retention ─────────────────────────────────────────────────

def _scrub_git_remote_token(repo_dir: str) -> None:
    """Strip plaintext PATs from .git/config before a failed-pipeline temp
    dir is retained for debug. The github-source clone uses an
    auth-baked URL like `https://ghp_xxx@github.com/owner/repo`, and that
    URL lands in .git/config — retaining the dir for 24h would leave the
    customer's PAT readable on the dashboard host filesystem.

    Idempotent + best-effort: any failure here is logged but the retain
    proceeds anyway (debug visibility wins over a config-rewrite hiccup).
    """
    config_path = os.path.join(repo_dir, ".git", "config")
    if not os.path.isfile(config_path):
        return
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            text = f.read()
        # Match `https://<token>@host/...` with token containing no `/` or `@`.
        # Replace with `https://host/...` so the URL stays parseable but the
        # secret is gone. Same shape works for `https://oauth2:<token>@`
        # (gitlab) and `https://pat:<token>@` (azure_devops) — strip any
        # `<creds>@` segment inside an `https://` URL.
        scrubbed = re.sub(
            r"(https?://)([^/\s@]+@)+",
            r"\1[ACP_TOKEN_SCRUBBED]@",
            text,
        )
        if scrubbed != text:
            with open(config_path, "w", encoding="utf-8") as f:
                f.write(scrubbed)
            logger.info(f"[pipeline] scrubbed git remote token from {config_path}")
    except Exception as e:
        logger.warning(f"[pipeline] scrub git remote token failed: {e!r}")


def _retain_failed_dir(src: str, req_id: str) -> str:
    """Move a failed-pipeline temp dir to /tmp/acp-failed-{req_id}-{ts}/.

    Scrubs any plaintext PAT in .git/config before the move so 24h
    debug retention doesn't leak credentials.

    Returns the retained path. On failure, returns "" and the orchestrator
    falls back to plain shutil.rmtree (cleanup wins over debug retention).
    """
    if not src or not os.path.isdir(src):
        return ""
    _scrub_git_remote_token(src)
    ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    dest = f"/tmp/acp-failed-{req_id}-{ts}"
    try:
        shutil.move(src, dest)
        return dest
    except Exception as e:
        logger.warning(f"[pipeline] failed-dir retention skipped: {e!r}")
        return ""


def cleanup_old_failed_dirs(max_age_s: int = FAILED_TEMP_RETENTION_S) -> int:
    """Sweep /tmp/acp-failed-* dirs older than max_age_s. Called from the
    dashboard atexit hook + startup. Returns count removed."""
    removed = 0
    cutoff = time.time() - max_age_s
    try:
        for entry in os.listdir("/tmp"):
            if not entry.startswith("acp-failed-"):
                continue
            path = os.path.join("/tmp", entry)
            try:
                if os.path.isdir(path) and os.stat(path).st_mtime < cutoff:
                    shutil.rmtree(path, ignore_errors=True)
                    removed += 1
            except Exception:
                pass
    except FileNotFoundError:
        pass
    except Exception as e:
        logger.warning(f"[pipeline] failed-dir sweep error: {e!r}")
    return removed


# ─── primary entry ─────────────────────────────────────────────────────────

def run_pipeline(
    req_id: str,
    *,
    mode: Literal["onboard", "reverify"] = "onboard",
    push_on_green: bool = True,
    db_session_factory: Optional[Callable] = None,
    dashboard_url: str = "",
) -> PipelineResult:
    """Entry point for sandbox-verify-then-PR. Always runs in the calling
    thread — fire-and-forget the call from a daemon thread in app.py.

    `mode="reverify"` is for the 6h loan canary cron. Skips push, opens a
    GitHub issue on red. Otherwise identical wiring.
    """
    if db_session_factory is None:
        try:
            from agent_store import _Session
            db_session_factory = _Session
        except Exception as e:
            return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                                  f"could not resolve db session: {e!s}")

    return _run_pipeline_inner(
        req_id, mode=mode, push_on_green=push_on_green,
        db_session_factory=db_session_factory, dashboard_url=dashboard_url,
    )


def _run_pipeline_inner(
    req_id: str,
    *,
    mode: str,
    push_on_green: bool,
    db_session_factory: Callable,
    dashboard_url: str,
) -> PipelineResult:
    from db import OnboardingRequestModel

    # 1. Read the request
    with db_session_factory() as s:
        onb = s.get(OnboardingRequestModel, req_id)
        if onb is None:
            return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                                  "onboarding request not found")
        source_type = (getattr(onb, "source_type", None) or "github").strip().lower()
        repo_url = onb.repo_url or ""
        branch = onb.git_branch or "main"
        token_encrypted = onb.git_token_encrypted or ""
        provider = onb.git_provider or "github"
        agent_code = (onb.agent_code or "").strip()
        agent_name = onb.agent_name or agent_code or "agent"
        bu = onb.bu_name or "default"
        budget = onb.workflow_budget_usd or 50.0
        scan_report_json = onb.scan_report_json or "{}"
        governance_config_json = onb.governance_config_json or "{}"
        agent_id = onb.agent_id or ""
        vuln_summary_json = onb.vuln_summary_json or "{}"
        # v60.1 — read uploaded zip bytes if this is a zip-source request
        uploaded_code_zip = getattr(onb, "uploaded_code_zip", None) if source_type == "zip" else None

    if source_type == "github" and not repo_url:
        _update_request(db_session_factory, req_id,
                        status="APPLY_FAILED",
                        last_error="no repo_url on onboarding request")
        return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                              "no repo_url")
    if source_type == "zip" and not uploaded_code_zip:
        _update_request(db_session_factory, req_id,
                        status="APPLY_FAILED",
                        last_error="source_type=zip but no uploaded_code_zip on request")
        return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                              "no uploaded_code_zip")

    try:
        scan_report = json.loads(scan_report_json)
    except Exception:
        scan_report = {}
    if not scan_report.get("integration_points"):
        _update_request(db_session_factory, req_id,
                        status="APPLY_FAILED",
                        last_error="scan report has no integration_points")
        return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                              "no integration_points")

    try:
        governance_config = json.loads(governance_config_json) or None
    except Exception:
        governance_config = None

    # Decrypt the customer's PAT once (github source only). Failures here
    # are not user-correctable via the dashboard — surface a clear
    # last_error and stop. Zip-source skips this entirely.
    git_token = ""
    if source_type == "github":
        try:
            from app import _decrypt_token
            git_token = _decrypt_token(token_encrypted) if token_encrypted else ""
        except Exception as e:
            _update_request(db_session_factory, req_id,
                            status="APPLY_FAILED",
                            last_error=f"token decrypt failed: {e!s}")
            return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                                  f"token decrypt failed: {e!s}")

    _update_request(db_session_factory, req_id,
                    status="SANDBOX_VERIFYING", last_error="")
    _broadcast("pipeline_started", {
        "req_id": req_id, "mode": mode, "agent_code": agent_code,
        "source_type": source_type,
    })

    deadline_ts = time.time() + PIPELINE_TIMEOUT_S
    tmpdir_path = ""
    # `clone_url` and `branch` only meaningful for github source — pre-init
    # so the post-sandbox push block doesn't NameError if we somehow take
    # the wrong branch. Zip path never reads them.
    clone_url = ""

    try:
        # 2. Materialise the customer's code at apply_dir.
        #    github → git clone, zip → extract + git init for diff.
        tmpdir = tempfile.mkdtemp(prefix=f"acp-pipeline-{req_id}-")
        tmpdir_path = tmpdir

        if source_type == "github":
            clone_url, branch, subdir = _normalize_git_url(repo_url, branch)
            auth_url = _build_auth_url(clone_url, git_token, provider)
            try:
                r = subprocess.run(
                    ["git", "clone", "-b", branch, auth_url, tmpdir],
                    capture_output=True, text=True, timeout=180,
                )
            except Exception as e:
                return _fail(db_session_factory, req_id, tmpdir_path,
                             "APPLY_FAILED", f"clone exception: {e!s}")
            if r.returncode != 0:
                return _fail(db_session_factory, req_id, tmpdir_path,
                             "APPLY_FAILED", f"clone failed: {r.stderr.strip()[:300]}")
            apply_dir = os.path.join(tmpdir, subdir) if subdir else tmpdir
            if not os.path.isdir(apply_dir):
                return _fail(db_session_factory, req_id, tmpdir_path,
                             "APPLY_FAILED", f"subdir missing after clone: {subdir!r}")

        else:  # source_type == "zip"
            try:
                extract_zip_safe(uploaded_code_zip, tmpdir)
            except ZipExtractError as e:
                return _fail(db_session_factory, req_id, tmpdir_path,
                             "APPLY_FAILED", f"zip extract failed: {e!s}")
            apply_dir = tmpdir
            # Synthesize a Dockerfile if missing — needed for apply_clone
            # mode to build an image. Marker prevents this synthesized file
            # from showing up in the patch bundle later.
            synthesize_dockerfile_if_missing(apply_dir)
            # git-init so we can `git diff HEAD` after apply_report() to
            # produce the unified diff for the patch bundle.
            ok, err = git_init_for_diff(apply_dir)
            if not ok:
                return _fail(db_session_factory, req_id, tmpdir_path,
                             "APPLY_FAILED", f"git init for diff failed: {err}")

        # 3. Apply govern() against the local clone
        ok, err = _run_apply_report(scan_report, apply_dir, bu, budget, governance_config)
        if not ok:
            return _fail(db_session_factory, req_id, tmpdir_path, "APPLY_FAILED", err)
        _broadcast("apply_complete", {"req_id": req_id, "agent_code": agent_code})

        # 4. Run sandbox against the local clone (probes + customer pytest)
        try:
            from sandbox_runner import run_sandbox
            sandbox_run_id = run_sandbox(
                db_session_factory=db_session_factory,
                agent_id=agent_id,
                agent_code=agent_code,
                branch="",  # not pushed yet
                trigger_reason=f"pipeline:{mode}",
                local_repo_path=apply_dir,
                run_customer_tests=True,
            )
        except Exception as e:
            return _fail(db_session_factory, req_id, tmpdir_path, "APPLY_FAILED",
                         f"sandbox launch failed: {e!s}")
        if not sandbox_run_id:
            return _fail(db_session_factory, req_id, tmpdir_path, "APPLY_FAILED",
                         "sandbox failed to create run row")

        _update_request(db_session_factory, req_id, pipeline_run_id=sandbox_run_id)

        sb_status, sb_summary = _wait_for_sandbox(db_session_factory, sandbox_run_id, deadline_ts)
        if sb_status == "timeout":
            return _fail(db_session_factory, req_id, tmpdir_path, "SANDBOX_FAILED",
                         f"sandbox exceeded {PIPELINE_TIMEOUT_S}s wall-clock cap")
        if sb_status == "failed":
            err_msg = (
                f"sandbox red: {sb_summary.get('failed', 0)} of "
                f"{sb_summary.get('total', 0)} probes/tests failed. "
                f"{sb_summary.get('error', '')}"
            )
            return _fail(db_session_factory, req_id, tmpdir_path,
                         "SANDBOX_FAILED", err_msg)

        # 5. Sandbox green. If reverify mode, we're done — no push, no PR.
        if not push_on_green:
            _broadcast("pipeline_complete", {
                "req_id": req_id, "mode": mode, "outcome": "verified_no_push",
            })
            _update_request(db_session_factory, req_id, status="ACTIVE")
            shutil.rmtree(tmpdir_path, ignore_errors=True)
            return PipelineResult(req_id, "ACTIVE", sandbox_run_id, None, None, "")

        # 5b. Sandbox green. Zip-source: generate downloadable patch bundle,
        #     status PATCH_READY. No push, no PR — by design (the customer
        #     uploaded a zip *because* they don't want us writing to their repo).
        if source_type == "zip":
            try:
                from patch_bundle import generate as generate_bundle
                bundle_bytes, bundle_filename = generate_bundle(
                    apply_dir,
                    agent_code=agent_code, agent_name=agent_name, bu=bu,
                    governance_config=governance_config,
                    sandbox_summary=sb_summary,
                )
            except Exception as e:
                logger.exception("[pipeline] patch bundle generation failed")
                return _fail(db_session_factory, req_id, tmpdir_path,
                             "APPLY_FAILED",
                             f"patch bundle generation failed: {e!s}")

            _update_request(db_session_factory, req_id,
                            status="PATCH_READY",
                            patched_bundle_data=bundle_bytes,
                            patched_bundle_filename=bundle_filename,
                            last_error="")
            _broadcast("patch_ready", {
                "req_id": req_id, "filename": bundle_filename,
                "bundle_size": len(bundle_bytes),
            })
            _broadcast("pipeline_complete", {
                "req_id": req_id, "mode": mode, "outcome": "patch_ready",
            })
            shutil.rmtree(tmpdir_path, ignore_errors=True)
            return PipelineResult(req_id, "PATCH_READY", sandbox_run_id, None, None, "")

        # 6. Push the apply branch, then open the PR (github source)
        new_branch = f"acp/govern-{agent_code.lower() or 'agent'}"
        ok, err = _git_commit_and_push(
            tmpdir, new_branch,
            f"feat: add ACP governance integration\n\n"
            f"Agent: {agent_code}\nBU: {bu}\n"
            f"Sandbox verification: {sb_summary.get('passed', 0)}/{sb_summary.get('total', 0)} passed",
        )
        if not ok:
            return _fail(db_session_factory, req_id, tmpdir_path,
                         "PR_CREATE_FAILED", f"push failed: {err}", retain=True,
                         partial={"applied_branch": new_branch})

        _update_request(db_session_factory, req_id, applied_branch=new_branch)

        # 7. Open the PR
        try:
            from github_pr import open_pr, render_pr_body, InsufficientTokenScopeError
        except ImportError as e:
            return _fail(db_session_factory, req_id, tmpdir_path,
                         "PR_CREATE_FAILED", f"github_pr import failed: {e!s}",
                         retain=True,
                         partial={"applied_branch": new_branch})

        try:
            try:
                vuln_summary = json.loads(vuln_summary_json)
            except Exception:
                vuln_summary = {}
            try:
                import yaml as _yaml
                gc_yaml = _yaml.safe_dump(governance_config or {}, sort_keys=True, default_flow_style=False)
            except Exception:
                gc_yaml = json.dumps(governance_config or {}, indent=2)

            body = render_pr_body(
                agent_code=agent_code,
                agent_name=agent_name,
                bu=bu,
                dashboard_url=dashboard_url,
                onboarding_request_id=req_id,
                aegis_summary=vuln_summary,
                sandbox_summary=sb_summary,
                governance_config_yaml=gc_yaml,
            )
            pr_url = open_pr(
                repo_url=clone_url,
                token=git_token,
                head_branch=new_branch,
                base_branch=branch,
                title=f"[ACP] Inject govern() — {agent_code}",
                body=body,
            )
        except InsufficientTokenScopeError as e:
            return _fail(db_session_factory, req_id, tmpdir_path,
                         "PR_CREATE_FAILED", f"INSUFFICIENT_TOKEN_SCOPE: {e!s}",
                         retain=True,
                         partial={"applied_branch": new_branch})
        except Exception as e:
            return _fail(db_session_factory, req_id, tmpdir_path,
                         "PR_CREATE_FAILED", f"PR open failed: {e!s}",
                         retain=True,
                         partial={"applied_branch": new_branch})

        # 8. Done
        _update_request(db_session_factory, req_id,
                        status="PR_OPEN", pr_url=pr_url,
                        applied_branch=new_branch, last_error="")
        _broadcast("pr_opened", {
            "req_id": req_id, "pr_url": pr_url, "branch": new_branch,
        })
        _broadcast("pipeline_complete", {
            "req_id": req_id, "mode": mode, "outcome": "pr_open", "pr_url": pr_url,
        })
        shutil.rmtree(tmpdir_path, ignore_errors=True)
        return PipelineResult(req_id, "PR_OPEN", sandbox_run_id, pr_url, new_branch, "")

    except Exception as e:
        logger.exception("[pipeline] unexpected exception")
        return _fail(db_session_factory, req_id, tmpdir_path,
                     "APPLY_FAILED",
                     f"unexpected error: {e!s}\n{traceback.format_exc()[:1500]}")


def _fail(
    db_session_factory: Callable,
    req_id: str,
    tmpdir_path: str,
    status: str,
    last_error: str,
    *,
    retain: bool = True,
    partial: Optional[dict] = None,
) -> PipelineResult:
    """Centralised failure path. Updates request row, retains or cleans up
    the temp dir per `retain`, broadcasts pipeline_failed."""
    fields: dict[str, Any] = {"status": status, "last_error": last_error}
    if partial:
        fields.update(partial)
    _update_request(db_session_factory, req_id, **fields)
    _broadcast("pipeline_failed", {
        "req_id": req_id, "status": status, "error": last_error[:500],
    })
    if tmpdir_path and os.path.isdir(tmpdir_path):
        if retain:
            retained = _retain_failed_dir(tmpdir_path, req_id)
            if retained:
                logger.info(f"[pipeline] failed dir retained at {retained}")
            else:
                shutil.rmtree(tmpdir_path, ignore_errors=True)
        else:
            shutil.rmtree(tmpdir_path, ignore_errors=True)
    return PipelineResult(req_id, status,
                          fields.get("pipeline_run_id"),
                          fields.get("pr_url"),
                          fields.get("applied_branch"),
                          last_error)


# ─── retry-PR helper used by /api/onboarding/{req_id}/retry-pr ─────────────

def retry_pr_only(
    req_id: str,
    *,
    db_session_factory: Optional[Callable] = None,
    dashboard_url: str = "",
) -> PipelineResult:
    """Re-attempt just the PR-creation step for a request stuck in
    PR_CREATE_FAILED. Assumes the apply branch was already pushed
    (applied_branch column populated)."""
    from db import OnboardingRequestModel

    if db_session_factory is None:
        from agent_store import _Session
        db_session_factory = _Session

    with db_session_factory() as s:
        onb = s.get(OnboardingRequestModel, req_id)
        if onb is None:
            return PipelineResult(req_id, "APPLY_FAILED", None, None, None,
                                  "request not found")
        if onb.status != "PR_CREATE_FAILED":
            return PipelineResult(req_id, onb.status, onb.pipeline_run_id,
                                  onb.pr_url, onb.applied_branch,
                                  f"retry-pr only valid from PR_CREATE_FAILED, "
                                  f"current status is {onb.status}")
        if not onb.applied_branch:
            return PipelineResult(req_id, "PR_CREATE_FAILED", onb.pipeline_run_id,
                                  None, None,
                                  "no applied_branch — cannot retry PR without a pushed branch")
        repo_url = onb.repo_url or ""
        token_encrypted = onb.git_token_encrypted or ""
        agent_code = onb.agent_code or ""
        bu = onb.bu_name or "default"
        base_branch = onb.git_branch or "main"
        applied_branch = onb.applied_branch
        vuln_summary_json = onb.vuln_summary_json or "{}"
        governance_config_json = onb.governance_config_json or "{}"

    try:
        from app import _decrypt_token
        git_token = _decrypt_token(token_encrypted) if token_encrypted else ""
    except Exception as e:
        _update_request(db_session_factory, req_id,
                        last_error=f"retry-pr token decrypt failed: {e!s}")
        return PipelineResult(req_id, "PR_CREATE_FAILED", None, None,
                              applied_branch, f"token decrypt failed: {e!s}")

    clone_url, branch, _ = _normalize_git_url(repo_url, base_branch)
    try:
        from github_pr import open_pr, render_pr_body, InsufficientTokenScopeError
        try:
            vuln_summary = json.loads(vuln_summary_json)
        except Exception:
            vuln_summary = {}
        try:
            governance_config = json.loads(governance_config_json) or {}
        except Exception:
            governance_config = {}
        try:
            import yaml as _yaml
            gc_yaml = _yaml.safe_dump(governance_config, sort_keys=True, default_flow_style=False)
        except Exception:
            gc_yaml = json.dumps(governance_config, indent=2)
        body = render_pr_body(
            agent_code=agent_code, agent_name=agent_code,
            bu=bu, dashboard_url=dashboard_url,
            onboarding_request_id=req_id,
            aegis_summary=vuln_summary,
            sandbox_summary={"total": 0, "passed": 0, "failed": 0, "skipped": 0},
            governance_config_yaml=gc_yaml,
        )
        pr_url = open_pr(
            repo_url=clone_url, token=git_token,
            head_branch=applied_branch, base_branch=base_branch,
            title=f"[ACP] Inject govern() — {agent_code}",
            body=body,
        )
    except InsufficientTokenScopeError as e:
        _update_request(db_session_factory, req_id,
                        last_error=f"INSUFFICIENT_TOKEN_SCOPE: {e!s}")
        return PipelineResult(req_id, "PR_CREATE_FAILED", None, None,
                              applied_branch, f"INSUFFICIENT_TOKEN_SCOPE: {e!s}")
    except Exception as e:
        _update_request(db_session_factory, req_id,
                        last_error=f"retry-pr failed: {e!s}")
        return PipelineResult(req_id, "PR_CREATE_FAILED", None, None,
                              applied_branch, f"PR open failed: {e!s}")

    _update_request(db_session_factory, req_id,
                    status="PR_OPEN", pr_url=pr_url, last_error="")
    _broadcast("pr_opened", {
        "req_id": req_id, "pr_url": pr_url, "branch": applied_branch,
    })
    return PipelineResult(req_id, "PR_OPEN", None, pr_url, applied_branch, "")
