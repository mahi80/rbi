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


def update_metrics(agent_store: PersistentAgentStore) -> None:
    """Refresh gauge values from the database."""
    gm = agent_store.get_global_metrics()
    acp_agents_total.set(gm.get("total_agents", 0))
    acp_agents_active.set(gm.get("active", 0))
    acp_agents_degraded.set(gm.get("degraded", 0))
    acp_approval_queue.set(gm.get("total_pending", 0))
    acp_cost_total.set(gm.get("global_cost", 0))
