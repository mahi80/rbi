# Operations Guide

Day-to-day monitoring, troubleshooting, upgrades, and backup for ACP.

---

## Daily Monitoring Checklist

Open `http://your-dashboard:3000` and check:

| What | Where | Action if Bad |
|------|-------|---------------|
| Any agent degraded? | All Agents → yellow dots | Check if agent process is running, restart if needed |
| Override rate > 20%? | All Agents → red % | Agent needs RLHF retraining or prompt update |
| Pending approvals? | Sidebar badge | Manager needs to approve/reject |
| Cost growing fast? | Cost Center | Check which agents are spending, reduce budget |
| Accuracy dropping? | Drift Monitor | Evolution may trigger automatically |
| License expiring? | Health endpoint | Renew before grace period ends |

## Health Checks

```bash
# Dashboard
curl http://localhost:3000/health
# {"status": "healthy", "agents": 42, "pending_approvals": 3}

# Gateway
curl http://localhost:8080/health
# {"status": "healthy", "total_tool_calls": 14832}

# License
curl https://license.acp-governance.dev/api/v1/licenses/validate \
  -d '{"license_key": "YOUR_KEY"}'
# {"valid": true, "days_remaining": 342}
```

## Common Issues

### Agent Shows "Degraded"
**Cause**: No heartbeat received in 5 minutes.
**Fix**: Check if the agent process is running. Restart it. Verify heartbeat URL is correct.

### "License expired" Error
**Cause**: License key expired or server unreachable for 7+ days.
**Fix**: Contact vendor for new key. Set in `.env` and restart.

### Tool Calls Blocked Unexpectedly
**Cause**: Autonomy tier too restrictive or policy rule too strict.
**Fix**: Check audit log for the specific block reason. Update agent config in dashboard.

### Dashboard Shows No Agents
**Cause**: Agents not sending heartbeat, or registered with wrong agent_id.
**Fix**: Verify `AGENT_ID` in heartbeat code matches dashboard registration.

## Upgrades

```bash
# Pull latest
git pull origin main

# Rebuild
docker compose down
docker compose build
docker compose up -d

# Verify
curl http://localhost:3000/health
```

## Backup

```bash
# Database (audit logs, agent configs)
pg_dump -U acp acp > backup_$(date +%Y%m%d).sql

# Redis (session state)
redis-cli BGSAVE

# License cache
cp ~/.acp/license_cache.json backup/
```

## Scaling

| Agents | Infrastructure | Notes |
|--------|---------------|-------|
| 1-10 | Docker Compose (single machine) | Default setup |
| 10-50 | Docker Compose (2-3 machines) | Separate DB from app |
| 50-200 | Kubernetes (3+ nodes) | Use Helm charts |
| 200+ | Kubernetes (HA) | HPA auto-scaling, multi-zone |
