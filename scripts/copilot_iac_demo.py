"""Copilot Studio IaC generator demo — admin-API CLI emitter.

Companion to ``scripts/copilot_studio_demo.py`` (which exercises the
runtime governance path via the FastAPI webhook). This script
exercises the **deploy-time** path: take a configured
``CopilotStudioAdapter`` and emit a ready-to-run Python CLI that
calls the Power Platform admin REST APIs in sequence.

Run::

    # Print the CLI to stdout
    python scripts/copilot_iac_demo.py

    # Write to disk for the customer to execute
    python scripts/copilot_iac_demo.py --output-dir ./infrastructure

    # Then on the customer's machine:
    cd infrastructure
    export POWER_PLATFORM_ADMIN_TOKEN="<bearer token>"
    pip install requests
    python acp_copilot_admin.py --bot-id <bot> --environment-id <env>

Power Platform doesn't have a canonical IaC story like AWS or
Databricks — Microsoft's recommended deployment path is admin REST
APIs. The generated CLI is a self-contained Python file (no
acp-sdk runtime dependency) the customer audits and runs once.

For runtime validation companion, see
``scripts/copilot_studio_demo.py`` + ``copilot_studio_simulator.py``.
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
    AutonomyConfig, AutonomyTier, ComplianceConfig, DataClassification,
    LoopGuardConfig, RiskRating, SecurityConfig, TenantConfig,
)
from acp.adapters.copilot_studio import CopilotStudioAdapter  # noqa: E402
from acp.iac.copilot import generate_admin_cli  # noqa: E402

logger = logging.getLogger("copilot_iac_demo")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="support-copilot")
    ap.add_argument("--bu", default="customer-service")
    ap.add_argument("--max-iterations", type=int, default=15)
    ap.add_argument("--output-dir", type=Path, default=None,
                    help="Write acp_copilot_admin.py to this directory "
                         "instead of stdout")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    # Build a guard + adapter that match the runtime demo
    guard = ACPGuard(ACPConfig(
        agent_name=args.name,
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        loop_guard=LoopGuardConfig(max_iterations=args.max_iterations),
        tenant=TenantConfig(business_unit=args.bu),
        security=SecurityConfig(data_classification=DataClassification.CONFIDENTIAL),
        compliance=ComplianceConfig(retention_days=90),
        risk_rating=RiskRating.HIGH,
    ))
    adapter = CopilotStudioAdapter(guard)

    cli_src = generate_admin_cli(adapter)

    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        cli_path = args.output_dir / "acp_copilot_admin.py"
        cli_path.write_text(cli_src, encoding="utf-8")
        print(f"[demo] Wrote admin CLI -> {cli_path}")
        print()
        print(f"Generated CLI: {len(cli_src):,} chars, "
              f"{len(cli_src.splitlines())} lines")
        print()
        print("To deploy (on the customer's machine):")
        print(f"  cd {args.output_dir}")
        print(f"  export POWER_PLATFORM_ADMIN_TOKEN='<bearer token>'")
        print(f"  pip install requests")
        print(f"  python acp_copilot_admin.py --bot-id <bot-id> --environment-id <env-id>")
        print()
        print("Or dry-run to preview without making API calls:")
        print(f"  python acp_copilot_admin.py --bot-id <bot-id> --dry-run")
        return 0

    print("=" * 70)
    print("=== Generated Copilot Studio admin CLI (acp_copilot_admin.py) ===")
    print("=" * 70)
    print(cli_src)
    print()
    print(f"[demo] {len(cli_src):,} chars / {len(cli_src.splitlines())} lines.")
    print(f"[demo] Use --output-dir to write to a file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
