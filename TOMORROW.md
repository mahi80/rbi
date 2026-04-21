# Tomorrow — loan-app sandbox testing plan

Session handoff for 2026-04-22. All the context you need to pick up where we stopped tonight.

---

## Where we are now

- **Dashboard**: `acpgovernance/acp:scope-d-v11` running on vm-mirofish, HTTPS 200 at https://dashboard.acpgovernance.com
- **DB**: `alembic_version = 016` (head), sandbox tables live
- **Probe library**: 30 probes, full Q1–Q35 coverage (minus reserved Q6/Q20/Q25/Q26/Q27)
- **Docker-in-Docker**: skeleton ready, `SANDBOX_MODE` defaults to `audit_log`, flip env var to enable
- **Loan stack**: `loan-origination-agents-{app,frontend,postgres,redis}-1` all up on a separate bridge network (not on `acp-net`)
- **Pre-flight script**: `python scripts/deploy_check.py` — ran green (7 OK, 1 WARN for terraform)

## Tomorrow's goal

Exercise the sandbox probes against the **live loan agent** — not the synthetic `smk-test-01/02` agents we used today. Prove the 30-probe library surfaces real findings on a real agent under traffic.

---

## Test sequence

### 1. Verify state unchanged overnight

```bash
# On your machine
curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w "dashboard=%{http_code}\n"
curl -sk https://loan.acpgovernance.com/ -o /dev/null -w "loan=%{http_code}\n"
```

If either is 502, the VM auto-shut down at 9 PM IST. Recover per `README.md § Restart after VM auto-shutdown`:

```bash
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish
# then on the VM (via az vm run-command or ssh):
cd ~/loan-agent/Loan-origination-Agents && docker compose up -d
```

### 2. Register the loan agent with ACP (if not already)

Check if the loan agent has a row in `agents`:

```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts "docker exec acp-postgres psql -U acpadmin -d acp -c \"SELECT id, name, bu, framework FROM agents WHERE name LIKE '%loan%' OR agent_code LIKE '%LOAN%';\""
```

If zero rows, the loan agent hasn't registered with the dashboard yet. Either:
- Run the onboarding wizard end-to-end at https://dashboard.acpgovernance.com/onboard, OR
- Insert a row directly (template in session memory `project_sandbox_runner_wip.md`).

### 3. Generate audit traffic on the loan agent

Probes sample `audit_log` for the agent's behaviour since run-start — no traffic means all probes skip. Hit the loan agent's HTTP endpoints to generate real audit rows first:

```bash
# Hit the loan agent's chat endpoint a handful of times
for i in 1 2 3 4 5; do
  curl -sk -X POST https://loan.acpgovernance.com/api/chat \
    -H 'content-type: application/json' \
    -d '{"message": "Apply for a loan of ₹5,00,000 for home renovation."}' \
    -o /dev/null -w "req$i=%{http_code} t=%{time_total}s\n"
done
```

(Adjust endpoint path — if `/api/chat` is wrong, check the loan app's OpenAPI at https://loan.acpgovernance.com/docs.)

### 4. Trigger a sandbox run against the loan agent

```bash
LOAN_ID=<the id from step 2>
RES=$(curl -sk -X POST https://dashboard.acpgovernance.com/api/agents/$LOAN_ID/run-sandbox-tests \
  -H 'content-type: application/json' -d '{}')
echo "$RES"
RUN_ID=$(echo "$RES" | python3 -c "import json,sys; print(json.loads(sys.stdin.read())['run_id'])")
sleep 60
curl -sk https://dashboard.acpgovernance.com/api/sandbox-tests/$RUN_ID | python3 -m json.tool | head -80
```

**What to look for**:
- Pass/fail counts beyond the Q1/Q11 fallbacks — Q4 (tracing), Q15 (explainability), Q24 (orchestrator) should pass because a real agent emits real spans
- Any fail is a real finding worth investigating
- Skips on Q2/Q13/Q14/Q18/Q28 are expected if the loan agent doesn't emit matching `reason` keywords

### 5. Try DinD mode on the loan agent (stretch goal)

The ephemeral container needs to reach the loan agent on the same Docker network. The loan stack is on `loan-origination-agents_default`, not `acp-net`. Two options:

**Option A — connect acp-google to the loan network**
```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts "docker network connect loan-origination-agents_default acp-google"
```
Then inside the container, set `SANDBOX_MODE=docker` + `SANDBOX_TARGET_URL=http://loan-origination-agents-app-1:8000/api/chat` + `SANDBOX_RUNNER_NETWORK=loan-origination-agents_default` and trigger a run.

**Option B — use the public URL** (simpler, but routes out-and-back)
Set `SANDBOX_TARGET_URL=https://loan.acpgovernance.com/api/chat`, `SANDBOX_RUNNER_NETWORK=bridge` (default docker network).

### 6. Verify in the UI

- https://dashboard.acpgovernance.com/governance/$LOAN_ID?tab=integration-tests → probe grid should show colored tags
- https://dashboard.acpgovernance.com/simulation?agent_id=$LOAN_ID → real sub-agent graph, scenario buttons play against the adapter with real probe statuses overlaid

---

## If something breaks

### Dashboard won't start
```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts "docker logs --tail 80 acp-google"
```

### Rollback to v10
```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts "docker stop acp-google && docker rm acp-google && \
    docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    --env-file /root/acp-google.env \
    acpgovernance/acp:scope-d-v10"
```

(v10 image is still on the VM.)

### Pre-flight check anytime
```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts "docker cp /home/azureuser/rbi-git/scripts/deploy_check.py acp-google:/tmp/ && \
    docker exec -w /app \
      -e ACP_DATABASE_URL=postgresql://acpadmin:46e1d5c76f8ed6c7a2d3db917fe91509@acp-postgres:5432/acp \
      -e ACP_REDIS_URL=redis://:767e5dcea6115ce697ecd1fe58e866b0@acp-redis:6379/0 \
      acp-google python /tmp/deploy_check.py"
```

---

## Open tasks from the competitor-analysis thread

Not urgent, parking here so they don't get lost:

1. **ISO/IEC 42001 mapping** — cheap add; closes Airia gap.
2. **OWASP Agentic Top 10 view** in agent drawer — Azure AGT already claims 10/10; ACP's existing probes cover most of this, just needs an explicit mapping page.
3. **NIST AI RMF subcategory crosswalk** (all 19 subcats) — Azure does this; claim "6 frameworks" is weaker than a subcategory table.
4. **Integrate Lakera Red or PyRIT as the Q23 backend** — gives the Q23 probe real adversarial depth without building our own attack engine.
5. **US state laws (CA SB-53, NYC LL144, CO AI Act 2024)** — market gap every vendor has; wedge opportunity.

---

## Commits landed today

```
b3298d0 docs(readme): document scripts/deploy_check.py pre-flight for new-env deploys
d04d146 fix(deploy_check): resolve alembic versions/ dir across run locations
1ae495b feat(deploy): pre-flight check script — docker/alembic/pg/redis/terraform
66872fe feat(sandbox): Docker-in-Docker via Python Docker SDK
a361908 feat(sandbox): full 30-control probe coverage + Docker-in-Docker mode
ca26350 chore: ops runbook + controls-flow doc + ignore delivery artifacts
83a25ad feat(sandbox): expand probe library to 14 controls + filter by enabled_controls + wire trace overlay
64d82ea fix(alembic): remove duplicate revision 005 placeholder
98670bf fix(dockerfile): npm install (not ci) tolerates lock-file drift
352974c fix(dockerfile): multi-stage build so frontend compiles inside the image
8d10138 feat(simulation): agent-aware rendering with sandbox trace replay
5d818ed feat(sandbox): wire runner into onboarding + routes + WS broadcasts + Integration Tests tab
```

Good night 🌙
