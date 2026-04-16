# ACP Governance Database — Connection & Queries

## PostgreSQL Connection (pgAdmin / DBeaver / TablePlus)

### ACP Governance DB (vm-mirofish)

| Field | Value |
|---|---|
| **Host** | `20.219.134.205` |
| **Port** | `5432` |
| **Database** | `acp` |
| **Username** | `acp` |
| **Password** | `acp_secure_2026` |

### NiveshAI DB — DELETED (April 16, 2026)

> NiveshAI standalone VM (20.116.221.81) was deleted during cost cleanup.
> NiveshAI API now runs as a Docker container on vm-mirofish (port 5001)
> using the shared ACP PostgreSQL at `acp-postgres-db.postgres.database.azure.com`.
> The standalone `nivesh_db` database no longer exists.

---

## Quick Overview Queries

### Table row counts
```sql
SELECT 'audit_log' AS table_name, count(*) FROM audit_log UNION ALL
SELECT 'agents', count(*) FROM agents UNION ALL
SELECT 'trace_spans', count(*) FROM trace_spans UNION ALL
SELECT 'compliance_scores', count(*) FROM compliance_scores UNION ALL
SELECT 'drift_snapshots', count(*) FROM drift_snapshots UNION ALL
SELECT 'control_status', count(*) FROM control_status UNION ALL
SELECT 'global_policies', count(*) FROM global_policies
ORDER BY 1;
```

### All tables
```sql
SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;
```

---

## Trace Spans — LLM Request/Response/Tokens

### Full trace log with prompt & response preview
```sql
SELECT
    agent_name,
    name AS operation,
    llm_model,
    LEFT(llm_prompt, 200) AS prompt_preview,
    LEFT(llm_response, 200) AS response_preview,
    prompt_tokens,
    completion_tokens,
    total_tokens,
    cost_usd,
    duration_ms,
    status,
    started_at
FROM trace_spans
ORDER BY started_at DESC
LIMIT 20;
```

### Full prompt & response (untruncated)
```sql
SELECT
    agent_name,
    llm_model,
    llm_prompt,
    llm_response,
    prompt_tokens,
    completion_tokens,
    total_tokens,
    cost_usd,
    duration_ms
FROM trace_spans
WHERE llm_prompt IS NOT NULL AND llm_prompt != ''
ORDER BY started_at DESC
LIMIT 5;
```

### Token usage summary by agent
```sql
SELECT
    agent_name,
    COUNT(*) AS total_calls,
    SUM(prompt_tokens) AS total_prompt_tokens,
    SUM(completion_tokens) AS total_completion_tokens,
    SUM(total_tokens) AS total_tokens,
    ROUND(SUM(cost_usd)::numeric, 4) AS total_cost,
    ROUND(AVG(duration_ms)::numeric, 0) AS avg_latency_ms
FROM trace_spans
GROUP BY agent_name
ORDER BY total_tokens DESC;
```

### Trace tree (parent-child call chain for latest trace)
```sql
SELECT
    id,
    parent_id,
    agent_name,
    name AS operation,
    span_type,
    total_tokens,
    duration_ms,
    status
FROM trace_spans
WHERE trace_id = (SELECT trace_id FROM trace_spans ORDER BY started_at DESC LIMIT 1)
ORDER BY started_at;
```

---

## Audit Log — Governance Events

### Latest governance checks
```sql
SELECT agent_id, tool_name, allowed, tokens, cost_usd, created_at
FROM audit_log
ORDER BY created_at DESC LIMIT 20;
```

### Blocked events only
```sql
SELECT agent_id, tool_name, reason, created_at
FROM audit_log
WHERE allowed = false
ORDER BY created_at DESC LIMIT 20;
```

### Audit with query text & response
```sql
SELECT
    agent_id,
    tool_name,
    allowed,
    LEFT(query_text, 150) AS query_preview,
    LEFT(response_summary, 150) AS response_preview,
    created_at
FROM audit_log
WHERE query_text IS NOT NULL AND query_text != ''
ORDER BY created_at DESC LIMIT 10;
```

---

## Agents

### All registered agents
```sql
SELECT id, name, bu, status, iterations, tool_calls, cost_usd, created_at
FROM agents
ORDER BY created_at DESC;
```

### Active agents only
```sql
SELECT id, name, bu, status, iterations, tool_calls
FROM agents
WHERE status = 'running';
```

---

## Compliance Scores

### Latest scores across all 6 frameworks
```sql
SELECT framework, control_id, score, created_at
FROM compliance_scores
ORDER BY created_at DESC LIMIT 30;
```

### Average score per framework
```sql
SELECT framework, ROUND(AVG(score)::numeric, 2) AS avg_score, COUNT(*) AS entries
FROM compliance_scores
GROUP BY framework
ORDER BY framework;
```

---

## Drift Monitor

### Latest drift data
```sql
SELECT agent_id, accuracy, override_rate, created_at
FROM drift_snapshots
ORDER BY created_at DESC LIMIT 20;
```

### Agents with accuracy below threshold (85%)
```sql
SELECT agent_id, accuracy, override_rate, created_at
FROM drift_snapshots
WHERE accuracy < 0.85
ORDER BY created_at DESC LIMIT 10;
```

---

## Control Status

### All 32 active controls with pass rates
```sql
SELECT control_id, control_name, pass_rate, last_checked, agent_id
FROM control_status
ORDER BY control_id;
```

---

## NiveshAI DB Queries (connect to nivesh_db)

### Chat sessions
```sql
SELECT * FROM chat_sessions ORDER BY created_at DESC LIMIT 10;
```

### Chat messages with responses
```sql
SELECT session_id, role, LEFT(content, 200) AS message_preview, created_at
FROM chat_messages
ORDER BY created_at DESC LIMIT 20;
```

### Investor profiles
```sql
SELECT * FROM investor_master LIMIT 10;
```

### Portfolio holdings
```sql
SELECT * FROM portfolio_holdings LIMIT 20;
```

---

## Onboarding & Vulnerability Scanner Queries

### Vulnerability scan results
```sql
SELECT id, agent_code, agent_name, vuln_scan_status, vuln_summary_json 
FROM onboarding_requests WHERE vuln_scan_status = 'completed' ORDER BY created_at DESC;
```

### Onboarding audit trail
```sql
SELECT request_id, action, actor_email, actor_role, timestamp, comments
FROM onboarding_audit_trail ORDER BY timestamp DESC LIMIT 20;
```
