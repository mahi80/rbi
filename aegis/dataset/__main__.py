"""CLI — ``python -m aegis.dataset export|verify|stats``.

Examples::

    # offline: eval corpora (held-out test) + local audit log + advisory text
    python -m aegis.dataset export --out datasets/aegis-triage-v1 --local-audit aegis/_audit_log.jsonl

    # with the dashboard (ACP_DASHBOARD_URL / ACP_API_KEY): + persisted chains with analyst decisions
    #                                                        + meta-agent proposals
    python -m aegis.dataset export --out datasets/aegis-triage-v1 --dashboard --since 2026-10-01T00:00:00Z

    python -m aegis.dataset verify datasets/aegis-triage-v1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from .export import BuildOptions, DatasetBuilder, verify_dataset
from .scrub import scrubber_from_env
from .sources import (
    attack_profile_records, dashboard_records, env_dashboard, eval_records, local_audit_records, proposal_records,
)


def _bool_env(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def cmd_export(args: argparse.Namespace) -> int:
    scrubber = scrubber_from_env(scrub_ips=args.scrub_ips or _bool_env("AEGIS_DATASET_SCRUB_IPS", False))
    sources: list[str] = []
    builder = DatasetBuilder(args.out, BuildOptions(
        name=args.name or Path(args.out).name, val_pct=args.val_pct, include_weak=args.include_weak,
        include_disputed=args.include_disputed, eval_split=args.eval_split, scrub_ips=scrubber.scrub_ips,
        salted=scrubber.salted, notes=args.notes or "",
    ))

    if not args.no_eval:
        from aegis.eval.run import _build_orchestrator
        with tempfile.TemporaryDirectory() as td:
            orch = _build_orchestrator(Path(td) / "audit.jsonl")
            recs = eval_records(orch, scrubber, split=args.eval_split)
        builder.add(recs)
        sources.append(f"eval ({len(recs)})")
        print(f"  eval corpora: {len(recs)} records → split={args.eval_split}")

    for p in args.local_audit or []:
        recs = local_audit_records(p, scrubber)
        builder.add(recs)
        sources.append(f"local_audit:{p} ({len(recs)})")
        print(f"  local audit {p}: {len(recs)} records")

    url, key = env_dashboard()
    if args.dashboard:
        if not url:
            print("  --dashboard needs ACP_DASHBOARD_URL (and ACP_API_KEY)", file=sys.stderr)
            return 2
        recs = dashboard_records(url, key, scrubber, since=args.since)
        builder.add(recs)
        sources.append(f"dashboard_chains ({len(recs)})")
        print(f"  dashboard chains: {len(recs)} records "
              f"({sum(1 for r in recs if r.label['source'].startswith('human'))} with analyst decisions)")
        precs = proposal_records(url, key, scrubber)
        builder.add(precs)
        sources.append(f"dashboard_proposals ({len(precs)})")
        print(f"  dashboard proposals: {len(precs)} records")

    if not args.no_profiles:
        profs = attack_profile_records(dashboard_url=url if args.dashboard else None, api_key=key)
        builder.add(profs)
        sources.append(f"attack_profiles ({len(profs)})")
        print(f"  attack profiles: {len(profs)} text records")

    builder.opt.sources = sources
    manifest = builder.build()
    c = manifest["counts"]
    print(f"\n  wrote {args.out}: {c['records']} records, {c['sft_triage_rows']} SFT triage rows "
          f"{c['sft_by_split']}, {c['sft_proposal_rows']} proposal rows, {c['attack_profiles']} profiles")
    print(f"  label sources: {c['by_label_source']}")
    print(f"  integrity: {manifest['integrity']}")
    ok, problems = verify_dataset(args.out)
    print(f"  verify: {'OK' if ok else 'FAILED'}" + ("" if ok else " — " + "; ".join(problems)))
    return 0 if ok else 1


def cmd_verify(args: argparse.Namespace) -> int:
    ok, problems = verify_dataset(args.dir)
    print(f"{args.dir}: {'OK' if ok else 'FAILED'}")
    for p in problems:
        print(f"  - {p}")
    return 0 if ok else 1


def cmd_stats(args: argparse.Namespace) -> int:
    m = json.loads((Path(args.dir) / "manifest.json").read_text(encoding="utf-8"))
    print(json.dumps(m["counts"], indent=2, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aegis.dataset", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    ex = sub.add_parser("export", help="build a dataset directory")
    ex.add_argument("--out", required=True, help="output directory (created)")
    ex.add_argument("--name", default="", help="dataset name (default: directory name)")
    ex.add_argument("--no-eval", action="store_true", help="skip the eval corpora")
    ex.add_argument("--eval-split", default="test", choices=("test", "val", "train"),
                    help="where eval records go (default test = held out)")
    ex.add_argument("--local-audit", action="append", help="AuditLog JSONL path (repeatable)")
    ex.add_argument("--dashboard", action="store_true", help="pull chains + decisions + proposals from ACP_DASHBOARD_URL")
    ex.add_argument("--since", default=None, help="ISO timestamp; only dashboard chains created after it")
    ex.add_argument("--no-profiles", action="store_true", help="skip advisory / scenario / technique text")
    ex.add_argument("--val-pct", type=int, default=10, help="validation share of non-eval records (default 10)")
    ex.add_argument("--include-weak", action="store_true", help="put model-labelled (unchecked) rows in sft/triage.jsonl")
    ex.add_argument("--include-disputed", action="store_true", help="put human_disputed rows in sft/triage.jsonl")
    ex.add_argument("--scrub-ips", action="store_true", help="also pseudonymise public IPv4 addresses")
    ex.add_argument("--notes", default="", help="free text recorded in the manifest")
    ex.set_defaults(fn=cmd_export)

    ve = sub.add_parser("verify", help="re-hash a dataset directory and check the split invariant")
    ve.add_argument("dir")
    ve.set_defaults(fn=cmd_verify)

    st = sub.add_parser("stats", help="print the manifest counts")
    st.add_argument("dir")
    st.set_defaults(fn=cmd_stats)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
