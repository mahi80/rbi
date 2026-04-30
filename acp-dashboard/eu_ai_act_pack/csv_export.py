"""CSV exports for Article 12 record-keeping.

Two CSV files end up in 04_record_keeping/ inside the zip:

  audit_log.csv  — last-12-months AuditModel rows for the agent
  q4_traces.csv  — Q4 trace-span rows (deterministic replay material)

Article 12 of the EU AI Act requires "automatic logging of events ('logs')
over the system's lifetime; ensure traceability of functioning appropriate
to intended purpose." The CSV format keeps the artifact tool-agnostic for
auditors.
"""
from __future__ import annotations

import csv
import io
from typing import Iterable


_AUDIT_COLUMNS = [
    "id", "agent_id", "user_id", "agent_code", "process_name",
    "control_name", "violation_type", "severity",
    "query_text", "response_summary",
    "duration_ms", "framework", "span_type", "created_at",
]

_TRACE_COLUMNS = [
    "id", "agent_id", "agent_code", "trace_id", "span_id", "parent_span_id",
    "name", "span_type", "framework", "model",
    "prompt_tokens", "completion_tokens", "cost_usd",
    "status", "duration_ms", "created_at",
]


def audit_log_csv(rows: Iterable[dict]) -> bytes:
    return _rows_to_csv(_AUDIT_COLUMNS, rows)


def traces_csv(rows: Iterable[dict]) -> bytes:
    return _rows_to_csv(_TRACE_COLUMNS, rows)


def _rows_to_csv(columns: list[str], rows: Iterable[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
    w.writerow(columns)
    for r in rows:
        w.writerow([_safe(r.get(c)) for c in columns])
    return buf.getvalue().encode("utf-8")


def _safe(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        # Avoid CSV injection: prefix any leading =/+/-/@ with single quote.
        if v and v[0] in ("=", "+", "-", "@"):
            return "'" + v
        return v
    return str(v)
