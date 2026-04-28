"""Tests for the Copilot Studio IaC generator (v0.7.1).

Power Platform doesn't have a canonical IaC story like AWS or
Databricks — Microsoft's recommended deploy path is admin REST APIs.
The generator emits a self-contained Python CLI script that POSTs the
four ACP governance configs (governance topic, escalation topic, DLP
policy, environment, approval flow) to the relevant Power Platform /
Copilot Studio admin endpoints in order.

Test strategy:
  * The generated CLI source must be syntactically valid Python — we
    parse it with ``ast.parse``. A syntax error would only surface
    when the customer runs the file, which is a terrible UX.
  * Spot-check structural tokens: imports, the 5 embedded config
    constants, the 5 deploy-step functions, the auth fallback chain,
    the dry-run path.
  * Round-trip the embedded JSON literals through ``ast.literal_eval``
    to lock the contract that we never embed JSON ``true``/``false``/
    ``null`` (which would NameError on import).
  * Endpoint override map propagates correctly.
"""
from __future__ import annotations

import ast

import pytest

from acp import (
    ACPConfig,
    ACPGuard,
    AutonomyConfig,
    AutonomyTier,
    ComplianceConfig,
    DataClassification,
    LoopGuardConfig,
    RiskRating,
    SecurityConfig,
    TenantConfig,
)
from acp.adapters.copilot_studio import CopilotStudioAdapter
from acp.iac.copilot import generate_admin_cli


def _make(**overrides):
    defaults = dict(
        agent_name="support-copilot",
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        loop_guard=LoopGuardConfig(max_iterations=15),
        tenant=TenantConfig(business_unit="customer-service"),
        security=SecurityConfig(data_classification=DataClassification.CONFIDENTIAL),
        compliance=ComplianceConfig(retention_days=90),
        risk_rating=RiskRating.HIGH,
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    return CopilotStudioAdapter(guard)


# ── 1. Syntactic validity ─────────────────────────────────────────────


def test_generated_cli_is_syntactically_valid_python():
    """The generated CLI must parse via ``ast.parse``. If it doesn't,
    the customer's first run produces a SyntaxError before any
    governance config reaches Power Platform — which would make ACP
    look broken even though the configs are fine."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    try:
        ast.parse(src)
    except SyntaxError as e:
        pytest.fail(
            f"Generated CLI has SyntaxError at line {e.lineno}: {e.msg}\n"
            f"  {src.splitlines()[e.lineno - 1] if e.lineno else ''}"
        )


def test_generated_cli_does_not_embed_json_keywords():
    """JSON's ``true``/``false``/``null`` are NOT valid Python. The
    generator must use ``pprint.pformat`` (which emits ``True``/
    ``False``/``None``), not ``json.dumps``. Locks the v0.7.1
    fix where the bug was caught during smoke."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    # Slice out the embedded constant blocks (they live between the
    # config-name assignments). Look for bare ``true``/``false``/
    # ``null`` (with surrounding whitespace, to avoid false-matching
    # inside docstrings or URL params).
    lines_with_json_kw = [
        (i, line) for i, line in enumerate(src.splitlines(), 1)
        if any(
            tok in line.split("#", 1)[0]  # ignore comments
            for tok in (": true,", ": true\n", ": false,", ": false\n", ": null,", ": null\n")
        )
    ]
    assert not lines_with_json_kw, (
        f"Found JSON-keyword tokens in generated CLI: {lines_with_json_kw[:3]}"
    )


# ── 2. Structural tokens ──────────────────────────────────────────────


def test_generated_cli_has_required_imports():
    """The generated CLI runs standalone — no acp-sdk dependency. It
    only needs argparse, json, logging, os, sys, and requests. The
    auth path optionally imports azure.identity. Verify all those
    are at the top."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    for required in ("import argparse", "import json", "import os", "import requests"):
        assert required in src, f"missing required import: {required!r}"


def test_generated_cli_embeds_all_five_configs():
    """Each ACP config from the adapter must appear as a Python
    constant: GOVERNANCE_TOPIC, ESCALATION_TOPIC, DLP_POLICY,
    APPROVAL_FLOW, ENVIRONMENT_CONFIG. Without these the deploy-step
    functions have nothing to POST."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    for const in (
        "GOVERNANCE_TOPIC = ",
        "ESCALATION_TOPIC = ",
        "DLP_POLICY = ",
        "APPROVAL_FLOW = ",
        "ENVIRONMENT_CONFIG = ",
        "DEFAULT_ENDPOINTS = ",
    ):
        assert const in src, f"missing embedded constant: {const!r}"


def test_generated_cli_emits_five_deploy_steps():
    """The CLI's main() must orchestrate 5 admin operations:
    provision_environment, apply_dlp_policy, import_topic (×2),
    deploy_approval_flow."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    for fn_def in (
        "def provision_environment(",
        "def apply_dlp_policy(",
        "def import_topic(",
        "def deploy_approval_flow(",
    ):
        assert fn_def in src, f"missing function definition: {fn_def!r}"


def test_generated_cli_has_auth_fallback_chain():
    """Authentication priority: POWER_PLATFORM_ADMIN_TOKEN env var ->
    DefaultAzureCredential -> hard error. Verify all three branches
    are present so a customer with one of those auth paths Just Works."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    assert "POWER_PLATFORM_ADMIN_TOKEN" in src
    assert "DefaultAzureCredential" in src
    # Hard-error branch — sys.exit on missing creds
    assert "No POWER_PLATFORM_ADMIN_TOKEN env var set" in src


def test_generated_cli_supports_dry_run():
    """Without --dry-run the CLI requires a real admin token. The
    --dry-run flag must let the customer preview the plan with no
    HTTP calls — useful for security review before the real run."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    assert "--dry-run" in src
    assert "[DRY-RUN]" in src


# ── 3. Round-trip the embedded JSON ───────────────────────────────────


def test_embedded_governance_topic_round_trips():
    """The embedded GOVERNANCE_TOPIC must round-trip exactly through
    ast.literal_eval — same dict shape the adapter produces. If the
    pprint embedding accidentally drops a key (e.g. silently truncates
    long values), the deployed governance topic would be wrong."""
    adapter = _make()
    src = generate_admin_cli(adapter)

    # Locate the GOVERNANCE_TOPIC = ... block (between assignment and the next blank-line ESCALATION_TOPIC)
    start = src.index("GOVERNANCE_TOPIC = ") + len("GOVERNANCE_TOPIC = ")
    end = src.index("\n\n\nESCALATION_TOPIC")
    embedded_src = src[start:end]
    parsed = ast.literal_eval(embedded_src)

    expected = adapter.generate_governance_topic()
    assert parsed == expected


def test_embedded_dlp_policy_round_trips():
    """Same round-trip test for the DLP policy block."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    start = src.index("DLP_POLICY = ") + len("DLP_POLICY = ")
    end = src.index("\n\n\nAPPROVAL_FLOW")
    embedded_src = src[start:end]
    parsed = ast.literal_eval(embedded_src)
    assert parsed == adapter.get_dlp_policy()


# ── 4. Endpoint override ──────────────────────────────────────────────


def test_endpoint_override_propagates_to_default_endpoints_constant():
    """Sovereign-cloud tenants (Gov/China/Germany) need different
    base URLs. The ``endpoints`` arg overrides the global-tenant
    defaults; the override must end up in the embedded
    DEFAULT_ENDPOINTS constant."""
    adapter = _make()
    src = generate_admin_cli(adapter, endpoints={
        "environment_create": "https://gov.api.bap.microsoft.us/providers/Microsoft.BusinessAppPlatform/environments?api-version=2020-10-01",
    })
    assert "https://gov.api.bap.microsoft.us" in src


def test_default_endpoint_keys_present():
    """Without overrides, the four canonical endpoint keys land in
    DEFAULT_ENDPOINTS so the CLI's --endpoint-* CLI flags have
    sensible defaults."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    for key in ("environment_create", "dlp_apply", "topic_import", "flow_deploy"):
        assert f"'{key}'" in src or f'"{key}"' in src


# ── 5. Cross-cutting sanity ───────────────────────────────────────────


def test_generator_does_not_import_requests_at_module_load():
    """The CLI generator (``acp.iac.copilot``) must NOT import
    ``requests`` itself — only the *generated* CLI does, at runtime
    on the customer's machine. Locks the SDK-stays-light contract."""
    import sys
    pre_modules = set(sys.modules)
    from acp.iac import copilot as _c  # noqa: F401
    new_modules = set(sys.modules) - pre_modules
    assert "requests" not in new_modules
    # The generator can use json/pprint (stdlib) but NOT requests/azure.identity
    assert not any(m.startswith("azure.") for m in new_modules)


def test_cli_references_admin_powerplatform_url_in_final_output():
    """After all 5 steps complete, the CLI prints a verification URL
    pointing to the Power Platform admin center for the deployed
    environment. Ensures the customer has a clickable confirmation."""
    adapter = _make()
    src = generate_admin_cli(adapter)
    assert "admin.powerplatform.microsoft.com/environments" in src
