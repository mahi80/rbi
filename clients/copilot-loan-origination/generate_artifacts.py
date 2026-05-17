"""Generate Copilot Studio import artifacts.

In a real bank deployment the customer takes the JSON files from
``artifacts/`` and imports them into:
  - Copilot Studio (governance topic, escalation topic)
  - Power Automate (approval flow definition)
  - Power Platform Admin Center (DLP policy + environment config)

Run once and commit the output, or run on every CI pass to detect
config drift.

    python generate_artifacts.py [--out-dir artifacts]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

# Force UTF-8 stdout — Windows cp1252 chokes on the → / ₹ symbols below.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "src"))
sys.path.insert(0, str(_HERE.parent.parent / "acp-sdk"))

from agent import _ADAPTER, _CONFIG, _GUARD  # noqa: E402


def loan_origination_topic() -> dict:
    """Loan-origination topic — the actual conversational flow.

    Copilot Studio reads this to wire up the slot-filling (collects
    PAN, Aadhaar last 4, income, requested amount, IFSC) then invokes
    the Power Automate flow that POSTs to ``/webhook/copilot-event``.
    """
    return {
        "topicName": "LoanOrigination",
        "description": "Personal-loan origination flow with ACP governance.",
        "triggerPhrases": [
            "I want a personal loan",
            "Apply for a loan",
            "Check my loan eligibility",
        ],
        "slots": [
            {"name": "applicant_name", "type": "string", "required": True,
             "prompt": "What's your full name as on PAN?"},
            {"name": "pan", "type": "string", "required": True,
             "prompt": "Please share your PAN.",
             "validation": "^[A-Z]{5}[0-9]{4}[A-Z]$",
             "pii_classification": "RESTRICTED"},
            {"name": "aadhaar_last4", "type": "string", "required": True,
             "prompt": "Last 4 digits of your Aadhaar.",
             "validation": "^[0-9]{4}$",
             "pii_classification": "RESTRICTED"},
            {"name": "monthly_income_inr", "type": "number", "required": True,
             "prompt": "Your monthly take-home income in rupees."},
            {"name": "requested_amount_inr", "type": "number", "required": True,
             "prompt": "How much do you want to borrow?"},
            {"name": "ifsc", "type": "string", "required": True,
             "prompt": "Bank IFSC where the loan should be disbursed.",
             "validation": "^[A-Z]{4}0[A-Z0-9]{6}$"},
            {"name": "account_number_masked", "type": "string", "required": True,
             "prompt": "Your bank account number (we'll mask all but the last 4).",
             "pii_classification": "CONFIDENTIAL"},
        ],
        "actions": [
            {
                "type": "InvokeFlow",
                "name": "RunLoanOriginationFlow",
                "flowName": "ACP_Loan_Origination_Flow",
                "inputs": {"slots": "{Topic.AllSlots}"},
            },
            {
                "type": "Condition",
                "condition": "RunLoanOriginationFlow.final_decision == 'APPROVE'",
                "trueBranch": "ConfirmDisbursal",
                "falseBranch": "RouteByDecision",
            },
            {
                "type": "Message",
                "name": "ConfirmDisbursal",
                "text": (
                    "🎉 Loan approved! ₹{flow.amount_inr:,} will be credited "
                    "to {flow.account_masked} on {flow.expected_credit_time}. "
                    "Sanction letter: {flow.sanction_letter_url}"
                ),
            },
            {
                "type": "Action",
                "name": "RouteByDecision",
                "actionType": "switch",
                "expression": "{flow.final_decision}",
                "cases": {
                    "DECLINE": "DeclineMessage",
                    "REFER_HUMAN": "EscalateToManager",
                },
            },
        ],
        "acpGovernance": {
            "tier": _CONFIG.autonomy.default_tier.value,
            "loopGuard": _CONFIG.loop_guard.max_iterations,
            "budgetUsd": _CONFIG.cost.budget_per_task_usd,
            "controls": ["Q1", "Q4", "Q5", "Q11", "Q25", "Q26", "Q32", "Q36"],
        },
    }


def power_automate_loan_flow() -> dict:
    """The flow Power Automate runs to drive the 5-tool pipeline.

    Each HTTP step posts to ``/webhook/copilot-event`` so the ACP
    runtime governance fires per tool.
    """
    webhook = "{env.ACP_WEBHOOK_BASE_URL}/webhook/copilot-event"
    return {
        "flowName": "ACP_Loan_Origination_Flow",
        "trigger": "copilot_studio_action",
        "steps": [
            {
                "name": f"step_{i + 1}_{tool}",
                "type": "Http",
                "method": "POST",
                "url": webhook,
                "body": {
                    "tool": tool,
                    "args": "{steps.previous.outputs}",
                    "conversation_id": "{trigger.conversation_id}",
                    "user_email": "{trigger.user_email}",
                    "user_aad_groups": "{trigger.user_aad_groups}",
                },
                "onBlocked": "RouteByGovernanceBlock",
            }
            for i, tool in enumerate([
                "verify_kyc", "fetch_credit_score", "calculate_eligibility",
                "decide_underwriting", "propose_disbursal",
            ])
        ] + [
            {
                "name": "RouteByGovernanceBlock",
                "type": "Condition",
                "condition": "previous.blocked == true",
                "trueAction": "TransferToManager",
                "falseAction": "Continue",
            },
            {
                "name": "TransferToManager",
                "type": "Teams_Approval",
                "approvers": ["{manager_of_Lending}"],
                "title": "Loan application requires manual review",
                "details": "Block code: {previous.code}. Reason: {previous.reason}",
            },
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=str(_HERE / "artifacts"))
    args = parser.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    artifacts = {
        "topic_governance.json": _ADAPTER.generate_governance_topic(),
        "topic_escalation.json": _ADAPTER.generate_escalation_topic(),
        "topic_loan_origination.json": loan_origination_topic(),
        "flow_approval.json": _ADAPTER.get_approval_flow_definition(),
        "flow_loan_origination.json": power_automate_loan_flow(),
        "dlp_policy.json": _ADAPTER.get_dlp_policy(),
        "environment_config.json": _ADAPTER.get_environment_config(),
    }
    for name, payload in artifacts.items():
        path = out / name
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"  wrote {path}")
    print(f"\nGenerated {len(artifacts)} artifacts → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
