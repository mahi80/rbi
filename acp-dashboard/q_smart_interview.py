"""Q smart-interview state machine — Phases 1-3.

Drives a 3-5 question conversation between Q and the operator. The
frontend renders one question at a time as a chat bubble + quick-reply
pills + free-text fallback; on each user reply, it POSTs the running
turns to ``/api/ai/q/smart-interview`` and we either return the next
question or the synthesized config.

Stateless on the server (the frontend is the source of truth for the
``turns`` list + the chapter context); we just decide what to ask next
based on what's been answered so far.

Phase 3 makes the state machine chapter-aware. Each chapter has its own
question tree + synthesizer:

  chapter="onboard"             — onboarding wizard pre-fill (Phase 1+2)
  chapter="organization-setup"  — org config + BU starter set (Phase 3)

Onboarding question tree:

  Q1  one_liner            free text
  Q2  action_class         pills: inform / write / money
  Q3  is_swarm             pills: single / swarm           (Phase 2)
  Q4  subagent_count       pills: 2-3 / 4-7 / 8+           (Phase 2)
       (skipped if Q3 = single)
  Q5  is_public_facing     pills: public / internal
  Q6  volume               pills: low / medium / high
       (skipped if money — strict profile already locked, volume only
        affects cost headroom)

Organization-setup question tree:

  Q1  organization_name    free text
  Q2  industry             pills: bank / insurance / fintech / healthcare /
                                   manufacturing / tech / govt / other
  Q3  jurisdictions        pills: EU / India / US / UK / Multi-region
  Q4  primary_regulator    pills: RBI / SEC / FCA / ECB / FFIEC / Other

After the final required question we synthesize and return done=True.
"""
from __future__ import annotations

from typing import Any

import q_smart_synthesizer as _syn


# ── Question bank ───────────────────────────────────────────────────────
#
# Each entry has:
#   id            — stable key the frontend echoes back in the turns array
#   prompt        — what Q says
#   placeholder   — for free-text questions (input hint)
#   options       — for pill questions [{value, label, hint?}]
#   followup_for  — None on the first question; otherwise key of the
#                   previous answer that this question is the natural
#                   follow-up to (for breadcrumb display)

_QUESTIONS: dict[str, dict[str, Any]] = {
    "one_liner": {
        "id": "one_liner",
        "prompt": "What's this agent going to do, in one sentence?",
        "placeholder": "e.g. Process loan disbursements; Answer customer questions about products; Extract leads from inbound emails",
        "options": None,
        "kind": "text",
    },
    "action_class": {
        "id": "action_class",
        "prompt": "Will it take actions on behalf of the user, or only inform them?",
        "placeholder": None,
        "options": [
            {"value": "inform",
             "label": "Inform only",
             "hint": "Read data, answer questions, summarise — no writes."},
            {"value": "write",
             "label": "Write to systems",
             "hint": "Create/update records (CRM, tickets, emails, files) but no money."},
            {"value": "money",
             "label": "Move money",
             "hint": "Disbursements, transfers, payments, settlements. Strict profile."},
        ],
        "kind": "pill",
    },
    "is_swarm": {
        "id": "is_swarm",
        "prompt": "Single agent, or a swarm of sub-agents?",
        "placeholder": None,
        "options": [
            {"value": False,
             "label": "Single agent",
             "hint": "One process makes all the decisions and tool calls."},
            {"value": True,
             "label": "Swarm of sub-agents",
             "hint": "Multiple specialised agents (e.g. one for KYC, one for risk, one for disbursal). Bigger budget needed."},
        ],
        "kind": "pill",
    },
    "subagent_count": {
        "id": "subagent_count",
        "prompt": "Roughly how many sub-agents in the swarm?",
        "placeholder": None,
        "options": [
            {"value": 3,
             "label": "2-3 sub-agents",
             "hint": "Small swarm — workflow budget ~3-4× single-agent cost."},
            {"value": 5,
             "label": "4-7 sub-agents",
             "hint": "Medium swarm — workflow budget ~6-8× single-agent cost."},
            {"value": 9,
             "label": "8+ sub-agents",
             "hint": "Large swarm — workflow budget ~10×+ and budget-extension permitted."},
        ],
        "kind": "pill",
    },
    "is_public_facing": {
        "id": "is_public_facing",
        "prompt": "Public-facing (customers, anonymous users) or internal-only?",
        "placeholder": None,
        "options": [
            {"value": True,
             "label": "Public-facing",
             "hint": "Anyone on the internet can talk to it. Q29 Injection Firewall mandatory."},
            {"value": False,
             "label": "Internal only",
             "hint": "Behind SSO, only employees / authenticated users."},
        ],
        "kind": "pill",
    },
    "volume": {
        "id": "volume",
        "prompt": "Roughly, how much daily volume?",
        "placeholder": None,
        "options": [
            {"value": "low",
             "label": "Low",
             "hint": "< 100 calls/day. Tight cost cap."},
            {"value": "medium",
             "label": "Medium",
             "hint": "100–10 000 calls/day. Default cost headroom."},
            {"value": "high",
             "label": "High",
             "hint": "> 10 000 calls/day. Bigger budget + tighter rate limit."},
        ],
        "kind": "pill",
    },

    # ── Organization Setup question bank (Phase 3) ──
    "organization_name": {
        "id": "organization_name",
        "prompt": "What's your organisation called?",
        "placeholder": "e.g. ITC Limited; Acme Bank; Globex Insurance",
        "options": None,
        "kind": "text",
    },
    "industry": {
        "id": "industry",
        "prompt": "What industry are you in?",
        "placeholder": None,
        "options": [
            {"value": "bank",
             "label": "Banking",
             "hint": "Commercial bank, SFB, payments bank — RBI FREE-AI primary."},
            {"value": "nbfc",
             "label": "NBFC / lending",
             "hint": "Non-bank lender — RBI Master Direction on Digital Lending."},
            {"value": "insurance",
             "label": "Insurance",
             "hint": "Life / general / health insurance — IRDAI."},
            {"value": "fintech",
             "label": "Fintech",
             "hint": "Payments, wealth, lending tech — usually multi-regulator."},
            {"value": "healthcare",
             "label": "Healthcare",
             "hint": "Hospital / lab / pharma / health-tech — HIPAA + ABDM."},
            {"value": "manufacturing",
             "label": "Manufacturing",
             "hint": "Industrial / supply-chain — generally lighter regulation."},
            {"value": "tech",
             "label": "Tech / SaaS",
             "hint": "Software, AI, internet — privacy regs are the main pressure."},
            {"value": "govt",
             "label": "Government / public sector",
             "hint": "Central / state / PSU — sector-specific rules."},
            {"value": "other",
             "label": "Other",
             "hint": "Pick the closest match; you can refine BUs later."},
        ],
        "kind": "pill",
    },
    "jurisdictions": {
        "id": "jurisdictions",
        "prompt": "Where do your customers / operations live?",
        "placeholder": None,
        "options": [
            {"value": "india_only",
             "label": "India only",
             "hint": "DPDPA + RBI/SEBI/IRDAI rules. No EU AI Act exposure."},
            {"value": "eu_only",
             "label": "EU / EEA only",
             "hint": "GDPR + EU AI Act. Strictest privacy regime."},
            {"value": "us_only",
             "label": "US only",
             "hint": "Sector-specific (HIPAA, GLBA, FCRA). NIST AI RMF voluntary."},
            {"value": "uk_only",
             "label": "UK only",
             "hint": "UK GDPR + sectoral. EU AI Act doesn't bind, but watch."},
            {"value": "india_eu",
             "label": "India + EU",
             "hint": "Common combo — RBI + DPDPA + GDPR + EU AI Act."},
            {"value": "multi",
             "label": "Multi-region (3+)",
             "hint": "All major frameworks — pick stricter floor on each control."},
        ],
        "kind": "pill",
    },
    # ── Access Setup question bank (Phase 5b) ──
    "self_email": {
        # Hidden — frontend pre-fills with the signed-in user's email.
        # Never displayed in the UI; here for completeness only.
        "id": "self_email",
        "prompt": "(internal) What's your email?",
        "placeholder": None,
        "options": None,
        "kind": "text",
    },
    "organization_email_domain": {
        "id": "organization_email_domain",
        "prompt": "What's your company's primary email domain?",
        "placeholder": "e.g. yourcompany.com (no @ prefix needed)",
        "options": None,
        "kind": "text",
    },
    "access_model": {
        "id": "access_model",
        "prompt": "Who needs to be able to sign in to ACP?",
        "placeholder": None,
        "options": [
            {"value": "just_me",
             "label": "Just me — single-user mode",
             "hint": "Only your own account. Simplest setup."},
            {"value": "team",
             "label": "My team — list specific emails",
             "hint": "Curated list of 2-20 colleagues. Tightest control."},
            {"value": "domain",
             "label": "Whole company — anyone with @<our-domain>",
             "hint": "Domain-wide allow. Best for medium-large orgs already on Google Workspace / Microsoft 365."},
            {"value": "open",
             "label": "Open SSO — anyone with Google/MS sign-in",
             "hint": "No allowlist. Demo/dev only — never recommended for prod."},
        ],
        "kind": "pill",
    },
    "team_emails": {
        "id": "team_emails",
        "prompt": "Paste your team's emails — comma-separated.",
        "placeholder": "alice@yourcompany.com, bob@yourcompany.com, …",
        "options": None,
        "kind": "text",
    },
    "role_mode": {
        "id": "role_mode",
        "prompt": "How do you want to split admin / approval / submit duties?",
        "placeholder": None,
        "options": [
            {"value": "solo",
             "label": "I handle everything (one admin)",
             "hint": "You're admin; everyone else is a developer (can submit but not approve)."},
            {"value": "centralised",
             "label": "One admin + a CIO + everyone else submits",
             "hint": "Two-tier: admin handles platform, CIO does final policy approval."},
            {"value": "bu_split",
             "label": "Split by BU (each BU has a head)",
             "hint": "Lending head approves Lending agents only, etc. Best for multi-BU orgs."},
        ],
        "kind": "pill",
    },
    # ── AI Policy question bank (Phase 5c) ──
    "policy_scope": {
        "id": "policy_scope",
        "prompt": "Should this be one org-wide policy, or a separate policy per BU?",
        "placeholder": None,
        "options": [
            {"value": "org_wide",
             "label": "One org-wide policy",
             "hint": "Simpler — one document covers every agent. Most orgs start here."},
            {"value": "per_bu",
             "label": "Per-BU policy",
             "hint": "Each BU gets its own (Lending, Treasury, etc.). For orgs with very different AI use cases by BU."},
        ],
        "kind": "pill",
    },
    "tier3_appetite": {
        "id": "tier3_appetite",
        "prompt": "What's your appetite for fully-autonomous (TIER_3) agents?",
        "placeholder": None,
        "options": [
            {"value": "none",
             "label": "No TIER_3 anywhere",
             "hint": "Strictest — every agent must be supervised. Banking-grade."},
            {"value": "read_only",
             "label": "TIER_3 only on read-only flows",
             "hint": "Autonomous reads OK; any write needs supervision. Common middle ground."},
            {"value": "case_by_case",
             "label": "TIER_3 case-by-case with board approval",
             "hint": "Each TIER_3 agent goes through a separate board review. Most flexible."},
        ],
        "kind": "pill",
    },
    "hitl_threshold": {
        "id": "hitl_threshold",
        "prompt": "When must a human review an agent's action?",
        "placeholder": None,
        "options": [
            {"value": "all_writes",
             "label": "All writes",
             "hint": "Every state change queues for human approval. Strictest."},
            {"value": "financial_only",
             "label": "Financial transactions only",
             "hint": "Money flows queue; non-financial writes are auto-approved."},
            {"value": "high_value",
             "label": "High-value (>₹50,000) only",
             "hint": "Threshold-based: small writes auto, big ones queue."},
        ],
        "kind": "pill",
    },
    "pii_default": {
        "id": "pii_default",
        "prompt": "How should agents handle PII (PAN, Aadhaar, account numbers, etc.) in their memory?",
        "placeholder": None,
        "options": [
            {"value": "block",
             "label": "Block — refuse to store any PII",
             "hint": "Strictest. Agents simply can't remember PII across calls."},
            {"value": "redact",
             "label": "Redact — mask PII before storage",
             "hint": "Common default for finance: store '****1234' not the real number."},
            {"value": "allow_with_doc",
             "label": "Allow with documented justification",
             "hint": "Permitted on a per-agent basis with a written rationale on file."},
        ],
        "kind": "pill",
    },
    "primary_regulator": {
        "id": "primary_regulator",
        "prompt": "Which regulator is most likely to audit you first?",
        "placeholder": None,
        "options": [
            {"value": "rbi",
             "label": "RBI",
             "hint": "Reserve Bank of India — banks, NBFCs, payments."},
            {"value": "sebi",
             "label": "SEBI",
             "hint": "Securities and Exchange Board — brokers, AMCs, exchanges."},
            {"value": "irdai",
             "label": "IRDAI",
             "hint": "Insurance Regulatory and Development Authority."},
            {"value": "ec_ai_office",
             "label": "EU AI Office",
             "hint": "EU AI Act enforcement (Art 64–69)."},
            {"value": "ico",
             "label": "ICO (UK)",
             "hint": "UK data-protection regulator."},
            {"value": "ftc",
             "label": "FTC (US)",
             "hint": "US Federal Trade Commission — algorithmic-fairness focus."},
            {"value": "other",
             "label": "Other / multiple",
             "hint": "We'll add all the frameworks that fit your jurisdictions."},
        ],
        "kind": "pill",
    },
}


# ── State machine ───────────────────────────────────────────────────────


def _turns_to_answers(turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Collapse the turns list into an answer dict the synthesizer eats."""
    answers: dict[str, Any] = {}
    for t in turns or []:
        qid = t.get("question_id")
        ans = t.get("answer")
        if qid:
            answers[qid] = ans
    return answers


def _next_step_onboard(answers: dict[str, Any]) -> dict[str, Any]:
    """Onboarding chapter question tree (Phase 1+2)."""
    if not answers.get("one_liner"):
        return {"done": False, "question": _QUESTIONS["one_liner"]}
    if "action_class" not in answers:
        return {"done": False, "question": _QUESTIONS["action_class"]}
    if "is_swarm" not in answers:
        return {"done": False, "question": _QUESTIONS["is_swarm"]}
    if answers.get("is_swarm") and "subagent_count" not in answers:
        return {"done": False, "question": _QUESTIONS["subagent_count"]}
    if "is_public_facing" not in answers:
        return {"done": False, "question": _QUESTIONS["is_public_facing"]}
    if answers.get("action_class") != "money" and "volume" not in answers:
        return {"done": False, "question": _QUESTIONS["volume"]}
    result = _syn.synthesize(answers)
    return {"done": True, "result": result, "answers": answers}


def _next_step_org_setup(answers: dict[str, Any]) -> dict[str, Any]:
    """Organization Setup chapter question tree (Phase 3)."""
    if not answers.get("organization_name"):
        return {"done": False, "question": _QUESTIONS["organization_name"]}
    if "industry" not in answers:
        return {"done": False, "question": _QUESTIONS["industry"]}
    if "jurisdictions" not in answers:
        return {"done": False, "question": _QUESTIONS["jurisdictions"]}
    if "primary_regulator" not in answers:
        return {"done": False, "question": _QUESTIONS["primary_regulator"]}
    result = _syn.synthesize_organization(answers)
    return {"done": True, "result": result, "answers": answers}


def _next_step_ai_policy(answers: dict[str, Any]) -> dict[str, Any]:
    """AI Policy chapter question tree (Phase 5c).

    Produces a draft AIPolicyModel row covering scope, risk appetite,
    HITL threshold, and PII handling. The synthesized body_md is enough
    for an initial board read; operator edits before submitting for
    board approval (which flips status to 'board_approved' and
    satisfies R001 NO_POLICY_EXISTS).

    `jurisdictions` is provided implicitly by the frontend from the
    org draft (if available) — it doesn't need to be re-asked since
    the org-setup interview already pinned it.
    """
    if "policy_scope" not in answers:
        return {"done": False, "question": _QUESTIONS["policy_scope"]}
    if "tier3_appetite" not in answers:
        return {"done": False, "question": _QUESTIONS["tier3_appetite"]}
    if "hitl_threshold" not in answers:
        return {"done": False, "question": _QUESTIONS["hitl_threshold"]}
    if "pii_default" not in answers:
        return {"done": False, "question": _QUESTIONS["pii_default"]}
    result = _syn.synthesize_ai_policy(answers)
    return {"done": True, "result": result, "answers": answers}


def _next_step_access_setup(answers: dict[str, Any]) -> dict[str, Any]:
    """Access Setup chapter question tree (Phase 5b).

    Produces drafts for BOTH ``login_allowlist`` (alembic 047 — who can
    sign in) and ``user_role_mapping`` (alembic 045 — what role they
    have once in). The frontend bulk-applies both via the existing
    /api/admin/login-allowlist + /api/admin/users endpoints.

    self_email is provided implicitly by the frontend (from the auth
    context); we accept whatever the user is — admin / cio / bu_head /
    developer — since by definition they've already signed in. If the
    front-end forgets to set it, we fall back to a placeholder that
    the operator must edit on the form.
    """
    if not answers.get("organization_email_domain"):
        return {"done": False, "question": _QUESTIONS["organization_email_domain"]}
    if "access_model" not in answers:
        return {"done": False, "question": _QUESTIONS["access_model"]}
    if answers.get("access_model") == "team" and not answers.get("team_emails"):
        return {"done": False, "question": _QUESTIONS["team_emails"]}
    if "role_mode" not in answers:
        return {"done": False, "question": _QUESTIONS["role_mode"]}
    result = _syn.synthesize_access_setup(answers)
    return {"done": True, "result": result, "answers": answers}


_CHAPTER_HANDLERS = {
    "onboard": _next_step_onboard,
    "organization-setup": _next_step_org_setup,
    "access-setup": _next_step_access_setup,
    "ai-policy": _next_step_ai_policy,
}


def next_step(
    turns: list[dict[str, Any]],
    chapter: str = "onboard",
) -> dict[str, Any]:
    """Return either the next question to ask, or the synthesized config.

    ``chapter`` selects which question tree + synthesizer to drive. Defaults
    to "onboard" for backward compat with Phase 1+2 callers.

    Response shape:
        {"done": False, "question": {...}}   # ask this next
        {"done": True,  "result":   {...}}   # synthesizer output
        {"done": True,  "result":   {"blocked": True, ...}}   # hard refuse
    """
    handler = _CHAPTER_HANDLERS.get(chapter)
    if handler is None:
        # Unknown chapter — return done with an empty result rather than
        # raising. The frontend handles this by falling back to the
        # standard chapter view.
        return {
            "done": True,
            "result": {
                "blocked": False,
                "profile": None,
                "proposed_config": {},
                "reasoning": [],
                "error": f"Smart interview not available for chapter '{chapter}'",
            },
        }
    answers = _turns_to_answers(turns)
    return handler(answers)


def list_questions(chapter: str = "onboard") -> list[dict[str, Any]]:
    """Return the question bank as an ordered list for a chapter — useful
    for tests and for the frontend to know the total count for a
    progress bar."""
    if chapter == "onboard":
        keys = ("one_liner", "action_class", "is_swarm", "subagent_count",
                "is_public_facing", "volume")
    elif chapter == "organization-setup":
        keys = ("organization_name", "industry", "jurisdictions",
                "primary_regulator")
    elif chapter == "access-setup":
        keys = ("organization_email_domain", "access_model",
                "team_emails", "role_mode")
    elif chapter == "ai-policy":
        keys = ("policy_scope", "tier3_appetite", "hitl_threshold",
                "pii_default")
    else:
        keys = ()
    return [_QUESTIONS[k] for k in keys if k in _QUESTIONS]
