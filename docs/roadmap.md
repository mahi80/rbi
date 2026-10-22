# ACP roadmap — platform, SDK and scale

Moved out of the root README. AEGIS (the SOC) has its own step-by-step roadmap and decision log in
`docs/plans/aegis-production-roadmap.md`; the current deploy state is in `NEXT_SESSION.md`.

## Platform

- [ ] Deploy `v60.28` from `main` (alembic → 052, env flags, loanapp SDK pin) — none of the October 2026 work is live yet
- [ ] Complaints dashboard page (frontend)
- [ ] Helm umbrella chart
- [ ] SDK binary obfuscation (Nuitka + integrity manifest)
- [ ] Q28–Q35 dedicated dashboard pages; agent memory viewer (Q31); data-flow graph (Q35)
- [ ] DPIA export to PDF; quarter-over-quarter comparison in reports
- [ ] Multi-tenant Kubernetes deployment; load testing (k6)
- [ ] License feature flags per edition (`soc` vs `governance`) so one image serves the SOC-only and full products

## SDK

Detail and rationale per item: `acp-sdk/README.md#roadmap`.

- [ ] CrewAI and A2A adapter test files — completes the 9/9 adapter test matrix
- [ ] Bedrock Gateway interceptor Lambda body (the IaC ships the gateway; the interceptor is a stub)
- [ ] Reconcile the `databricks` ↔ `databricks_mosaic` framework key (scanner emits one, IaC registers the other)
- [ ] Extract shared HCL helpers into `acp/iac/_hcl.py`
- [ ] Gated externally: PyPI upload of `acp-sdk`; public `acp-sdk` repo split; per-release real-tenant validation runs

## Waiting on customer agents

Live canary runs for the eight non-LangGraph frameworks skip cleanly today and switch on when a
customer agent exists and `{FRAMEWORK}_CANARY_TARGET_URL` is set (CrewAI, Copilot, Databricks incl.
Mosaic AI, Azure Agent, Bedrock, MCP, A2A, OpenAI). No code change needed.

## Deferred

- Semantic (embedding) policy classification for `PolicyLLM` — needs `pgvector` on the Postgres
  container; ~1–2 days once enabled.

## Scale

Today: one dashboard VM + container Postgres, roughly 1,000 agents (heartbeat every 10 s plus audit
and trace events per tool call).

| Step | What | Capacity | Effort |
|---|---|---|---|
| A — Redis write buffer | heartbeats buffered, 30 s flush (`ACP_ENABLE_HEARTBEAT_BUFFER=true`, branch `feat/redis-heartbeat-buffer`) | ~3,000 agents | done on branch |
| B — TimescaleDB | hypertables for `audit_log` / `trace_spans` partitioned by day, retention (audit 90 d, traces 30 d), bigger DB SKU, read replica | ~8,000 agents | ~3 days |
| C — event-driven | Event Hubs / Kafka between agents and dashboard, ClickHouse for audit/traces, write-optimised store for heartbeats, Postgres for control plane only, 3+ dashboard replicas, Redis Cluster | 100,000+ agents | ~2 weeks, +$800/mo |

Smaller items: batch INSERT for `/api/audit/batch`, pool tuning (20 + 10 overflow today), gRPC
between SDK and dashboard, gzip heartbeats, WebSocket as its own service.
