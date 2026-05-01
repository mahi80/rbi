"""End-to-end walking skeleton.

Streams sample SIEM alerts through the SOC Orchestrator and writes
each resulting evidence chain to a mock ServiceNow ticket + Slack line.
Audit log is hash-chained to a JSONL file.

Run:
    cd aegis
    pip install -r requirements.txt
    python -m aegis.main

Set ANTHROPIC_API_KEY in your environment to use the real Claude API.
Without it, the LLM client falls back to a deterministic MockClient
for offline demo.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

# Force UTF-8 stdout on Windows consoles that default to cp1252.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from aegis.agents.deception.honeytoken_monitor import HoneytokenMonitor
from aegis.agents.orchestrator.agent import SOCOrchestrator
from aegis.agents.perimeter.agent import PerimeterAgent
from aegis.agents.shared.audit import AuditLog
from aegis.agents.shared.llm_client import get_client
from aegis.infra.servicenow_writer import write_ticket
from aegis.infra.siem_source import iter_sample_alerts
from aegis.infra.slack_notifier import notify


def main() -> int:
    audit_path = Path(__file__).parent / "_audit_log.jsonl"

    primary = get_client()
    voter = get_client()
    perimeter = PerimeterAgent(llm=primary)
    honeytoken = HoneytokenMonitor()
    audit = AuditLog(audit_path)
    orch = SOCOrchestrator(
        primary_llm=primary,
        voter_llm=voter,
        perimeter=perimeter,
        honeytoken=honeytoken,
        audit=audit,
    )

    print(f"AEGIS walking skeleton — LLM backend: {primary.name} ({primary.model})\n")

    for alert in iter_sample_alerts():
        chain = orch.handle(alert)
        write_ticket(chain)
        notify(chain)

    print(f"\nAudit log: {audit_path}")
    print(f"Audit integrity: {'PASS' if audit.verify() else 'FAIL'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
