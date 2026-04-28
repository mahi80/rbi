"""Bedrock AgentCore IaC generator demo — all 3 output formats.

Companion to ``scripts/bedrock_agentcore_demo.py`` (which exercises
the runtime governance path). This script exercises the
**deploy-time** path: take a configured ``BedrockAgentCoreAdapter``
and emit ready-to-apply IaC for the customer's chosen tool.

Run::

    # Print all three formats to stdout
    python scripts/bedrock_iac_demo.py

    # Write all three to disk
    python scripts/bedrock_iac_demo.py --output-dir ./infrastructure

    # Pick one format
    python scripts/bedrock_iac_demo.py --format cloudformation --output-dir ./infra
    python scripts/bedrock_iac_demo.py --format cdk --output-dir ./infra
    python scripts/bedrock_iac_demo.py --format terraform --output-dir ./infra

The generated files:

  * ``acp.cfn.json``  -> ``aws cloudformation deploy``
  * ``acp_stack.py``  -> drop into your CDK project, ``cdk deploy``
  * ``acp.tf``        -> ``terraform init && terraform apply``

All three apply to the same AWS account and produce equivalent
deployments (IAM role + SNS topic + 2 subscriptions + 3 alarms).
The customer picks based on their existing IaC tooling.

For the runtime validation companion, see
``scripts/bedrock_agentcore_demo.py``.
"""
from __future__ import annotations

import argparse
import json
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
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter  # noqa: E402
from acp.iac.bedrock import (  # noqa: E402
    generate_cloudformation,
    generate_cdk_python,
    generate_terraform,
)
from acp.iac.databricks import to_yaml_string  # noqa: E402

logger = logging.getLogger("bedrock_iac_demo")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="procurement-agent")
    ap.add_argument("--bu", default="procurement")
    ap.add_argument("--budget", type=float, default=2.0)
    ap.add_argument("--max-iterations", type=int, default=15)
    ap.add_argument("--format", choices=["all", "cloudformation", "cdk", "terraform"],
                    default="all",
                    help="Which format(s) to emit. Default: all three")
    ap.add_argument("--output-dir", type=Path, default=None,
                    help="Write to this directory instead of stdout")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    # Build a guard + adapter that match the runtime demo
    guard = ACPGuard(ACPConfig(
        agent_name=args.name,
        loop_guard=LoopGuardConfig(max_iterations=args.max_iterations),
        cost=CostConfig(budget_per_task_usd=args.budget),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        tenant=TenantConfig(business_unit=args.bu),
    ))
    adapter = BedrockAgentCoreAdapter(guard)

    # Generate selected format(s)
    outputs: dict[str, tuple[str, str]] = {}
    if args.format in ("all", "cloudformation"):
        cfn = generate_cloudformation(adapter)
        outputs["cloudformation"] = ("acp.cfn.json", json.dumps(cfn, indent=2))
    if args.format in ("all", "cdk"):
        outputs["cdk"] = ("acp_stack.py", generate_cdk_python(adapter))
    if args.format in ("all", "terraform"):
        outputs["terraform"] = ("acp.tf", generate_terraform(adapter))

    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for fmt, (filename, content) in outputs.items():
            path = args.output_dir / filename
            path.write_text(content, encoding="utf-8")
            print(f"[demo] Wrote {fmt:14s} -> {path}")
        print()
        print("Apply via:")
        if "cloudformation" in outputs:
            print(f"  aws cloudformation deploy --template-file {args.output_dir}/acp.cfn.json \\")
            print(f"      --stack-name acp-{args.bu}-{args.name} \\")
            print(f"      --capabilities CAPABILITY_NAMED_IAM")
        if "cdk" in outputs:
            print(f"  # CDK: copy {args.output_dir}/acp_stack.py into your CDK project's stacks/ directory")
            print(f"  cdk deploy AcpProcurementProcurementAgentStack")
        if "terraform" in outputs:
            print(f"  cd {args.output_dir} && terraform init && terraform apply")
        return 0

    # Stdout mode
    for fmt, (filename, content) in outputs.items():
        print("=" * 70)
        print(f"=== {fmt.upper()} ({filename}) ===")
        print("=" * 70)
        print(content)
        print()
    print("[demo] Use --output-dir to write to files. --format <fmt> for one only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
