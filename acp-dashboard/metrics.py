"""ACP Dashboard — Prometheus metrics for observability.

Exposes agent counts, approval queue, content violations, cost, and latency
at /metrics in Prometheus exposition format.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST

if TYPE_CHECKING:
    from db import PersistentAgentStore

# ── Gauges (pulled from database on each scrape) ──

acp_agents_total = Gauge(
    "acp_agents_registered_total",
    "Total number of agents registered in the dashboard",
)
acp_agents_active = Gauge(
    "acp_agents_active",
    "Number of agents with status 'active'",
)
acp_agents_degraded = Gauge(
    "acp_agents_degraded",
    "Number of agents with status 'degraded'",
)
acp_approval_queue = Gauge(
    "acp_approval_queue_size",
    "Number of pending approval requests",
)
acp_cost_total = Gauge(
    "acp_cost_total_usd",
    "Total cost across all agents in USD",
)

# ── Counters (monotonically increasing) ──

acp_violations_total = Counter(
    "acp_content_violations_total",
    "Total content policy violations detected",
    ["severity"],
)

acp_requests_total = Counter(
    "acp_http_requests_total",
    "Total HTTP requests to the dashboard",
    ["method", "path", "status"],
)

# ── Histograms ──

acp_request_latency = Histogram(
    "acp_request_latency_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

# ── v59.5.2: Threat-Impact Detector metrics ──
# Counters increment from inside cyber_threat_impact.scan_all_agents();
# the gauge is refreshed in update_metrics() from a one-row DB query.

acp_threat_impact_matches_total = Counter(
    "acp_threat_impact_matches_total",
    "Total number of advisory ↔ agent matches detected by Q",
    ["severity"],
)
acp_threat_impact_alerts_written_total = Counter(
    "acp_threat_impact_alerts_written_total",
    "MascotAlert rows written by the threat-impact detector (post-dedup)",
    ["severity"],
)
acp_threat_impact_paused_total = Counter(
    "acp_threat_impact_paused_total",
    "Agents auto-paused by Q on a CRITICAL match",
)
acp_threat_impact_unpaused_total = Counter(
    "acp_threat_impact_unpaused_total",
    "Agents released from pause by an operator",
    ["actor_role"],
)
acp_threat_impact_last_scan_seconds = Gauge(
    "acp_threat_impact_last_scan_duration_seconds",
    "Wall-clock duration of the most recent threat-impact scan",
)
acp_threat_impact_last_scan_at = Gauge(
    "acp_threat_impact_last_scan_at_unixtime",
    "Unix timestamp of the most recent threat-impact scan completion",
)
acp_agents_paused = Gauge(
    "acp_agents_paused",
    "Number of agents currently in paused state (paused_at IS NOT NULL)",
)


def update_metrics(agent_store: PersistentAgentStore) -> None:
    """Refresh gauge values from the database."""
    gm = agent_store.get_global_metrics()
    acp_agents_total.set(gm.get("total_agents", 0))
    acp_agents_active.set(gm.get("active", 0))
    acp_agents_degraded.set(gm.get("degraded", 0))
    acp_approval_queue.set(gm.get("total_pending", 0))
    # v59.5.2: refresh paused-agents count cheaply (one COUNT query).
    # Uses the agent_store's own session factory — no circular import.
    try:
        from db import AgentModel
        with agent_store._Session() as s:  # type: ignore[attr-defined]
            paused_n = s.query(AgentModel).filter(
                AgentModel.paused_at.isnot(None)).count()
        acp_agents_paused.set(paused_n)
    except Exception:
        # Stale value is better than crashing the /metrics scrape.
        pass
    acp_cost_total.set(gm.get("global_cost", 0))
