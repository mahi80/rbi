"""End-to-end walking skeleton — full AEGIS architecture demo.

Phases:
  A. Stream sample alerts -> Orchestrator -> specialist -> Response agent
     (HITL gates printed; auto-safe actions executed)
  B. Vulnerability Discovery scan -> Patch pipeline
  C. Moving Target Defense step
  D. High-confidence chains -> CERT-In draft + FS-ISAC IOC push
  E. Audit log integrity verify

Run:
    pip install -r aegis/requirements.txt
    python -m aegis.main

ANTHROPIC_API_KEY (optional) switches LLMClient to real Claude;
otherwise the deterministic MockClient runs the demo offline.

RL training pipeline is separate:
    pip install -r aegis/requirements-rl.txt
    python -m aegis.rl.train --steps 50000
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Force UTF-8 stdout on Windows consoles that default to cp1252.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from aegis.agents.api_abuse.agent import APIAbuseAgent
from aegis.agents.auth.agent import AuthAgent
from aegis.agents.cloud_controlplane.agent import CloudControlPlaneAgent
from aegis.agents.dlp.agent import DLPAgent
from aegis.agents.email.agent import EmailAgent
from aegis.agents.mobile.agent import MobileAgent
from aegis.agents.transaction.agent import TransactionAgent
from aegis.agents.deception.honeytoken_monitor import HoneytokenMonitor
from aegis.agents.edr.agent import EDRAgent
from aegis.agents.orchestrator.agent import SOCOrchestrator
from aegis.agents.wireless.agent import WirelessAgent
from aegis.agents.patch.agent import PatchAgent
from aegis.agents.perimeter.agent import PerimeterAgent
from aegis.agents.response.agent import ResponseAgent
from aegis.agents.response.connectors import registry_from_env
from aegis.agents.response.receipts import receipt_log_from_env
from aegis.governance import govern_soc
from aegis.hitl import hitl_from_env
from aegis.persist import sink_from_env
from aegis.evolve import sync_from_env as sync_rules_from_env
from aegis.agents.orchestrator.swarm import swarm_from_env
from aegis.agents.shared.audit import AuditLog
from aegis.agents.shared.llm_client import get_client, get_voter_client
from aegis.agents.threat_intel.agent import ThreatIntelAgent
from aegis.agents.vuln_discovery.agent import VulnDiscoveryAgent
from aegis.healing.pipeline import SelfHealingPipeline
from aegis.infra.servicenow_writer import write_ticket
from aegis.infra.siem_source import iter_sample_alerts
from aegis.infra.slack_notifier import notify
from aegis.intel import certin, fs_isac
from aegis.mtd.policy import Asset, MTDController


def _section(title: str) -> None:
    print(f"\n\n{'#' * 76}\n# {title}\n{'#' * 76}")


def _alert_source():
    """Alert sources from env (roadmap 0.5).

    AEGIS_SOURCES=sample,splunk,sentinel,waf picks the consumers
    (aegis.ingest.sources_from_env); the legacy SPLUNK_URL switch still
    selects Splunk alone. Default: the in-memory sample stream.
    """
    if os.environ.get("AEGIS_SOURCES"):
        from aegis.ingest import sources_from_env
        sources = sources_from_env()
        print("  sources=" + ", ".join(name for name, _ in sources))
        return (alert for _, it in sources for alert in it)
    if os.environ.get("SPLUNK_URL"):
        from aegis.infra.splunk_source import SplunkConfig, SplunkConsumer
        cfg = SplunkConfig.from_env()
        consumer = SplunkConsumer(cfg)
        search = os.environ.get(
            "AEGIS_SPLUNK_SEARCH",
            'search index=aegis_security sourcetype=aegis:notable',
        )
        print(f"  source=splunk url={cfg.base_url} search={search!r}")
        return consumer.iter_alerts(search=search)
    print("  source=in-memory (set AEGIS_SOURCES=sample,sentinel,waf or SPLUNK_URL)")
    return iter_sample_alerts()


def _phase_alerts(orch, response):
    _section("Phase A — alert stream through orchestrator + response")
    chains = []
    for alert in _alert_source():
        chain = orch.handle(alert)
        write_ticket(chain)
        notify(chain)
        summary = response.execute(chain)
        print(
            f"  Response: executed={len(summary.executed)}  hitl_queued={len(summary.hitl_queue)}"
        )
        chains.append(chain)
    return chains


def _phase_vuln_patch():
    _section("Phase B — Vulnerability Discovery + Patch pipeline")
    vuln = VulnDiscoveryAgent(llm=get_client())
    patch = PatchAgent()
    scope = {
        "scan_id": "VULN-SCAN-DEMO",
        "dependency_manifest": {
            "litellm": "1.82.7",          # caught CVE
            "openssl": "1.1.1k",          # caught CVE
            "fastapi": "0.110.0",         # clean
        },
        "configs": [{
            "service": "core-api",
            "debug_endpoint_exposed": True,
            "tls_min_version": "TLS1.0",
            "iam_role_permissions": ["s3:Get*", "*:*"],
            "iam_role_name": "core-api-role",
        }],
        "code_paths": [{
            "path": "src/handlers/profile.py",
            "snippet": "user_id = request.args.get('user_id')\nreturn db.query(User, user_id)",
        }, {
            "path": "src/legacy/admin.py",
            "snippet": "api_key = \"ak_live_4F2X9Q8N\"",
        }],
        "supply_chain_events": [{
            "package": "shiny-new-thing",
            "publish_age_seconds": 240,
            "major_version_bump": True,
        }],
    }
    chain, findings = vuln.scan(scope)
    write_ticket(chain)
    print(f"\n  Vuln Discovery found {len(findings)} issues; running Patch pipeline...")
    for f in findings:
        plan = patch.run_pipeline(f, hitl_approver="soc-lead@bank")
        print(
            f"  PATCH {plan.finding_id}: stage={plan.stage} "
            f"({len(plan.history)} steps)  proposal={plan.proposal[:80]}..."
        )
    return chain


def _phase_mtd():
    _section("Phase C — Moving Target Defense step")
    mtd = MTDController()
    mtd.register(Asset(id="api-svc-1", kind="service",
                       current_coords={"ip": "10.1.2.30", "port": 8080}))
    mtd.register(Asset(id="cache-svc-1", kind="service",
                       current_coords={"ip": "10.1.2.45", "port": 6379}))
    mtd.register(Asset(id="decoy-admin", kind="decoy",
                       current_coords={"path": "/admin-internal-debug"}))
    mtd.register(Asset(id="pci-billing", kind="service",
                       current_coords={"ip": "10.9.9.10", "port": 8443},
                       in_compliance_scope=True))   # safety: never auto-rotate

    obs = {"recon_intensity": 0.7, "suspicious_alert_count_5min": 2,
           "days_since_last_rotation": 14, "current_load_pct": 35}
    actions = mtd.step(obs)
    print(f"  Observation: {obs}")
    print(f"  Approved {len(actions)} rotations:")
    for a in actions:
        print(f"    {a.asset_id} -> {a.new_coords}  ({a.reason})")
    print("  Note: pci-billing rotated by SAC -> blocked by compliance-scope safety constraint.")


def _phase_intel(chains):
    _section("Phase D — CERT-In + FS-ISAC sharing")
    high_conf = [c for c in chains if c.verdict == "malicious" and c.confidence >= 0.85]
    print(f"  {len(high_conf)} high-confidence chain(s) eligible for sharing")
    for chain in high_conf:
        certin.submit(chain)
    fs_isac.push(high_conf)


def _phase_audit(audit, audit_path):
    from aegis.agents.shared import observability as obs

    _section("Phase E — audit log + observability")
    integrity_ok = audit.verify()
    obs.record_audit_integrity(integrity_ok)
    print(f"  Path:      {audit_path}")
    print(f"  Integrity: {'PASS' if integrity_ok else 'FAIL'}")
    print()
    obs.dump_summary(stream=__import__('sys').stdout)


def main() -> int:
    audit_path = Path(__file__).parent / "_audit_log.jsonl"
    if audit_path.exists():
        audit_path.unlink()  # fresh demo

    primary = get_client()
    # Voter on a DIFFERENT model family for prompt-injection resistance
    # (per the project plan's hardening section + SECURITY_REVIEW.md).
    # Gemma if available; falls back to a different Claude model
    # (sonnet vs opus); falls back to MockClient.
    voter = get_voter_client(avoid_family="anthropic")
    perimeter = PerimeterAgent(llm=primary)
    auth = AuthAgent(llm=primary)
    edr = EDRAgent(llm=primary)
    api_abuse = APIAbuseAgent(llm=primary)
    transaction = TransactionAgent(llm=primary)
    cloud_controlplane = CloudControlPlaneAgent(llm=primary)
    dlp = DLPAgent(llm=primary)
    email_agent = EmailAgent(llm=primary)
    mobile = MobileAgent(llm=primary)
    wireless = WirelessAgent(llm=primary)
    honeytoken = HoneytokenMonitor()
    # Phase 0.3 — chains are also persisted in the dashboard when configured.
    persist_sink = sink_from_env()
    audit = AuditLog(audit_path, sink=persist_sink)
    self_healing = SelfHealingPipeline()
    # Phase 1.5 — every enforcement receipt ("would have done" in shadow mode)
    # is logged next to the audit log and shipped to the dashboard, so the
    # shadow comparison (python -m aegis.shadow) has something to compare.
    receipt_log = receipt_log_from_env(audit_path.parent, sink=persist_sink)
    connectors = registry_from_env(on_receipt=[receipt_log] if receipt_log else [])
    # Phase 0.2 — HITL cards go to the ACP dashboard approvals queue when
    # ACP_DASHBOARD_URL is set; otherwise the stdout card as before.
    response = ResponseAgent(self_healing=self_healing, hitl=hitl_from_env(), connectors=connectors)

    # Threat-intel agent: refresh IOC store from feeds and distribute
    # into perimeter/edr matchers BEFORE the alert stream runs, so
    # those agents have fresh signals.
    threat_intel = ThreatIntelAgent(llm=primary)
    threat_intel.refresh_from_feeds(include_mock=True, include_tenable=True)
    threat_intel.distribute_to_perimeter()
    threat_intel.distribute_to_edr()

    orch = SOCOrchestrator(
        primary_llm=primary, voter_llm=voter,
        perimeter=perimeter, auth=auth, edr=edr, api_abuse=api_abuse,
        transaction=transaction,
        cloud_controlplane=cloud_controlplane,
        dlp=dlp, email=email_agent, mobile=mobile, wireless=wireless,
        honeytoken=honeytoken, audit=audit,
    )

    # Phase 3.1 — pull the accepted-rule feed before the first alert: human-
    # accepted meta-agent proposals become live detection primitives here.
    rules_report = sync_rules_from_env()
    if rules_report is not None:
        print(f"  Rule feed {rules_report.version}: {len(rules_report.applied)} applied, "
              f"{len(rules_report.already)} already, {len(rules_report.rejected)} rejected")
        for rid, why in rules_report.rejected:
            print(f"    rejected {rid}: {why}")

    # Phase 0.1 — the SOC brain itself is a governed ACP agent (opt-in:
    # ACP_GOVERN=1 or ACP_DASHBOARD_URL); None when governance is off.
    governed = govern_soc(orch, response=response)

    # Phase 2.1 — swarm fan-out on suspected/confirmed alerts (AEGIS_SWARM=1);
    # workers run as governed tool calls under the same per-alert task.
    orch = swarm_from_env(orch, guard=governed.guard if governed else None, ioc_store=threat_intel.store)
    swarm_on = orch.__class__.__name__ == "SwarmOrchestrator"

    print(f"AEGIS walking skeleton (full) — LLM backend: {primary.name} ({primary.model})"
          + (f" — governed by ACP as {governed.agent_code}" if governed else "")
          + (f" — swarm on ({orch.max_workers} workers, {orch.max_seconds:.0f}s cap)" if swarm_on else ""))

    chains = _phase_alerts(orch, response)
    if swarm_on and orch.runs:
        ms = [r["elapsed_ms"] for r in orch.runs]
        print(f"  Swarm: {len(orch.runs)} fan-outs, +{sum(r['evidence_added'] for r in orch.runs)} evidence, "
              f"median {sorted(ms)[len(ms) // 2]} ms, max {max(ms)} ms")
    decisions = response.sync_hitl()
    if decisions:
        print(f"  HITL decisions from dashboard: {len(decisions)} "
              f"({sum(1 for d in decisions if d.status == 'approved')} approved)")
    _phase_vuln_patch()
    _phase_mtd()
    _phase_intel(chains)
    _phase_audit(audit, audit_path)
    if receipt_log is not None:
        print(f"  Receipts:  {receipt_log.path} ({receipt_log.events} events, connectors in "
              f"{connectors.mode} mode) — compare with analyst decisions: python -m aegis.shadow report "
              + ("--dashboard" if persist_sink is not None else f"--receipts {receipt_log.path} --audit {audit_path}"))
    if persist_sink is not None:
        persist_sink.flush()
        print(f"  Persisted to dashboard: {persist_sink.shipped} items (chains + receipts) "
              f"({persist_sink.failed} failed, {persist_sink.dropped} dropped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
