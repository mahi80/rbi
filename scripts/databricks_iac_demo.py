"""Databricks IaC generator demo — Asset Bundles + Terraform output.

Companion to ``scripts/databricks_mosaic_demo.py`` (which exercises
the runtime governance path). This script exercises the
**deploy-time** path: take a configured ``DatabricksAdapter`` and
emit ready-to-apply IaC artifacts.

Run::

    # Print both formats to stdout
    python scripts/databricks_iac_demo.py

    # Write to disk for `databricks bundle deploy` / `terraform apply`
    python scripts/databricks_iac_demo.py --output-dir ./infrastructure

    # Different bundle name + target
    python scripts/databricks_iac_demo.py --bundle-name my_acp_bundle --target prod

The generated files:

  * ``databricks.yml``  -> ``databricks bundle deploy --target dev``
  * ``acp.tf``          -> ``terraform init && terraform apply``

Both apply to the same Databricks workspace and produce equivalent
deployments. The customer picks based on their existing IaC tooling.

For the validation companion (running 35 predict calls + log_model
interception), see ``scripts/databricks_mosaic_demo.py``.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_PATH = REPO_ROOT / "acp-sdk"
sys.path.insert(0, str(SDK_PATH))

from acp import ACPConfig, ACPGuard  # noqa: E402
from acp.config import (  # noqa: E402
    AutonomyConfig, AutonomyTier, CostConfig, LoopGuardConfig, TenantConfig,
)
from acp.adapters.databricks import DatabricksAdapter  # noqa: E402
from acp.iac.databricks import (  # noqa: E402
    generate_asset_bundle,
    generate_terraform,
    to_yaml_string,
)

logger = logging.getLogger("databricks_iac_demo")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="procurement-agent")
    ap.add_argument("--bu", default="procurement")
    ap.add_argument("--budget", type=float, default=2.0)
    ap.add_argument("--max-iterations", type=int, default=15)
    ap.add_argument("--bundle-name", default=None,
                    help="Override the Asset Bundle name (default: acp_<bu>_<agent>)")
    ap.add_argument("--target", default="dev", choices=["dev", "staging", "prod"],
                    help="Asset Bundle target (development environment)")
    ap.add_argument("--output-dir", type=Path, default=None,
                    help="Write databricks.yml + acp.tf to this directory "
                         "instead of stdout")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    # ── Build a guard + adapter that match the runtime demo ──────
    guard = ACPGuard(ACPConfig(
        agent_name=args.name,
        loop_guard=LoopGuardConfig(max_iterations=args.max_iterations),
        cost=CostConfig(budget_per_task_usd=args.budget),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        tenant=TenantConfig(business_unit=args.bu),
    ))
    adapter = DatabricksAdapter(guard)

    # ── Generate both formats ────────────────────────────────────
    bundle = generate_asset_bundle(adapter, bundle_name=args.bundle_name, target=args.target)
    bundle_yaml = to_yaml_string(bundle)
    terraform = generate_terraform(adapter)

    # ── Output: stdout or files ──────────────────────────────────
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        bundle_path = args.output_dir / "databricks.yml"
        tf_path = args.output_dir / "acp.tf"
        bundle_path.write_text(bundle_yaml, encoding="utf-8")
        tf_path.write_text(terraform, encoding="utf-8")
        print(f"[demo] Wrote Asset Bundle -> {bundle_path}")
        print(f"[demo] Wrote Terraform   -> {tf_path}")
        print()
        print("Apply via either:")
        print(f"  databricks bundle deploy --target {args.target}    # Asset Bundles")
        print(f"  cd {args.output_dir} && terraform init && terraform apply  # Terraform")
        return 0

    print("=" * 70)
    print("=== Asset Bundle (databricks.yml) ===")
    print("=" * 70)
    print(bundle_yaml)
    print()
    print("=" * 70)
    print("=== Terraform (acp.tf) ===")
    print("=" * 70)
    print(terraform)
    print()
    print("[demo] Both formats generated. Use --output-dir to write to files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
