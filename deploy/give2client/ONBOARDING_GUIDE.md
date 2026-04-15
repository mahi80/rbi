# ACP Governance — Client Onboarding Guide

## Prerequisites

- **Python**: 3.10+ required (3.12 recommended)
- **Virtual environment**: Required — do NOT install in system Python

```bash
# Create virtual environment
python3.12 -m venv .venv
source .venv/bin/activate      # Linux/Mac
# .venv\Scripts\activate       # Windows

# Verify Python version
python --version               # Must be 3.10+
```

---

## Quick Start (3 Steps)

### Step 1: Install SDK in Your AI App
```bash
pip install acp_sdk-0.1.0-py3-none-any.whl
```

### Step 2: Add 1 Line to Your Agent Code
```python
from acp import govern

# After compiling your LangGraph / CrewAI / any agent:
compiled = govern(compiled, "my-agent", bu="your-bu", budget=5.0)
```

### Step 3: Set Environment Variables
```bash
ACP_DASHBOARD_URL=https://your-dashboard-url
ACP_API_KEY=sk-your-key
ACP_LICENSE_KEY=<provided by admin>
ACP_BU=your-business-unit
ACP_TIER=TIER_2
ACP_BUDGET=5.0
```

Restart your app. The agent will auto-register in the governance dashboard.

---

## What Happens After Integration

1. **32 active governance controls** activate automatically (loop guard, cost caps, PII detection, compliance, etc.)
2. **Every tool call** is audited with ALLOWED/BLOCKED decisions
3. **Cost tracking** captures real LLM token costs per agent
4. **Sessions** are tracked with duration, cost, token count
5. **Compliance scores** for EU AI Act, GDPR, OWASP LLM Top 10
6. **TIER_2 actions** (write/delete) require dashboard approval before execution
7. **SQL injection and PII** are automatically blocked by the content scanner

---

## Dashboard Access

Your governance dashboard is at: `https://<your-dashboard-url>`

### Pages Available
- **Overview**: Live agent status, KPIs
- **Agent Management**: All registered agents with detail view
- **Audit Log**: Every decision with timestamps
- **35 Controls**: CIO-friendly risk categories
- **Cost Center**: LLM spending by agent and business unit
- **Compliance**: EU AI Act / GDPR / OWASP scores
- **Approvals**: TIER_2 action queue (approve/reject)

---

## Autonomy Tiers

| Tier | Behavior | Use Case |
|------|----------|----------|
| TIER_1 | Read-only, auto-approved | Analytics, search |
| TIER_2 | Write actions require approval | Data updates, transactions |
| TIER_3 | Full autonomy (logging only) | Admin operations |

---

## Support

- **License Management**: https://admin.acpgovernance.com
- **Documentation**: See `deploy/README.md` in the ACP repo
- **Issues**: Contact your ACP administrator
