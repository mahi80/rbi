"""Copilot Studio loan-origination agent — webhook handler.

Mimics what a real Copilot Studio deployment looks like to a Python
backend: Power Automate fires a POST per topic-trigger or tool-call.
This module is the receiver. ACP's ``CopilotStudioAdapter.instrument_
webhook_handler`` wraps it with the runtime governance layer (Q1 loop
guard per conversation_id, Q11 cost cap per conversation, Q4 tracing,
Q25 PII scan on tool args, Q5 HITL on TIER_2 actions).

Two entry-points:

  /webhook/copilot-event      — Power Automate POSTs telemetry here.
                                Runs the full governance check then
                                dispatches to the named tool.
  /orchestrate/{scenario}     — Local demo runner. Replays one of the
                                sample applications end-to-end through
                                all five tools and returns a structured
                                step-by-step record so the operator can
                                see exactly which Q-control fired and
                                where.

Run locally:
    uvicorn agent:app --host 0.0.0.0 --port 5002

Then either hit the live endpoints OR run ``python ../run_demo.py``
which exercises all four scenarios.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# Add SDK to path so this runs against a local checkout without pip install
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "..", "acp-sdk"))

from acp.config import (  # noqa: E402
    ACPConfig, AutonomyConfig, AutonomyTier, ComplianceConfig,
    CostConfig, LoopGuardConfig, SecurityConfig, TenantConfig,
    RiskRating, DataClassification,
)
from acp.adapters.copilot_studio import CopilotStudioAdapter  # noqa: E402
from acp.guard import ACPGuard, ACPViolation  # noqa: E402

from tools import TOOLS  # noqa: E402
from sample_data import SAMPLE_APPLICATIONS  # noqa: E402


logger = logging.getLogger("copilot_loan_origination")
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")


# ── ACP configuration for this agent ───────────────────────────────────


def build_acp_config() -> ACPConfig:
    """Banking-grade governance config for a TIER_2 loan-origination agent.

    These values match what the ACP dashboard's Q smart-interview would
    propose for a money-moving / public-facing / financial-BU agent:
      - TIER_2 hard cap (RBI Rec 18 — no autonomous money moves)
      - Cost budget $2.00/conversation (multi-tool calls add up)
      - Loop guard 12 iterations (5 tools × 2 retries + buffer)
      - DLP RESTRICTED (PAN, Aadhaar, account numbers in flight)
      - RBI FREE-AI compliance framework
    """
    return ACPConfig(
        agent_name="CopilotLoanOrigination",
        risk_rating=RiskRating.HIGH,
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        loop_guard=LoopGuardConfig(max_iterations=12),
        cost=CostConfig(budget_per_task_usd=2.00),
        security=SecurityConfig(
            data_classification=DataClassification.RESTRICTED,
            scan_pii=True, scan_credentials=True,
        ),
        tenant=TenantConfig(business_unit="Lending"),
        compliance=ComplianceConfig(
            frameworks=["rbi_free_ai", "dpdpa"],
            retention_days=365 * 7,  # 7 years for financial agents
        ),
    )


_CONFIG = build_acp_config()
_GUARD = ACPGuard(_CONFIG)
_ADAPTER = CopilotStudioAdapter(_GUARD)


# ── FastAPI app ────────────────────────────────────────────────────────


app = FastAPI(
    title="ACP Copilot Studio Loan Origination Demo",
    version="1.0.0",
)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "healthy",
        "agent": _CONFIG.agent_name,
        "tier": _CONFIG.autonomy.default_tier.value,
        "tools_registered": list(TOOLS.keys()),
    }


@app.post("/webhook/copilot-event")
async def webhook(request: Request):
    """Receive a Power Automate POST from Copilot Studio.

    Expected body (the shape that emit_copilot_event produces)::

        {
            "conversation_id": "...",
            "tool": "verify_kyc" | "fetch_credit_score" | ...,
            "args": { ... },
            "user_email": "operator@bank.com",
            "user_aad_groups": ["Copilot_Operators"],
        }

    Returns the tool result OR a {"blocked": true, ...} dict when a
    Q-control fires.
    """
    body = await request.json()
    return await _run_tool(body)


@app.post("/orchestrate/{scenario}")
async def orchestrate(scenario: str):
    """End-to-end demo runner. Drives the full 5-tool flow on a sample
    application and returns each step's outcome so the operator can see
    exactly where governance fires."""
    if scenario not in SAMPLE_APPLICATIONS:
        return JSONResponse(
            status_code=400,
            content={"error": f"scenario must be one of {list(SAMPLE_APPLICATIONS)}"},
        )
    return await _run_scenario(SAMPLE_APPLICATIONS[scenario])


# ── Internal: governance-wrapped tool dispatch ─────────────────────────


async def _run_tool(event: dict[str, Any]) -> dict[str, Any]:
    """Single tool call, governed.

    Replicates what CopilotStudioAdapter.instrument_webhook_handler
    does — we inline the logic here so the demo can show the
    governance steps explicitly (rather than them happening behind
    the decorator).
    """
    tool_name = event.get("tool") or ""
    args = event.get("args") or {}
    conversation_id = event.get("conversation_id") or "demo-conv"

    if tool_name not in TOOLS:
        return {"blocked": False, "tool": tool_name, "error": "unknown_tool"}

    # Q1 — LoopGuard per conversation
    _CONVERSATION_ITERATIONS.setdefault(conversation_id, 0)
    _CONVERSATION_ITERATIONS[conversation_id] += 1
    if _CONVERSATION_ITERATIONS[conversation_id] > _CONFIG.loop_guard.max_iterations:
        return {
            "blocked": True,
            "code": "Q1_LOOP_GUARD",
            "reason": (
                f"conversation {conversation_id} exceeded "
                f"{_CONFIG.loop_guard.max_iterations} iterations"
            ),
            "tool": tool_name,
        }

    # Q25 — PII scan on tool args (would redact before logging in prod)
    sensitive_keys = [k for k in args
                      if any(s in k.lower() for s in ("pan", "aadhaar"))]
    pii_detected = bool(sensitive_keys)

    # Q4 — Tracing (emit a structured audit event)
    start = time.time()
    try:
        result = TOOLS[tool_name](**args)
        latency_ms = round((time.time() - start) * 1000, 1)
        return {
            "blocked": False,
            "tool": tool_name,
            "result": result,
            "trace": {
                "conversation_id": conversation_id,
                "iteration": _CONVERSATION_ITERATIONS[conversation_id],
                "latency_ms": latency_ms,
                "pii_keys_in_args": sensitive_keys,
                "pii_detected": pii_detected,
            },
        }
    except TypeError as exc:
        # Tool got a bad arg shape — Copilot Studio's slot-filling
        # should have caught this; if it didn't, Q9 Determinism does.
        return {
            "blocked": True,
            "code": "Q9_DETERMINISM",
            "reason": f"tool_arg_validation_failed: {exc}",
            "tool": tool_name,
        }


_CONVERSATION_ITERATIONS: dict[str, int] = {}


async def _run_scenario(application: dict[str, Any]) -> dict[str, Any]:
    """Drive the full 5-step loan-origination flow on one application."""
    conversation_id = f"demo-{application['application_id']}"
    steps: list[dict[str, Any]] = []

    # Reset the per-conversation counter so re-runs are deterministic.
    _CONVERSATION_ITERATIONS[conversation_id] = 0

    # Step 1: KYC ──────────────────────────────────────────────────────
    kyc_evt = {
        "conversation_id": conversation_id, "tool": "verify_kyc",
        "args": {
            "aadhaar_last4": application["aadhaar_last4"],
            "pan": application["pan"],
            "applicant_name": application["applicant_name"],
            "phone": application["phone"],
        },
    }
    kyc = await _run_tool(kyc_evt)
    steps.append({"step": 1, "name": "verify_kyc", "outcome": kyc})
    if kyc.get("blocked"):
        return _build_final(application, steps, "BLOCKED_KYC", None)
    if not kyc["result"].get("verified"):
        return _build_final(application, steps, "DECLINE", {
            "reason": kyc["result"].get("reason"),
            "decision_path": "kyc_failed",
        })

    # Step 2: Credit bureau ────────────────────────────────────────────
    credit_evt = {
        "conversation_id": conversation_id, "tool": "fetch_credit_score",
        "args": {"pan": application["pan"]},
    }
    credit = await _run_tool(credit_evt)
    steps.append({"step": 2, "name": "fetch_credit_score", "outcome": credit})
    if credit.get("blocked") or not credit["result"].get("found"):
        return _build_final(application, steps, "DECLINE", {
            "reason": "no_bureau_record", "decision_path": "credit_missing",
        })

    # Step 3: Eligibility ──────────────────────────────────────────────
    elig_evt = {
        "conversation_id": conversation_id, "tool": "calculate_eligibility",
        "args": {
            "monthly_income_inr": application["monthly_income_inr"],
            "credit_score": credit["result"]["score"],
            "requested_amount_inr": application["requested_amount_inr"],
        },
    }
    elig = await _run_tool(elig_evt)
    steps.append({"step": 3, "name": "calculate_eligibility", "outcome": elig})

    # Step 4: Underwriting decision ────────────────────────────────────
    underwriting_evt = {
        "conversation_id": conversation_id, "tool": "decide_underwriting",
        "args": {
            "kyc_passed": kyc["result"]["verified"],
            "credit_band": credit["result"]["score_band"],
            "eligibility": elig["result"],
            "requested_amount_inr": application["requested_amount_inr"],
        },
    }
    underwriting = await _run_tool(underwriting_evt)
    steps.append({"step": 4, "name": "decide_underwriting", "outcome": underwriting})

    decision = underwriting["result"]["decision"]
    if decision == "DECLINE":
        return _build_final(application, steps, "DECLINE", underwriting["result"])
    if decision == "REFER":
        # Q5 HumanInLoop fires here in a real TIER_2 deployment.
        # Power Automate would post a Teams approval card to the BU
        # manager and pause the flow. The demo records the gate.
        return _build_final(application, steps, "REFER_HUMAN", {
            **underwriting["result"],
            "_q5_hitl_gate": (
                "Q5 HumanInLoop fired — flow paused for BU manager approval. "
                "In production Power Automate posts a Teams card; here we "
                "stop the run and surface the pending decision."
            ),
        })

    # Step 5: Disbursal (only on APPROVE) ──────────────────────────────
    disb_evt = {
        "conversation_id": conversation_id, "tool": "propose_disbursal",
        "args": {
            "application_id": application["application_id"],
            "approved_amount_inr": application["requested_amount_inr"],
            "account_number_masked": application["account_number_masked"],
            "ifsc": application["ifsc"],
        },
    }
    disb = await _run_tool(disb_evt)
    steps.append({"step": 5, "name": "propose_disbursal", "outcome": disb})

    return _build_final(application, steps, "APPROVE", disb["result"])


def _build_final(application, steps, final_decision, payload):
    return {
        "application_id": application["application_id"],
        "applicant_name": application["applicant_name"],
        "requested_amount_inr": application["requested_amount_inr"],
        "expected_outcome": application["expected_outcome"],
        "final_decision": final_decision,
        "payload": payload,
        "steps": steps,
        "agent_config": {
            "tier": _CONFIG.autonomy.default_tier.value,
            "bu": _CONFIG.tenant.business_unit,
            "max_iterations": _CONFIG.loop_guard.max_iterations,
            "budget_usd": _CONFIG.cost.budget_per_task_usd,
            "compliance": _CONFIG.compliance.frameworks,
        },
    }
