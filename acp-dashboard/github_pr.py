"""GitHub PR creation for the sandbox-verify-then-PR onboarding pipeline (v60).

Thin PyGithub wrapper used by `onboarding_pipeline.run_pipeline()` to open a
PR back to the customer's repo *after* the local sandbox has verified the
applied govern() integration. Isolated in its own module so it can be
mocked cleanly in tests and so the pipeline orchestrator stays focused on
sequencing.

Single entry: `open_pr(repo_url, token, head_branch, base_branch, title, body)
returns the PR HTML URL. Failures raise either `InsufficientTokenScopeError`
(when the customer's PAT lacks `repo:write`) or `PROpenError` (everything
else — a wrapped `GithubException`).

Auth: the token is the same value the orchestrator already decrypted from
`OnboardingRequestModel.git_token_encrypted`. Don't re-decrypt here.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

logger = logging.getLogger("acp.github_pr")


class GithubPRError(Exception):
    """Base for github_pr errors."""


class InsufficientTokenScopeError(GithubPRError):
    """Customer's PAT lacks `repo` (write) scope. Surface to dashboard so the
    customer knows exactly what to fix — they'll need to regenerate the
    token with the missing scope."""


class PROpenError(GithubPRError):
    """Anything that broke during PR creation that isn't a token-scope issue
    (network, repo not found, head branch missing on remote, etc.)."""


def _parse_owner_repo(repo_url: str) -> tuple[str, str]:
    """Extract (owner, repo) from any of the URL shapes we accept on
    onboarding submission. Strips trailing ``.git`` and any embedded auth
    so PyGithub gets a clean ``owner/repo``.

    Accepts:
      - https://github.com/owner/repo(.git)
      - https://github.com/owner/repo/tree/branch/...
      - https://oauth2:TOKEN@github.com/owner/repo(.git)
      - git@github.com:owner/repo(.git)
      - owner/repo (already normalized)
    """
    raw = repo_url.strip()
    if not raw:
        raise PROpenError("Empty repo_url")

    # Strip embedded basic-auth (https://user:tok@github.com/...)
    raw = re.sub(r"https?://[^@/]+@", "https://", raw)

    # SSH form
    m = re.match(r"git@github\.com:([^/]+)/([^/.]+?)(?:\.git)?/?$", raw)
    if m:
        return m.group(1), m.group(2)

    # HTTPS form (with optional /tree/branch/...)
    m = re.match(
        r"https?://github\.com/([^/]+)/([^/.]+?)(?:\.git)?(?:/tree/.+)?/?$",
        raw,
    )
    if m:
        return m.group(1), m.group(2)

    # Already-normalized owner/repo
    m = re.match(r"^([^/\s]+)/([^/.\s]+?)(?:\.git)?$", raw)
    if m:
        return m.group(1), m.group(2)

    raise PROpenError(f"Could not parse owner/repo from URL: {repo_url!r}")


def open_pr(
    repo_url: str,
    token: str,
    head_branch: str,
    base_branch: str,
    title: str,
    body: str,
    *,
    draft: bool = False,
) -> str:
    """Open a PR on the customer's GitHub repo. Returns the PR HTML URL.

    Raises ``InsufficientTokenScopeError`` if the token lacks repo:write.
    Raises ``PROpenError`` for any other failure (404, network, malformed).

    Note on auth: ``token`` should already be the plaintext PAT (caller
    already decrypted it). No re-decrypt happens here.
    """
    if not token:
        raise PROpenError("open_pr called without a token")
    if not head_branch:
        raise PROpenError("open_pr called without a head_branch")

    try:
        from github import Github
        from github.GithubException import GithubException
    except ImportError as e:
        raise PROpenError(
            "PyGithub not installed — run `pip install PyGithub>=2.1`"
        ) from e

    owner, repo_name = _parse_owner_repo(repo_url)

    try:
        gh = Github(token)
        repo = gh.get_repo(f"{owner}/{repo_name}")
        pr = repo.create_pull(
            title=title[:256],  # GitHub PR title cap
            body=body,
            head=head_branch,
            base=base_branch or "main",
            draft=draft,
        )
        return pr.html_url
    except GithubException as e:
        # Token scope failures land here. PyGithub surfaces them as 403
        # with a helpful body, or 404 if the repo isn't visible to the
        # token at all (also a scope/permission problem in practice).
        status = getattr(e, "status", 0)
        msg = ""
        try:
            data = getattr(e, "data", None) or {}
            msg = data.get("message", "") if isinstance(data, dict) else str(data)
        except Exception:
            msg = str(e)

        if status == 403 or (status == 404 and "Not Found" in msg):
            # 404 here usually means: token can't see the repo, which is
            # functionally the same as "missing scope" from the caller's
            # POV. Surface as scope error so the customer regenerates.
            raise InsufficientTokenScopeError(
                f"GitHub returned {status} ({msg or 'no message'}). "
                f"The PAT for {owner}/{repo_name} likely lacks `repo` (write) "
                "scope, or the repo isn't visible to this token. Regenerate "
                "the token with `repo` scope and resubmit onboarding."
            ) from e

        # Reproducible head/base mismatch — distinct error so the orchestrator
        # can surface it without forcing a token regen.
        if status == 422:
            raise PROpenError(
                f"GitHub 422 ({msg}). Common causes: head branch {head_branch!r} "
                f"not pushed yet, no commits between {head_branch} and "
                f"{base_branch}, or PR already open."
            ) from e

        raise PROpenError(f"GitHub {status}: {msg}") from e
    except InsufficientTokenScopeError:
        raise
    except Exception as e:
        # Network, DNS, SSL, etc.
        raise PROpenError(f"Unexpected error opening PR: {e!r}") from e


def render_pr_body(
    *,
    agent_code: str,
    agent_name: str,
    bu: str,
    dashboard_url: str,
    onboarding_request_id: str,
    aegis_summary: dict,
    sandbox_summary: dict,
    governance_config_yaml: str,
    previous_governance_config_yaml: Optional[str] = None,
) -> str:
    """Compose a self-contained PR body. No HTTP calls — pure formatting.

    `sandbox_summary`: {"total": N, "passed": M, "failed": K, "skipped": J,
                         "customer_pytest_total": X, "customer_pytest_passed": Y}
    `aegis_summary`: vuln_summary_json from OnboardingRequestModel
                     (counts by severity).
    """
    import difflib

    aegis_lines = []
    sev_counts = {k: v for k, v in (aegis_summary or {}).items()
                  if k in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO") and v}
    if sev_counts:
        aegis_lines.append("| Severity | Count |\n| --- | --- |")
        for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
            n = sev_counts.get(sev, 0)
            if n:
                aegis_lines.append(f"| {sev} | {n} |")
    else:
        aegis_lines.append("_No vulnerabilities flagged by AEGIS._")

    s = sandbox_summary or {}
    sandbox_lines = [
        f"- ACP probes: **{s.get('passed', 0)} passed**, "
        f"{s.get('failed', 0)} failed, {s.get('skipped', 0)} skipped "
        f"(of {s.get('total', 0)} total)",
    ]
    if s.get("customer_pytest_total", 0):
        sandbox_lines.append(
            f"- Your pytest suite: **{s.get('customer_pytest_passed', 0)} passed**, "
            f"{s.get('customer_pytest_failed', 0)} failed "
            f"(of {s.get('customer_pytest_total', 0)} total)"
        )
    else:
        sandbox_lines.append("- Your pytest suite: not discovered (no `acp_sandbox.yaml`, "
                             "`pytest.ini`, or `tests/` dir found)")

    if previous_governance_config_yaml:
        gc_diff = "\n".join(difflib.unified_diff(
            previous_governance_config_yaml.splitlines(),
            governance_config_yaml.splitlines(),
            fromfile="governance_config (previous)",
            tofile="governance_config (CIO-approved)",
            lineterm="",
        ))
        gc_block = f"```diff\n{gc_diff}\n```" if gc_diff else \
                   f"```yaml\n{governance_config_yaml}\n```"
    else:
        gc_block = f"```yaml\n{governance_config_yaml}\n```"

    backlink = (
        f"{dashboard_url.rstrip('/')}/onboarding/{onboarding_request_id}"
        if dashboard_url else f"/onboarding/{onboarding_request_id}"
    )

    return f"""## ACP governance integration — {agent_name} (`{agent_code}`)

This PR was opened automatically by the ACP onboarding pipeline after CIO
approval and a green sandbox-verification run. It injects a single
`from acp import govern` import and wraps your agent at the integration
points the ACP scanner detected.

**Business unit:** `{bu}`
**Onboarding request:** [`{onboarding_request_id}`]({backlink})

### AEGIS vulnerability scan
{chr(10).join(aegis_lines)}

### Sandbox verification (ran against this branch in an isolated container)
{chr(10).join(sandbox_lines)}

All probes/tests passed before this PR was opened. Failures would have
left this PR unopened with the diff retained for retry.

### Governance configuration baked into `govern()`
{gc_block}

### What changed in your code
- `from acp import govern` import added at the top of files containing
  detected integration points.
- Each detected integration point wrapped with `govern(...)` carrying the
  policy above.
- `acp-sdk` added to your dependency manifest (`requirements.txt` or
  `pyproject.toml`).
- A `.env.acp` template added with environment-variable defaults you can
  copy to `.env` for local development.

### Next steps
1. Review the diff. Re-run your CI; nothing else needs to change.
2. Merge when ready. The agent flips to `ACTIVE` in the dashboard the
   moment this PR is merged and your CI redeploys.
3. Once heartbeats arrive, governance rolls live; you can adjust the
   policy from the dashboard at the link above without code changes.

---
*Generated by ACP Governance Platform (sandbox-verify-then-PR pipeline v60)*
"""
