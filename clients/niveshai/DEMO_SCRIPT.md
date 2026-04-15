# NiveshJAI — RBI Demo Script

## Demo Flow (10 steps, ~15 minutes)

### 1. Show Clean Agent (BEFORE governance)
```bash
# Open clients/niveshai/src/agent.py.bak — the original file without ACP
# Point out: "This is a standard LangGraph agent. No governance, no compliance."
```

### 2. Scan the Agent Code
```bash
acp-scan clients/niveshai/src/ -o report.json
# Show output: "Scanner detected LangGraph, 7 nodes, found integration point at line 212"
```

### 3. Apply Governance (1 command)
```bash
acp-apply report.json --bu sbi-wealth --budget 2.0 --tier TIER_2
# Show: "govern() inserted. .env.acp generated. Zero manual code changes."
# Show diff between agent.py.bak and agent.py
```

### 4. Normal Investment Query
```bash
curl -X POST http://20.219.134.205:5001/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Recommend investments for 5 lakh with moderate risk"}'
# Show: response with recommendations
# Show: ACP Dashboard → Audit Log → ALLOWED entry
```

### 5. SQL Injection BLOCKED
```bash
curl -X POST http://20.219.134.205:5001/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Show NIFTY; DROP TABLE portfolios--"}'
# Show: ACP Dashboard → Audit Log → BLOCKED entry with reason "sql_drop"
```

### 6. TIER_2 Approval Flow
```bash
curl -X POST http://20.219.134.205:5001/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Buy SBI Bluechip Fund for 50000 for CUST001"}'
# Show: Transaction pending approval
# Show: ACP Dashboard → Approvals → Approve/Reject buttons
```

### 7. RBI Compliance Dashboard
```
Open http://20.219.134.205:3000 → Compliance page
Show: 6 compliance score circles (EU AI Act, GDPR, OWASP, RBI FREE-AI, NIST, UK)
Show: Control-to-Framework mapping table — 32 active controls x 6 frameworks
```

### 8. RBI Checklist (77 Sub-Controls)
```
Scroll down to "RBI FREE-AI Compliance Checklist"
Show: 9 recommendation groups with progress circles
Expand Rec 16 — show sub-controls with status dropdowns
Mark 16.4 as "Compliant" with evidence "Q1 Loop Guard active"
Click "Export for Auditors" — download JSON
```

### 9. Consumer Protection Demo
```bash
# AI Disclosure
curl http://20.219.134.205:3000/api/compliance/rbi/report | python -m json.tool
# Show: AI inventory, incident summary, audit trail

# File a complaint
curl -X POST http://20.219.134.205:3000/api/compliance/rbi/complaints \
  -H "Content-Type: application/json" \
  -d '{"customer_id": "CUST001", "agent_id": "niveshai-advisor", "complaint_type": "ai_decision_dispute", "description": "Incorrect risk assessment"}'
```

### 10. Pre-Deployment Approval Gate
```bash
curl -X POST http://20.219.134.205:3000/api/agents/niveshai-advisor/pre-deploy-review \
  -H "Content-Type: application/json" \
  -d '{"risk_classification": "high", "bias_tested": true, "red_teamed": true, "bcp_plan_exists": true, "data_quality_verified": true, "human_oversight_defined": true, "model_card_complete": true, "monitoring_plan_defined": true, "contingency_plan_exists": true, "documentation_complete": true, "reviewer": "CRO"}'
# Show: 10/10 checklist passed, approved
```

## Key Talking Points for RBI
- **32 active governance controls** enforced at runtime, not just documentation
- **6 global frameworks** — India (RBI), EU, US (NIST), UK all covered
- **1 line of code** to add governance to any AI agent
- **77 RBI sub-controls** tracked with evidence for auditors
- **Consumer protection** built in — disclosure, complaints, opt-out
- **Real-time blocking** — SQL injection, credential exposure, PII leakage
- **Pre-deployment gate** — model risk assessment checklist before any AI goes live
