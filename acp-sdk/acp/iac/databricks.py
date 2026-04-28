"""Databricks IaC generator — Asset Bundles + Terraform Provider HCL.

Translates the JSON config dicts returned by ``DatabricksAdapter``
methods into two ready-to-apply IaC formats:

  * **Asset Bundles** (``databricks.yml``) — the canonical Databricks
    IaC format. Apply via ``databricks bundle deploy``.
  * **Terraform** (HCL) — for shops standardised on Terraform across
    AWS + Databricks. Uses the `databricks` Terraform provider.
    Apply via ``terraform init && terraform apply``.

Both generators consume the same adapter and produce equivalent
deployments — the customer picks based on their existing IaC tool.

The library API returns native Python types (dict for Asset Bundles,
str for Terraform) so callers can dump in whatever style they want.
We avoid a hard PyYAML dependency by leveraging the fact that JSON
is a strict subset of YAML — ``json.dumps(bundle, indent=2)`` is
valid YAML for the bundle structures we generate. Customers wanting
prettier YAML can pipe through ``yq`` or install PyYAML themselves.
"""

from __future__ import annotations

import json
from typing import Any

from ..adapters.databricks import DatabricksAdapter


# ── Helpers ────────────────────────────────────────────────────────────


def to_yaml_string(d: dict[str, Any]) -> str:
    """Serialize a dict to a YAML-compatible string.

    Leverages JSON-is-valid-YAML for the structures Asset Bundles
    use (no anchors, no tags, no multi-doc). The output is valid
    input to ``databricks bundle deploy`` and to PyYAML's
    ``safe_load``.

    For human-friendly YAML (no quotes around bare strings, comments,
    block scalars), install PyYAML and call
    ``yaml.safe_dump(d, default_flow_style=False)`` — the dict shape
    is identical.
    """
    return json.dumps(d, indent=2, ensure_ascii=False)


def _terraform_string(value: Any) -> str:
    """Render a Python value as a Terraform HCL literal.

    Strings → double-quoted, escaped.
    Bools → lowercase ``true``/``false`` (HCL, not Python).
    Lists → ``[...]``.
    Dicts → ``{ key = value ... }``.
    None → ``null``.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        # Escape backslashes and double quotes
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, list):
        items = ", ".join(_terraform_string(v) for v in value)
        return f"[{items}]"
    if isinstance(value, dict):
        # HCL block syntax: { key = value, ... }
        body = ", ".join(
            f"{_terraform_key(k)} = {_terraform_string(v)}"
            for k, v in value.items()
        )
        return f"{{ {body} }}"
    # Fallback — coerce to string
    return _terraform_string(str(value))


def _terraform_key(key: str) -> str:
    """Render a dict key as an HCL attribute name.

    HCL attribute names must match ``[a-zA-Z_][a-zA-Z0-9_-]*``. Any
    key with characters outside that set gets quoted.
    """
    if not key:
        return '""'
    if key[0].isdigit() or any(c in key for c in " .:/"):
        return f'"{key}"'
    return key


def _safe_resource_name(s: str) -> str:
    """Make a string safe to use as a Terraform / Asset Bundle
    resource identifier: lowercase, alphanumeric + underscore."""
    return "".join(
        c if c.isalnum() or c == "_" else "_"
        for c in s.lower()
    )


# ── Asset Bundle generator ─────────────────────────────────────────────


def generate_asset_bundle(
    adapter: DatabricksAdapter,
    *,
    bundle_name: str | None = None,
    target: str = "dev",
) -> dict[str, Any]:
    """Generate a Databricks Asset Bundle config from an adapter.

    Returns a dict matching the Databricks Asset Bundle schema
    (https://docs.databricks.com/aws/en/dev-tools/bundles/settings).
    Dump via :func:`to_yaml_string` to produce a ``databricks.yml``
    that's ready for ``databricks bundle deploy``.

    Args:
        adapter: The configured DatabricksAdapter (with its ACPGuard).
        bundle_name: Override the bundle name. Defaults to
            ``acp_<bu>_<agent>``.
        target: The bundle target (deployment environment) to emit.
            Default ``"dev"``; use ``"prod"`` for production.

    Returns:
        Dict ready to dump as YAML / consume by Databricks CLI.

    Example::

        from acp.iac.databricks import generate_asset_bundle, to_yaml_string

        bundle = generate_asset_bundle(adapter)
        with open("databricks.yml", "w") as f:
            f.write(to_yaml_string(bundle))
    """
    cfg = adapter.guard.config
    serving = adapter.get_serving_endpoint_config()
    uc = adapter.get_unity_catalog_config()

    bundle = bundle_name or _safe_resource_name(f"acp_{cfg.tenant.business_unit}_{cfg.agent_name}")

    # ── Bundle-level structure ────────────────────────────────────
    out: dict[str, Any] = {
        "bundle": {
            "name": bundle,
            "uuid": "",  # databricks bundle generates one on first deploy
        },
        "variables": {
            "service_principal": {
                "description": "Service principal that owns ACP catalog + schemas",
                "default": uc["grants"][0]["principal"] if uc.get("grants") else f"acp_{cfg.tenant.business_unit}_service_principal",
            },
        },
        "resources": {
            "schemas": {},
            "model_serving_endpoints": {},
        },
        "targets": {
            target: {
                "default": True,
                "mode": "development" if target != "prod" else "production",
            },
        },
    }

    # ── UC catalog + schemas → Asset Bundle resources.schemas ─────
    catalog = uc.get("catalog", f"acp_{cfg.tenant.business_unit}")
    for schema_name, schema_meta in (uc.get("schemas") or {}).items():
        key = _safe_resource_name(schema_name)
        out["resources"]["schemas"][key] = {
            "catalog_name": catalog,
            "name": schema_name,
            "comment": schema_meta.get("description", f"ACP-managed schema for {schema_name}"),
            # owner is set via "${var.service_principal}" so the customer can
            # override at deploy time.
            "owner": "${var.service_principal}",
        }

    # ── Serving endpoint → resources.model_serving_endpoints ──────
    endpoint_key = _safe_resource_name(serving["name"])
    served = serving["config"]["served_entities"][0] if serving["config"].get("served_entities") else {}
    out["resources"]["model_serving_endpoints"][endpoint_key] = {
        "name": serving["name"],
        "config": {
            "served_entities": [
                {
                    "entity_name": served.get("entity_name", f"{catalog}.{cfg.agent_name}"),
                    "entity_version": served.get("entity_version", "1"),
                    "workload_size": served.get("workload_size", "Small"),
                    "scale_to_zero_enabled": served.get("scale_to_zero_enabled", True),
                }
            ],
            "auto_capture_config": serving["config"].get("auto_capture_config", {}),
        },
        "tags": serving.get("tags", []),
        "ai_gateway": serving.get("ai_gateway", {}),
    }

    return out


# ── Terraform generator ────────────────────────────────────────────────


def generate_terraform(
    adapter: DatabricksAdapter,
    *,
    provider_version: str = "~> 1.50",
) -> str:
    """Generate Terraform HCL using the Databricks provider.

    Returns a string containing a complete Terraform configuration:
      * ``terraform`` block declaring the ``databricks/databricks``
        provider (default constraint: ``~> 1.50``)
      * ``databricks_schema`` resources for each ACP schema
      * ``databricks_grant`` resources for each principal/privilege
        pair from the adapter's UC config
      * ``databricks_model_serving`` resource for the Mosaic AI
        endpoint (with AI Gateway guardrails inline)

    Apply via::

        terraform init
        terraform plan
        terraform apply

    The customer is responsible for providing ``DATABRICKS_HOST`` +
    ``DATABRICKS_TOKEN`` (or a workspace profile) — those are
    workspace-level credentials, not ACP-managed.
    """
    cfg = adapter.guard.config
    uc = adapter.get_unity_catalog_config()
    serving = adapter.get_serving_endpoint_config()

    catalog = uc.get("catalog", f"acp_{cfg.tenant.business_unit}")
    sp_default = (
        uc["grants"][0]["principal"]
        if uc.get("grants")
        else f"acp_{cfg.tenant.business_unit}_service_principal"
    )

    parts: list[str] = []

    # ── Terraform block ───────────────────────────────────────────
    parts.append(
        f'terraform {{\n'
        f'  required_providers {{\n'
        f'    databricks = {{\n'
        f'      source  = "databricks/databricks"\n'
        f'      version = "{provider_version}"\n'
        f'    }}\n'
        f'  }}\n'
        f'}}\n'
    )

    # ── Variables ─────────────────────────────────────────────────
    parts.append(
        f'variable "service_principal" {{\n'
        f'  description = "Service principal that owns ACP catalog + schemas"\n'
        f'  type        = string\n'
        f'  default     = "{sp_default}"\n'
        f'}}\n'
    )

    # ── Schemas ───────────────────────────────────────────────────
    for schema_name, schema_meta in (uc.get("schemas") or {}).items():
        key = _safe_resource_name(schema_name)
        comment = schema_meta.get("description", f"ACP-managed {schema_name}")
        parts.append(
            f'resource "databricks_schema" "{key}" {{\n'
            f'  catalog_name = "{catalog}"\n'
            f'  name         = "{schema_name}"\n'
            f'  comment      = "{comment}"\n'
            f'  owner        = var.service_principal\n'
            f'}}\n'
        )

    # ── Grants ────────────────────────────────────────────────────
    for i, grant in enumerate(uc.get("grants") or []):
        principal = grant.get("principal", "")
        privileges = grant.get("privileges", [])
        if not principal or not privileges:
            continue
        privs_hcl = "[" + ", ".join(f'"{p}"' for p in privileges) + "]"
        # Grant scoped to catalog (the most common ACP shape).
        parts.append(
            f'resource "databricks_grant" "grant_{i}" {{\n'
            f'  catalog    = "{catalog}"\n'
            f'  principal  = "{principal}"\n'
            f'  privileges = {privs_hcl}\n'
            f'}}\n'
        )

    # ── Model Serving endpoint ────────────────────────────────────
    served = serving["config"]["served_entities"][0] if serving["config"].get("served_entities") else {}
    auto_capture = serving["config"].get("auto_capture_config", {})
    ai_gateway = serving.get("ai_gateway", {})
    tags = serving.get("tags", [])

    endpoint_key = _safe_resource_name(serving["name"])
    served_entity_block = (
        f'    served_entities {{\n'
        f'      entity_name           = "{served.get("entity_name", f"{catalog}.{cfg.agent_name}")}"\n'
        f'      entity_version        = "{served.get("entity_version", "1")}"\n'
        f'      workload_size         = "{served.get("workload_size", "Small")}"\n'
        f'      scale_to_zero_enabled = {_terraform_string(served.get("scale_to_zero_enabled", True))}\n'
        f'    }}\n'
    )

    auto_capture_block = ""
    if auto_capture:
        auto_capture_block = (
            f'    auto_capture_config {{\n'
            f'      catalog_name      = "{auto_capture.get("catalog_name", catalog)}"\n'
            f'      schema_name       = "{auto_capture.get("schema_name", "inference_logs")}"\n'
            f'      table_name_prefix = "{auto_capture.get("table_name_prefix", cfg.agent_name)}"\n'
            f'      enabled           = {_terraform_string(auto_capture.get("enabled", True))}\n'
            f'    }}\n'
        )

    tags_block = ""
    for t in tags:
        tags_block += (
            f'  tags {{\n'
            f'    key   = "{t.get("key", "")}"\n'
            f'    value = "{t.get("value", "")}"\n'
            f'  }}\n'
        )

    ai_gateway_block = ""
    if ai_gateway:
        # AI Gateway is a nested block — emit only the guardrails
        # subset we know about. The Databricks provider supports
        # input + output safety, PII behaviour, and invalid_keywords.
        guardrails = ai_gateway.get("guardrails", {})
        ai_gw_lines = ['  ai_gateway {']
        if guardrails:
            ai_gw_lines.append('    guardrails {')
            for direction in ("input", "output"):
                section = guardrails.get(direction, {})
                if section:
                    ai_gw_lines.append(f'      {direction} {{')
                    if "safety" in section:
                        ai_gw_lines.append(f'        safety = {_terraform_string(section["safety"])}')
                    pii = section.get("pii", {})
                    if pii:
                        ai_gw_lines.append(f'        pii {{ behavior = "{pii.get("behavior", "BLOCK")}" }}')
                    invalid_kw = section.get("invalid_keywords")
                    if invalid_kw:
                        kw_hcl = "[" + ", ".join(f'"{k}"' for k in invalid_kw) + "]"
                        ai_gw_lines.append(f'        invalid_keywords = {kw_hcl}')
                    ai_gw_lines.append('      }')
            ai_gw_lines.append('    }')
        ai_gw_lines.append('  }')
        ai_gateway_block = "\n".join(ai_gw_lines) + "\n"

    parts.append(
        f'resource "databricks_model_serving" "{endpoint_key}" {{\n'
        f'  name = "{serving["name"]}"\n'
        f'\n'
        f'  config {{\n'
        f'{served_entity_block}'
        f'{auto_capture_block}'
        f'  }}\n'
        f'\n'
        f'{tags_block}'
        f'{ai_gateway_block}'
        f'}}\n'
    )

    return "\n".join(parts)
