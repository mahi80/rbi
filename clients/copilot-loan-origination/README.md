# ACP × Microsoft Copilot Studio — Loan Origination Demo

End-to-end demo of an auto loan-origination flow built on Microsoft Copilot Studio + Power Automate, governed by the ACP platform.

Runs entirely locally — no Copilot Studio tenant or Azure subscription required to see the flow + Q-controls firing.

## What this shows

A 5-tool conversational flow that walks an applicant through:

1. **`verify_kyc`** — PAN format + Aadhaar last-4 match + name match (fraud signal). Q25 PII/DLP fires on the args.
2. **`fetch_credit_score`** — mock CIBIL lookup, returns score + risk band.
3. **`calculate_eligibility`** — max-principal computation with 40% EMI ratio + 60-month tenor + 11.5% APR. Subprime score (<600) → ineligible.
4. **`decide_underwriting`** — APPROVE / DECLINE / REFER. Refer cases route to Power Automate's Teams approval card (Q5 HumanInLoop).
5. **`propose_disbursal`** — IFSC-validated payload queued for core-banking.

Five canonical scenarios — one per outcome you'll want to demo:

| Scenario | Expected outcome |
|---|---|
| `clean` | ✅ APPROVE — full 5-step flow, disbursal queued |
| `kyc_fail` | 🚫 DECLINE — KYC blocks at step 1 |
| `high_value` | 👤 REFER — ₹15 L > policy threshold, Q5 HITL fires |
| `subprime` | 🚫 DECLINE — score below RBI 600 floor |
| `fraud` | 🚫 DECLINE — name mismatch (identity-theft signal) |

## Quick start

```bash
cd clients/copilot-loan-origination
pip install -r requirements.txt

# 1. Run all five scenarios in-process — fastest demo, prints step-by-step trace
python run_demo.py

# 2. Or just one scenario
python run_demo.py clean
python run_demo.py high_value

# 3. Browser-driven demo — HTMX frontend at http://localhost:5002/
#    Pick a scenario (auto-fills the form) or fill it manually,
#    click "Run loan-origination flow", watch each step render
#    with PII detection, latency, Q-controls firing live.
uvicorn agent:app --host 0.0.0.0 --port 5002 --app-dir src
# Open http://localhost:5002/ in your browser. No auth — for local demos only.

# 4. Same server also exposes the JSON API (what Power Automate would target)
curl http://localhost:5002/health
curl -X POST http://localhost:5002/orchestrate/clean | jq

# 5. Run the test suite
python -m pytest test_e2e.py -v

# 6. Generate the Copilot Studio import artifacts
python generate_artifacts.py
ls -la artifacts/
```

### What the frontend shows

The HTMX frontend (server-rendered, ~16 KB single-page HTML, no JS build, no auth) gives you:

- **Scenario picker** — 5 canonical applications. Click one → form pre-fills (HTMX swap, no reload).
- **Manual form** — all 7 fields with HTML pattern validation (PAN format, IFSC format, Aadhaar last 4 digits).
- **Step-by-step trace** — each of the 5 tool calls renders in order with: step number badge (colour-coded green/red/amber), tool name, result summary, **PII flags** when `pan` / `aadhaar*` keys appear in args, per-call latency (ms), iteration counter.
- **Final decision card** — APPROVE (green) / DECLINE (red) / REFER (amber). REFER cases render the Q5 HumanInLoop banner explaining the gate. APPROVE shows the queued disbursal ID + expected credit time.
- **Sidebar** — live agent config (TIER, BU, cost budget, max iterations, data classification) + a grid of every Q-control the agent has enabled + compliance frameworks.

No JavaScript framework — vanilla HTMX 2.0 from CDN, Jinja2 server-side rendering, ~250 lines of CSS inline in `base.html`. Edit a template, refresh the browser, see the change (template cache disabled for local dev).

## Where the governance layer lives

The agent uses `acp.adapters.copilot_studio.CopilotStudioAdapter`:

```python
from acp.config import ACPConfig, AutonomyTier, ...
from acp.adapters.copilot_studio import CopilotStudioAdapter
from acp.guard import ACPGuard

config = ACPConfig(
    agent_name="CopilotLoanOrigination",
    risk_rating=RiskRating.HIGH,
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    loop_guard=LoopGuardConfig(max_iterations=12),
    cost=CostConfig(budget_per_task_usd=2.00),
    security=SecurityConfig(data_classification=DataClassification.RESTRICTED),
    tenant=TenantConfig(business_unit="Lending"),
    compliance=ComplianceConfig(
        frameworks=["rbi_free_ai", "dpdpa"],
        retention_days=365 * 7,
    ),
)
guard = ACPGuard(config)
adapter = CopilotStudioAdapter(guard)
```

In `agent.py` the `_run_tool` function inlines the governance steps so you can see them happening — in a production deployment you'd use the adapter's `instrument_webhook_handler` decorator instead (which is what runs in `acp.observability.providers.copilot_studio_webhook`).

## What gets imported into a real Copilot Studio tenant

Run `python generate_artifacts.py` to emit 7 JSON files under `artifacts/`:

| File | Where it lands |
|---|---|
| `topic_governance.json` | Copilot Studio → Topics → Import (system topic, pre-check) |
| `topic_escalation.json` | Copilot Studio → Topics → Import (TIER_2 escalation) |
| `topic_loan_origination.json` | Copilot Studio → Topics → Import (the actual flow) |
| `flow_approval.json` | Power Automate → Import (Teams approval card) |
| `flow_loan_origination.json` | Power Automate → Import (5-step HTTP pipeline) |
| `dlp_policy.json` | Power Platform Admin → DLP Policies → Import |
| `environment_config.json` | Power Platform Admin → Environments → Configure |

The bank's admin imports these, points `flow_loan_origination.json` at the webhook URL the bank deploys this demo on (FastAPI server you ran in step 3), sets the AAD groups (`Copilot_Operators`, `Copilot_Managers`, etc.), and the flow is live.

## How a bank operator would onboard this to the ACP dashboard

`.acp.yaml` in this folder is the manifest the dashboard reads — it's pre-configured for what Q's smart-interview would have proposed for a money-moving / financial-BU / public-facing agent (TIER_2 hard cap, RBI FREE-AI + DPDPA frameworks, redact PII mode, 11 controls enabled).

To register:

```bash
# Option A: post the manifest to /api/onboarding directly
curl -X POST -H "X-API-Key: $K" -H "Content-Type: application/json" \
  --data @.acp.yaml \
  https://dashboard.acpgovernance.com/api/onboarding

# Option B: hit the Q smart-interview at /governance-map?q=help&tab=guide
# Click chapter 3 (Onboard Agent) → 🪄 Help me configure → walk the 4 Qs
```

## Q-controls that fire end-to-end

| Q | When | What it does |
|---|---|---|
| Q1 LoopGuard | Power Automate retries the same tool > 12 times in one conversation | Returns `{"blocked": true, "code": "Q1_LOOP_GUARD"}` to the flow → Power Automate transfers to a human agent |
| Q4 Tracing | Every `_run_tool` call | Records `conversation_id`, `iteration`, `latency_ms`, `pii_keys_in_args` on each step |
| Q5 HumanInLoop | Underwriting returns REFER (high-value, fair credit band, KYC integrity edge cases) | Power Automate's Teams approval card pings the BU manager; flow pauses until decision |
| Q9 Determinism | Tool is called with the wrong arg shape | Returns `{"blocked": true, "code": "Q9_DETERMINISM"}` |
| Q11 CostControl | Conversation crosses `$2.00` total token cost | Same shape — Power Automate gets a block dict |
| Q25 PII/DLP | Args contain `pan` / `aadhaar*` keys | Flagged in the trace; in production, redacted before logging |
| Q26 DataResidency | `propose_disbursal` IFSC doesn't match an Indian bank pattern | Rejects with `invalid_ifsc` |
| Q32 Provenance | Final sanction letter generation | Watermark stamped (skipped in demo — real Copilot generates the doc) |

## Files

```
copilot-loan-origination/
├── README.md                       this file
├── .acp.yaml                       onboarding manifest
├── requirements.txt
├── generate_artifacts.py           emits artifacts/*.json
├── run_demo.py                     CLI end-to-end runner (all 5 scenarios)
├── test_e2e.py                     pytest — pure tools + governance + artifacts
├── src/
│   ├── tools.py                    KYC, credit, eligibility, underwriting, disbursal
│   ├── sample_data.py              5 canonical applications
│   ├── agent.py                    FastAPI webhook + HTMX frontend + orchestrator
│   └── templates/                  Jinja2 templates (HTMX-driven)
│       ├── base.html               layout + inline CSS + HTMX import
│       ├── index.html              landing page (scenarios + form + sidebar)
│       ├── _form.html              loan-application form fragment
│       └── _trace.html             step-by-step trace + final decision fragment
└── artifacts/                      generated by generate_artifacts.py
    ├── topic_governance.json
    ├── topic_escalation.json
    ├── topic_loan_origination.json
    ├── flow_approval.json
    ├── flow_loan_origination.json
    ├── dlp_policy.json
    └── environment_config.json
```

## License

Same as the rest of `mahi80/rbi` — ACP Enterprise license, see top-level `LICENSE`.
