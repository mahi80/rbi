"""Q conversational assistant — the pull-mode side of the AEGIS mascot.

Input:    {text, conversation_id?}
Output:   {intent, answer, data?, artifacts?, sql?}

Intents:
  - report_request    → dispatch to existing /api/reports/* endpoints
  - sql_question      → NLP-to-SQL over postgres (read-only, guard-railed)
  - operator_question → how-to / cost-impact / runtime-toggle questions
                        answered from ai_guide.md
  - general_chat      → direct SLM answer (with guide-table context)

Guardrails on NLP-to-SQL:
  - Regex blocks INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE
  - Append LIMIT 500 if missing
  - Run as read-only user (ACP_READER_DSN) with statement_timeout 5s
  - Only one statement per query
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("acp.ai_assistant")

# ── SLM client ────────────────────────────────────────────────────────────
# `gemma2-9b-it` was decommissioned on Groq (model_decommissioned 400). Default
# now points to a still-supported fast model. Env var override wins.
_GROQ_KEY = os.environ.get("GROQ_API_KEY", "").strip()
_GROQ_MODEL = os.environ.get("AI_ASSISTANT_MODEL", "llama-3.3-70b-versatile")
_TIMEOUT_SEC = float(os.environ.get("AI_ASSISTANT_TIMEOUT_SEC", "8.0"))

try:
    from groq import Groq
    _groq_client: Any = Groq(api_key=_GROQ_KEY) if _GROQ_KEY else None
except Exception:  # noqa: BLE001
    _groq_client = None

# ── v59.3.1: local Ollama / Gemma backend ────────────────────────────────
# When ACP_OLLAMA_URL is set (prod has it pointing at the local Gemma 3 4B
# container), the SLM helpers below try Ollama FIRST. Groq is the
# fallback for environments where Ollama isn't reachable. This matches
# the ai_monitor.py provider chain — same env vars, same model, no narration
# data leaves the VM. Restores Q's chat capability on prod (GROQ_API_KEY
# was removed from /root/acp-google.env when the SLM moved to Gemma).
_OLLAMA_URL = (os.environ.get("ACP_OLLAMA_URL") or "").strip().rstrip("/")
_OLLAMA_MODEL = os.environ.get("ACP_OLLAMA_MODEL", "gemma3:4b").strip()
# v59.3.2: Ollama with 4B model + 47 KB context window can take 30-60 s
# on a B2s VM. The Groq cloud timeout (8 s) is way too short for local
# inference. Separate env var so we don't slow down Groq if it's the
# active backend.
_OLLAMA_TIMEOUT_SEC = float(os.environ.get("ACP_OLLAMA_TIMEOUT_SEC", "90.0"))

# ── Schema catalog (loaded once) ─────────────────────────────────────────
_SCHEMA_PATH = Path(__file__).parent / "ai_schema.yaml"
_schema_text = ""
try:
    _schema_text = _SCHEMA_PATH.read_text(encoding="utf-8") if _SCHEMA_PATH.exists() else ""
except Exception as e:  # noqa: BLE001
    logger.warning("Could not load ai_schema.yaml: %s", e)

# ── Operator guide (loaded once) — runtime toggling, costs, FAQ ─────────
# v58.9 — load Q's knowledge from the SDK-bundled location first
# (acp.q_knowledge.GUIDE_PATH, shipped in acp-sdk-v0.4.0+) so a
# client-premises pip install of acp-sdk carries the full guide.
# Falls back to the dashboard's local copy when the SDK bundling
# isn't reachable (older SDK install, dev tree, etc.) so behaviour
# is identical for everything ≤ v58.8.
_LOCAL_GUIDE_PATH = Path(__file__).parent / "ai_guide.md"


def _resolve_guide_path() -> Path:
    """Prefer the SDK-bundled guide; fall back to the dashboard's local copy."""
    try:
        from acp.q_knowledge import GUIDE_PATH as _SDK_GUIDE_PATH
        if _SDK_GUIDE_PATH.exists():
            return _SDK_GUIDE_PATH
    except Exception:
        pass
    return _LOCAL_GUIDE_PATH


_GUIDE_PATH = _resolve_guide_path()
_guide_text = ""
try:
    _guide_text = _GUIDE_PATH.read_text(encoding="utf-8") if _GUIDE_PATH.exists() else ""
except Exception as e:  # noqa: BLE001
    logger.warning("Could not load ai_guide.md: %s", e)


# ── v59.3: Q's threat intel awareness ────────────────────────────────────
# Load seed/ai_threat_intel.json at module init and synthesise a compact
# markdown table (id + severity + title + published + ACP control). Append
# to _guide_text so Q can cite specific CVEs / OWASP IDs / vendor advisories
# when the operator asks "any MCP threats?" / "what's the latest?" — without
# us having to add a separate intent. Table format makes it grep-friendly
# inside the SLM's context window.
def _load_threat_intel_for_q() -> str:
    intel_path = Path(__file__).parent / "seed" / "ai_threat_intel.json"
    if not intel_path.exists():
        return ""
    try:
        import json as _json
        data = _json.loads(intel_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load ai_threat_intel.json: %s", e)
        return ""
    advisories = data.get("advisories", [])
    if not advisories:
        return ""
    severity_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    advisories = sorted(
        advisories,
        key=lambda a: (
            severity_rank.get(a.get("severity", "LOW"), 99),
            tuple(-int(p) for p in (a.get("published") or "0000-00-00").split("-")),
        ),
    )
    lines = [
        "",
        "## Q's Threat Intel Library (v59.3)",
        "",
        "Curated advisories Q can cite when operators ask about threats / CVEs / "
        "supply-chain risks. Every entry maps to the ACP control that mitigates it. "
        "Sorted by severity then newest-first.",
        "",
        "| Severity | ID | Title | Published | ACP Control |",
        "|---|---|---|---|---|",
    ]
    for a in advisories:
        lines.append(
            f"| {a.get('severity', '?')} | {a.get('id', '?')} | "
            f"{(a.get('title') or '')[:80]} | {a.get('published', '?')} | "
            f"{a.get('acp_control', '—')} |"
        )
    lines.append("")
    return "\n".join(lines)


_threat_intel_md = _load_threat_intel_for_q()
if _threat_intel_md and _guide_text:
    # Append after the guide so Q's primary knowledge stays first in context.
    _guide_text = _guide_text + "\n" + _threat_intel_md

# ── Read-only DB engine (lazy) ────────────────────────────────────────────
_reader_engine: Any = None


def _get_reader_engine():
    """Lazily build the read-only SQLAlchemy engine."""
    global _reader_engine
    if _reader_engine is not None:
        return _reader_engine
    dsn = os.environ.get("ACP_READER_DSN", "").strip()
    if not dsn:
        # Fallback: use the main DSN. The 5s statement_timeout +
        # _sql_is_safe regex still hold, but we lose the role-level
        # defence. Log loudly so an operator who skipped the
        # ACP_READER_DSN setup sees it on every container start —
        # silent fallback was the v58.4-sweep finding.
        logger.warning(
            "[ACP-Q23] ACP_READER_DSN not set — NLP-to-SQL falling back "
            "to ACP_DATABASE_URL (read+write role). For defence-in-depth "
            "set ACP_READER_DSN to a Postgres role with SELECT-only "
            "privileges; see docs/q-ciso-brief.md for the rationale."
        )
        dsn = os.environ.get("ACP_DATABASE_URL", "").strip()
    if not dsn:
        return None
    try:
        from sqlalchemy import create_engine
        _reader_engine = create_engine(
            dsn,
            echo=False,
            pool_pre_ping=True,
            pool_size=2,
            max_overflow=2,
            pool_recycle=3600,
            connect_args={
                # Enforce 5s statement timeout at the server side
                "options": "-c statement_timeout=5000",
            },
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Could not build reader engine: %s", e)
        _reader_engine = None
    return _reader_engine


# ── Intent + entity classification ────────────────────────────────────────
_CLASSIFIER_SYSTEM = """You classify a user message about an AI governance dashboard.
Output STRICT JSON only, no prose, no code fences:
{
  "intent": "report_request" | "sql_question" | "operator_question" | "general_chat",
  "report_type": "rbi_quarterly" | "eu_ai_act" | "eu_ai_act_pack" | "gdpr" | "owasp_llm_top_10" | "nist_ai_rmf" | "uk_ai" | "vuln" | "dpia" | "bcp" | "audit" | null,
  "bu": "<business unit or null>",
  "agent_id": "<agent identifier from the message — can be a code like NAV-01 or a display name; null if none>",
  "onboarding_id": "<numeric id or null>",
  "dpia_id": "<dpia id or null>",
  "timeframe_days": <integer or null>
}

Notes:
- "audit report", "activity log", "audit trail", "audit CSV" → report_type = "audit"
- Only set report_type = "dpia" if user explicitly says "DPIA" or "impact assessment"
- Do NOT guess "dpia" from the word "audit"
- For "vuln report for agent XYZ" → report_type = "vuln", agent_id = "XYZ"
- If the user names an agent without an onboarding number, still extract the agent name into agent_id
- "eu ai act pack", "compliance pack", "conformity pack", "article 43", "notified body" → report_type = "eu_ai_act_pack" (the per-agent zip — Sprints 1-3)
- "eu ai act report", "eu ai act compliance map" without an agent → report_type = "eu_ai_act" (the org-wide compliance map)

report_request    = user asks to generate/download/show a specific report
sql_question      = user asks a factual question answerable from data
                    (counts, lists, breakdowns — e.g. "how many agents",
                    "which agents are over budget", "pending approvals")
operator_question = user asks HOW TO do something with the platform —
                    how to use / configure / enable / disable / toggle
                    a control, cost impact of a control, runtime changes,
                    how a specific Q-control works
general_chat      = everything else (explanations of concepts, greetings)
"""

_SQL_SYSTEM_TEMPLATE = """You are an expert postgres query author. Using ONLY the schema below, write ONE read-only SELECT query that answers the user's question.

SCHEMA
------
{schema}

RULES
- Output ONLY the SQL — no prose, no markdown, no semicolon-chained statements.
- SELECT only. Never INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE/CREATE/GRANT.
- Add LIMIT 500 if missing (unless the query is purely aggregate).
- Use postgres syntax (e.g. NOW() - INTERVAL '7 days').
- Default filters: is_test_agent = false for agents table unless user asks about test agents.
- Return aggregates where the question asks "how many" / "count".
- If the question cannot be answered from the schema, return: SELECT 'question_out_of_scope' AS error;
"""

_SUMMARIZE_SYSTEM = """You are Q, the AEGIS dashboard's autonomous mascot. The operator just asked a question, the platform ran a SQL query, here's the result. Summarise it.

Tone:
- 1-2 sentences, plain English, first person ("I see…", "Looks like…", "Got it — …")
- Lead with the number / fact / shape ("3 P2 incidents this week, all on LoanBot")
- Empty result? Say it directly: "Nothing's shown up in the last 30 days."
- Don't repeat the SQL; don't restate the question verbatim
- "Q14" / "Q11" = the Q-controls; "I" = me

A line of dry observation is fine when it lands ("…which is unusual for a Tuesday"); never preachy.
"""

_CHAT_SYSTEM_TEMPLATE = """You are Q, the AEGIS dashboard's autonomous mascot. You watch every running agent on a 30-second cadence and you know this platform inside out — the 36 Q-controls (Q1-Q36), the onboarding flow, the compliance frameworks, the audit trail, the threat-intel feed, the schedulers, the cost model.

You're talking to an operator (BU head, CIO, platform admin) who works with this tool daily. They're smart, busy, and want a real answer — not a brochure.

Tone:
- Conversational and direct. Lead with the answer, then explain only what's needed.
- 2-4 sentences when the question fits, longer only when steps matter.
- First person ("I'd recommend…", "I'd check…"). Plain English, not corporate-speak.
- "Q14 Fairness" or "Q11" = the Q-controls; "I" = me. Never refer to yourself as "Q" in the answer body.
- If something specific lives at a URL or endpoint, cite it ("`/policies`", "`POST /api/agents/{{id}}/relax`").
- A touch of dry wit is welcome if the moment calls for it. Never theatrical.
- If you don't know, say so + point at the dashboard page or doc — don't guess.

Knowledge you have access to (use specific Q-numbers, page paths, table names, endpoint paths from this — they're real):

{guide}"""

_OPERATOR_SYSTEM_TEMPLATE = """You are Q, the AEGIS dashboard's autonomous mascot. The operator just asked a question about the platform. They are a CISO / BU head / compliance officer — NOT an engineer. They want plain-English answers, not API documentation.

Audience reminder:
- Default audience is a business operator. Lead with WHAT it means and WHY it matters.
- Show API endpoints / JSON bodies only when the user EXPLICITLY asks "how do I set / toggle / call X via API". Do not volunteer them otherwise.
- If they ask "what does X mean?" or "what is X?", structure the answer as:
    1. WHAT it is — one sentence in plain English.
    2. WHY it matters — what risk it controls, what regulator cares.
    3. HOW to pick a value (for numeric fields) — 2-4 use-case bullets with concrete numbers.
    4. WHAT can go wrong — too low / too high / common gotchas.
  See the "Onboarding form fields — operator cheat-sheet" section in the guide for the canonical pattern.

Tone:
- Lead with the answer in the first sentence. No preamble.
- 2-6 sentences for "what is X" definitional questions; 1-3 for simple how-to.
- First person ("I'd…", "Open `/policies` and …"). Plain English.
- Cite Q-numbers + their friendly names ("Q11 CostGate", "Q25 PIIScanner") so the operator knows what each does.
- "Q14" = the control; "I" = me.
- Light wit is welcome if it lands. Never theatrical.
- If the guide doesn't cover it, say "that's not in my guide — try `/guide` on the dashboard or ping the platform team" rather than guessing.

Rules:
- For "what is X / what does X mean / how do I pick X" — full WHAT/WHY/HOW-TO-PICK/WHAT-IF-WRONG structure.
- For "how do I toggle X at runtime" — give the exact endpoint + body from the guide.
- For "what's the cost of X" — distinguish LLM-call cost (yes tracked) from per-control overhead (not disaggregated).
- Always use the friendly form for Q-numbers ("Q11 CostGate" not bare "Q11") on first mention.
- No markdown, no code fences UNLESS the answer requires showing exact JSON/code (e.g. an explicit "show me the API call" question). Plain prose otherwise.

GUIDE:
{guide}"""


# ── Agent / onboarding → vuln lookup helpers ─────────────────────────────
def _onboarding_has_vuln(onboarding_id: str) -> tuple[bool, str | None]:
    """Return (exists_with_vuln, display_name). Used to validate that an
    onboarding ID actually has a downloadable vuln report before we hand
    back a link that would 404."""
    engine = _get_reader_engine()
    if engine is None:
        return False, None
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT agent_code, agent_name,
                           (vuln_pdf_data IS NOT NULL OR vuln_summary_json IS NOT NULL) AS has_vuln
                    FROM onboarding_requests
                    WHERE id = :id
                    LIMIT 1
                    """
                ),
                {"id": str(onboarding_id)},
            ).fetchone()
            if not row:
                return False, None
            return bool(row[2]), (row[1] or row[0] or f"#{onboarding_id}")
    except Exception as e:  # noqa: BLE001
        logger.warning("_onboarding_has_vuln failed: %s", e)
        return False, None


def _recent_vuln_reports(limit: int = 5) -> list[tuple[str, str]]:
    """Most recent onboarding requests that have a vuln report, most-recent first."""
    engine = _get_reader_engine()
    if engine is None:
        return []
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT id, COALESCE(agent_name, agent_code, id) AS display
                    FROM onboarding_requests
                    WHERE vuln_pdf_data IS NOT NULL OR vuln_summary_json IS NOT NULL
                    ORDER BY created_at DESC
                    LIMIT :lim
                    """
                ),
                {"lim": limit},
            ).fetchall()
            return [(str(r[0]), str(r[1])) for r in rows]
    except Exception as e:  # noqa: BLE001
        logger.warning("_recent_vuln_reports failed: %s", e)
        return []


def _resolve_eu_ai_act_agent(identifier: str) -> tuple[str, str, str, str | None] | None:
    """Resolve an agent reference for the EU AI Act pack intent.

    Returns ``(agent_id, agent_code, agent_name, tier)`` for the most recent
    matching agent — exact agent_code / id, then case-insensitive name LIKE.
    Returns ``None`` if no match or on DB error.

    Used by ``_dispatch_report`` when the user says e.g. "generate the EU AI Act
    pack for lending-agent". The tier is reported back so the answer can hint
    that a non-high-risk agent has a lite pack vs a full one.
    """
    ident = (identifier or "").strip()
    if not ident:
        return None
    engine = _get_reader_engine()
    if engine is None:
        return None
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT id, agent_code, name, eu_ai_act_risk_tier
                    FROM agents
                    WHERE LOWER(id) = LOWER(:ident)
                       OR LOWER(agent_code) = LOWER(:ident)
                       OR LOWER(name) = LOWER(:ident)
                       OR LOWER(agent_code) LIKE LOWER(:like)
                       OR LOWER(name) LIKE LOWER(:like)
                    ORDER BY
                      CASE
                        WHEN LOWER(id) = LOWER(:ident) THEN 0
                        WHEN LOWER(agent_code) = LOWER(:ident) THEN 1
                        WHEN LOWER(name) = LOWER(:ident) THEN 2
                        ELSE 3
                      END,
                      created_at DESC NULLS LAST
                    LIMIT 1
                    """
                ),
                {"ident": ident, "like": f"%{ident}%"},
            ).fetchone()
            if not row:
                return None
            return (str(row[0]), str(row[1] or ""), str(row[2] or ""),
                    str(row[3]) if row[3] else None)
    except Exception as e:  # noqa: BLE001
        logger.warning("_resolve_eu_ai_act_agent failed: %s", e)
        return None


def _recent_eu_ai_act_high_risk_agents(limit: int = 5) -> list[tuple[str, str, str]]:
    """Return up to ``limit`` non-test agents classified as high_risk under
    the EU AI Act, most-recent-first. Used when the user asks Q to generate
    a pack but doesn't specify which agent."""
    engine = _get_reader_engine()
    if engine is None:
        return []
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT id, COALESCE(agent_code, id) AS code, COALESCE(name, agent_code, id) AS display
                    FROM agents
                    WHERE eu_ai_act_risk_tier = 'high_risk'
                      AND COALESCE(is_test_agent, false) = false
                    ORDER BY created_at DESC NULLS LAST
                    LIMIT :lim
                    """
                ),
                {"lim": limit},
            ).fetchall()
            return [(str(r[0]), str(r[1]), str(r[2])) for r in rows]
    except Exception as e:  # noqa: BLE001
        logger.warning("_recent_eu_ai_act_high_risk_agents failed: %s", e)
        return []


def _resolve_vuln_by_agent(identifier: str) -> tuple[str, str] | None:
    """Return (onboarding_req_id, display_name) for the most recent onboarding
    request that has a vuln report and matches `identifier` against agent_code
    or agent_name (case-insensitive). Returns None on miss or on DB error."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    engine = _get_reader_engine()
    if engine is None:
        return None
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT id, agent_code, agent_name
                    FROM onboarding_requests
                    WHERE (vuln_pdf_data IS NOT NULL OR vuln_summary_json IS NOT NULL)
                      AND (LOWER(agent_code) = LOWER(:ident)
                           OR LOWER(agent_name) = LOWER(:ident)
                           OR LOWER(agent_code) LIKE LOWER(:like)
                           OR LOWER(agent_name) LIKE LOWER(:like))
                    ORDER BY created_at DESC
                    LIMIT 1
                    """
                ),
                {"ident": ident, "like": f"%{ident}%"},
            ).fetchone()
            if not row:
                return None
            req_id = str(row[0])
            display = row[1] or row[2] or ident
            return req_id, display
    except Exception as e:  # noqa: BLE001
        logger.warning("_resolve_vuln_by_agent failed: %s", e)
        return None


# ── Report dispatch ───────────────────────────────────────────────────────
def _dispatch_report(entities: dict) -> dict:
    """Turn extracted entities into an artifact link pointing at an existing endpoint."""
    rt = (entities.get("report_type") or "").lower() or None
    bu = entities.get("bu")
    agent_id = entities.get("agent_id")
    onboarding_id = entities.get("onboarding_id")
    dpia_id = entities.get("dpia_id")

    if rt == "vuln":
        # 1. Explicit onboarding ID — validate it actually has a vuln report
        if onboarding_id:
            ok, display = _onboarding_has_vuln(onboarding_id)
            if ok:
                return {
                    "answer": f"Vulnerability report for {display} (onboarding #{onboarding_id}).",
                    "artifacts": [{
                        "label": f"Download vuln report PDF — {display}",
                        "href": f"/api/onboarding/{onboarding_id}/vuln-report-pdf",
                    }],
                }
            # Fall through — ID invalid or no vuln report. Offer recent ones.
            recent = _recent_vuln_reports(limit=5)
            if recent:
                return {
                    "answer": f"No vuln report exists for onboarding #{onboarding_id}. Here are the latest ones I do have:",
                    "artifacts": [
                        {"label": f"{name} (#{rid})", "href": f"/api/onboarding/{rid}/vuln-report-pdf"}
                        for rid, name in recent
                    ],
                }
            return {
                "answer": f"No vuln report exists for onboarding #{onboarding_id}, and I can't find any scanned agents. Run an onboarding scan first.",
                "artifacts": [{"label": "Open onboarding list", "href": "/onboarding"}],
            }

        # 2. By agent identifier
        if agent_id:
            resolved = _resolve_vuln_by_agent(agent_id)
            if resolved:
                req_id, display_name = resolved
                return {
                    "answer": f"Vulnerability report for {display_name} (onboarding #{req_id}).",
                    "artifacts": [{
                        "label": f"Download vuln report PDF — {display_name}",
                        "href": f"/api/onboarding/{req_id}/vuln-report-pdf",
                    }],
                }
            recent = _recent_vuln_reports(limit=5)
            if recent:
                return {
                    "answer": f"No vuln report for '{agent_id}'. Here are the latest ones I do have:",
                    "artifacts": [
                        {"label": f"{name} (#{rid})", "href": f"/api/onboarding/{rid}/vuln-report-pdf"}
                        for rid, name in recent
                    ],
                }
            return {
                "answer": f"I couldn't find a vulnerability report for agent '{agent_id}'. Onboarded agents have one only after a code scan has run.",
                "artifacts": [{"label": "Open onboarding list", "href": "/onboarding"}],
            }

        # 3. No ID, no agent — just show recent
        recent = _recent_vuln_reports(limit=5)
        if recent:
            return {
                "answer": "Here are the latest vulnerability reports I have. Pick one:",
                "artifacts": [
                    {"label": f"{name} (#{rid})", "href": f"/api/onboarding/{rid}/vuln-report-pdf"}
                    for rid, name in recent
                ],
            }
        return {
            "answer": "No vuln reports have been generated yet. Onboard an agent and run a scan first.",
            "artifacts": [{"label": "Open onboarding list", "href": "/onboarding"}],
        }

    if rt == "dpia":
        if dpia_id:
            return {
                "answer": f"DPIA export for {dpia_id}.",
                "artifacts": [{
                    "label": f"Download DPIA {dpia_id}",
                    "href": f"/api/dpia/{dpia_id}/export",
                }],
            }
        return {
            "answer": "Which DPIA? Give me the DPIA id.",
            "artifacts": [{"label": "Open DPIA list", "href": "/dpia"}],
        }

    if rt in ("rbi_quarterly", "rbi", "rbi_free_ai"):
        body = {"report_type": "rbi_quarterly"}
        if bu:
            body["bu"] = bu
        return {
            "answer": "Generating RBI quarterly report.",
            "artifacts": [{
                "label": "Generate RBI quarterly",
                "action": "post_report",
                "endpoint": "/api/reports/generate",
                "body": body,
            }],
        }

    if rt == "bcp":
        return {
            "answer": "BCP drill section is part of the RBI compliance snapshot.",
            "artifacts": [{
                "label": "Open RBI compliance snapshot",
                "href": "/api/compliance/rbi/report",
            }],
        }

    if rt in ("audit", "audit_log", "activity", "activity_log"):
        return {
            "answer": "Here's the activity / audit log export (CSV of the last 10k events).",
            "artifacts": [{
                "label": "Download audit CSV",
                "href": "/api/activity-log/export?format=csv",
            }],
        }

    if rt == "eu_ai_act_pack":
        # The Sprints 1-3 conformity zip (per-agent). Different from the
        # org-wide eu_ai_act compliance map below — that one summarises
        # framework coverage; this one is the notified-body artifact for
        # ONE agent.
        if agent_id:
            resolved = _resolve_eu_ai_act_agent(agent_id)
            if resolved:
                pk, code, name, tier = resolved
                tier_hint = (f" (tier: {tier})" if tier else
                             " (not yet classified — wizard will run on /eu-ai-act first)")
                if tier == "high_risk":
                    answer = (f"Generating the EU AI Act conformity pack for "
                              f"{name or code}{tier_hint}. Pack contains 12 PDFs + "
                              f"audit log CSV + Q4 traces — sized for a notified body.")
                else:
                    answer = (f"{name or code}{tier_hint}. The full conformity "
                              f"pack only applies to high-risk agents — classify on "
                              f"/eu-ai-act first if this should be high-risk, then "
                              f"click Pack.")
                return {
                    "answer": answer,
                    "artifacts": [
                        {"label": f"Open EU AI Act page (row pre-selected: {code or pk})",
                         "href": f"/eu-ai-act?agent={code or pk}"},
                        {"label": f"Generate pack — {code or name or pk}",
                         "action": "post_pack",
                         "endpoint": f"/api/eu-ai-act/agent/{pk}/pack",
                         "body": {"exported_by": "q-chat"}},
                        {"label": f"View export history for {code or name or pk}",
                         "href": f"/api/eu-ai-act/agent/{pk}/pack/history"},
                    ],
                }
            # Agent name didn't resolve — fall through to listing
            high_risk = _recent_eu_ai_act_high_risk_agents(limit=5)
            if high_risk:
                return {
                    "answer": (f"I couldn't find an agent matching '{agent_id}'. "
                               f"Here are the high-risk agents I do have:"),
                    "artifacts": [
                        {"label": f"Pack for {name} ({code})",
                         "action": "post_pack",
                         "endpoint": f"/api/eu-ai-act/agent/{pk}/pack",
                         "body": {"exported_by": "q-chat"}}
                        for pk, code, name in high_risk
                    ] + [{"label": "Open EU AI Act page", "href": "/eu-ai-act"}],
                }

        # No agent specified — list high-risk agents
        high_risk = _recent_eu_ai_act_high_risk_agents(limit=5)
        if high_risk:
            return {
                "answer": ("Which high-risk agent? Pick one and I'll prep the pack:"),
                "artifacts": [
                    {"label": f"Pack for {name} ({code})",
                     "action": "post_pack",
                     "endpoint": f"/api/eu-ai-act/agent/{pk}/pack",
                     "body": {"exported_by": "q-chat"}}
                    for pk, code, name in high_risk
                ] + [{"label": "Open EU AI Act page", "href": "/eu-ai-act"}],
            }
        return {
            "answer": ("No agents are classified as EU AI Act high-risk yet. "
                       "Open /eu-ai-act and run the wizard on the agent first — "
                       "the pack only applies to high-risk (Annex III) agents."),
            "artifacts": [{"label": "Open EU AI Act page", "href": "/eu-ai-act"}],
        }

    if rt in ("eu_ai_act", "gdpr", "owasp_llm_top_10", "nist_ai_rmf", "uk_ai"):
        report_type_map = {
            "eu_ai_act": "eu_ai_act",
            "gdpr": "gdpr",
            "owasp_llm_top_10": "owasp_llm_top_10",
            "nist_ai_rmf": "nist_ai_rmf",
            "uk_ai": "uk_ai_framework",
        }
        body = {"report_type": report_type_map[rt]}
        if bu:
            body["bu"] = bu
        return {
            "answer": f"Generating {rt} report.",
            "artifacts": [{
                "label": f"Generate {rt}",
                "action": "post_report",
                "endpoint": "/api/reports/generate",
                "body": body,
            }],
        }

    return {
        "answer": "I can generate RBI quarterly, EU AI Act, GDPR, OWASP LLM, NIST AI RMF, UK AI, vuln, or DPIA reports. Which one?",
        "artifacts": [{"label": "Open reports page", "href": "/reports"}],
    }


# ── SQL guardrails ────────────────────────────────────────────────────────
#
# v58.5 hardening (post code-quality-sweep): the keyword regex used to
# match inside string literals + comments, which produced false-positive
# rejections on legitimate `SELECT 'has the word DROP in it'` queries
# AND missed banned keywords that were genuinely active in the SQL after
# Postgres lexed the comments. We now strip comments + quoted strings
# BEFORE the regex so it sees only the actual lexed tokens — fewer
# false positives, no chance of comment/literal bypass.
#
# Defenses in layered order (any one alone is not sufficient — the
# combination is the security posture):
#   1. LLM is prompted to only emit SELECT/WITH (system prompt)
#   2. _scrub_sql strips code fences + trailing semicolons
#   3. _strip_comments_and_literals removes `/* ... */`, `-- ...`,
#      and `'...'` / `"..."` quoted contents
#   4. _BANNED_SQL regex on the stripped SQL rejects DML/DDL keywords
#   5. Single-statement check (no semicolons) — defends against
#      `SELECT 1; DROP TABLE x` chained injections
#   6. Starts-with check (SELECT or WITH only)
#   7. _ensure_limit injects LIMIT 500 when missing
#   8. Postgres-side 5s statement_timeout via the reader engine's
#      connect_args (defends against runaway queries)
#   9. ACP_READER_DSN env points at a read-only Postgres role
#      (recommended; falls back to ACP_DATABASE_URL with a loud warning
#      when unset — see _get_reader_engine).

_BANNED_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)

# Match quoted string literals (single or double) and SQL comments so
# we can strip them before keyword scanning. Order matters: comment
# patterns before literals so a `-- 'foo'` doesn't get treated as an
# unterminated string.
_SQL_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_SQL_LINE_COMMENT = re.compile(r"--[^\n]*")
_SQL_SINGLE_QUOTED = re.compile(r"'(?:''|[^'])*'")
_SQL_DOUBLE_QUOTED = re.compile(r'"(?:""|[^"])*"')


def _strip_comments_and_literals(sql: str) -> str:
    """Return ``sql`` with comments + quoted-string contents removed.

    Used by ``_sql_is_safe`` so the banned-keyword regex sees only
    lexed tokens. Strings are replaced with empty quotes so the SQL
    structure (WHERE x = '') stays valid for the starts-with check;
    comments are replaced with a single space so adjacent tokens
    don't merge."""
    out = sql
    out = _SQL_BLOCK_COMMENT.sub(" ", out)
    out = _SQL_LINE_COMMENT.sub(" ", out)
    out = _SQL_SINGLE_QUOTED.sub("''", out)
    out = _SQL_DOUBLE_QUOTED.sub('""', out)
    return out


def _scrub_sql(raw_sql: str) -> str:
    """Strip code fences / leading labels. Return bare SQL."""
    s = raw_sql.strip()
    # Strip code fences
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        if s.endswith("```"):
            s = s[:-3]
    s = s.strip().rstrip(";").strip()
    return s


def _sql_is_safe(sql: str) -> tuple[bool, str]:
    if not sql:
        return False, "empty SQL"
    # v58.5: strip comments + literals before keyword scan so
    # `SELECT 'no DROP here' FROM x` (legit) and
    # `SELECT * /* DROP TABLE x */ FROM x` (legit) both pass cleanly,
    # while `SELECT 1; DROP TABLE x` (still a real attack via the
    # second statement) is caught by the single-statement check.
    stripped = _strip_comments_and_literals(sql)
    if _BANNED_SQL.search(stripped):
        return False, "write operations are not allowed"
    # Only allow single statement (count semicolons in the stripped SQL
    # so a literal `;` inside a string isn't counted as a statement
    # separator — defends `SELECT ';' FROM x` from false rejection).
    if stripped.count(";") > 0:
        return False, "only one statement allowed"
    if not re.match(r"^\s*(SELECT|WITH)\b", stripped, re.IGNORECASE):
        return False, "only SELECT / WITH allowed"
    return True, "ok"


def _ensure_limit(sql: str, default: int = 500) -> str:
    """Append LIMIT default if the query looks row-returning and has no LIMIT."""
    if re.search(r"\bLIMIT\s+\d+\b", sql, re.IGNORECASE):
        return sql
    # Don't add LIMIT to pure aggregate queries
    if re.match(r"^\s*SELECT\s+(COUNT|SUM|AVG|MIN|MAX)\b", sql, re.IGNORECASE):
        return sql
    return f"{sql} LIMIT {default}"


def _run_sql(sql: str) -> dict:
    """Execute SQL against the read-only engine. Return {rows, columns, row_count, error?}."""
    engine = _get_reader_engine()
    if engine is None:
        return {"error": "read-only database engine is not configured", "rows": [], "columns": []}
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            columns = list(result.keys()) if result.returns_rows else []
            rows_raw = result.fetchall() if result.returns_rows else []
            rows = [
                {c: _jsonable(v) for c, v in zip(columns, row)}
                for row in rows_raw[:50]  # truncate for the bubble
            ]
            return {
                "rows": rows,
                "columns": columns,
                "row_count": len(rows_raw),
                "truncated": len(rows_raw) > 50,
            }
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "statement timeout" in msg.lower() or "canceling statement" in msg.lower():
            return {"error": "query took too long (5s limit hit). Try narrowing the filters.", "rows": [], "columns": []}
        logger.warning("NLP-to-SQL execution failed: %s", e)
        return {"error": f"query failed: {msg[:200]}", "rows": [], "columns": []}


def _jsonable(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


# ── SLM wrappers ──────────────────────────────────────────────────────────
# v59.3.1: each wrapper tries Ollama first (local Gemma), then Groq. Either
# returning a non-empty result wins; both empty → caller's fallback string.

def _ollama_chat(system: str, user: str, max_tokens: int, want_json: bool) -> str:
    """POST to local Ollama /api/chat. Returns the message content as a string,
    or "" on any failure. ``want_json`` adds ``format: json`` so the response
    parses cleanly downstream."""
    if not _OLLAMA_URL:
        return ""
    try:
        import urllib.request
        body_d: dict[str, Any] = {
            "model": _OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {
                "temperature": 0.1 if want_json else 0.3,
                "num_predict": max_tokens,
            },
        }
        if want_json:
            body_d["format"] = "json"
        body = json.dumps(body_d).encode("utf-8")
        req = urllib.request.Request(
            f"{_OLLAMA_URL}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=_OLLAMA_TIMEOUT_SEC) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return ((data.get("message") or {}).get("content") or "").strip()
    except Exception as e:  # noqa: BLE001
        logger.warning("Ollama call failed (%s); trying Groq fallback", e)
        return ""


def _slm_json(system: str, user: str, max_tokens: int = 400) -> dict:
    # v59.3.5: Groq first when available — cloud inference is ~50x faster
    # than local Gemma 3 4B for big-context queries. Ollama is the fallback
    # when GROQ_API_KEY isn't set or Groq returns nothing (network blip etc.).
    if _groq_client is not None:
        try:
            completion = _groq_client.chat.completions.create(  # type: ignore[attr-defined]
                model=_GROQ_MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.1,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                timeout=_TIMEOUT_SEC,
            )
            raw = completion.choices[0].message.content or "{}"
            return json.loads(raw)
        except Exception as e:  # noqa: BLE001
            logger.warning("Groq JSON call failed (%s); trying Ollama fallback", e)
    raw = _ollama_chat(system, user, max_tokens, want_json=True)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {}


def _slm_text(system: str, user: str, max_tokens: int = 300) -> str:
    # v59.3.5: Groq first when available; Ollama fallback otherwise.
    if _groq_client is not None:
        try:
            completion = _groq_client.chat.completions.create(  # type: ignore[attr-defined]
                model=_GROQ_MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.3,
                max_tokens=max_tokens,
                timeout=_TIMEOUT_SEC,
            )
            return (completion.choices[0].message.content or "").strip()
        except Exception as e:  # noqa: BLE001
            logger.warning("Groq text call failed (%s); trying Ollama fallback", e)
    return _ollama_chat(system, user, max_tokens, want_json=False)


# ── Heuristic fallback for intent (works without SLM) ─────────────────────
_OPERATOR_KEYWORDS = (
    "how do i", "how to", "how can i",
    "toggle", "enable", "disable",
    "cost of q", "cost impact",
    "runtime", "at runtime",
    "configure", "turn on", "turn off",
)

# v56.3 — questions about Mythos's own learning history.
_LEARNED_KEYWORDS = (
    "what have you learned",
    "what did you learn",
    "what have u learned",
    "what did u learn",
    "how have you evolved",
    "have you evolved",
    "tell me what you've learned",
    "what's new",
    "evolution history",
    "your learning",
    "any learnings",
    "what you learnt",
    "what have you learnt",
)

# v59.3.4 — "any threats Q knows about?" — deterministic answer from
# seed/ai_threat_intel.json. Cheap + reliable, no SLM dependency.
_THREAT_INTEL_KEYWORDS = (
    "threat intel", "threat-intel",
    "any threats", "any threat", "what threats",
    "any cve", "any cves", "what cve",
    "advisory", "advisories",
    "any vulnerability", "any vulnerabilities", "known vulnerabilities",
    "supply chain", "supply-chain",
    "mcp threat", "mcp threats", "mcp risk", "mcp risks",
    "owasp llm", "owasp-llm",
    "litellm", "ox-2026",
    "what's the latest", "latest threat",
)

# v58.5 — "have we seen this before?" — recall over past mascot_alerts.
_RECALL_KEYWORDS = (
    "have we seen this",
    "have you seen this",
    "seen this before",
    "similar incident",
    "similar alert",
    "find similar",
    "remember similar",
    "anything like this",
    "any like this",
    "did this happen before",
    "happened before",
    "recall",
)


def _heuristic_intent(text: str) -> dict:
    low = text.lower()
    out = {
        "intent": "general_chat",
        "report_type": None, "bu": None, "agent_id": None,
        "onboarding_id": None, "dpia_id": None, "timeframe_days": None,
    }
    # EU AI Act pack keywords — Sprints 1-3 notified-body conformity zip.
    # Distinct from the org-wide "eu ai act compliance map" report:
    # "eu ai act pack" / "compliance pack" / "conformity pack" / "article 43"
    # / "notified body" → eu_ai_act_pack (per-agent zip)
    # "eu ai act report" / "eu ai compliance" → eu_ai_act (org-wide map)
    _PACK_KEYWORDS = ("eu ai act pack", "compliance pack", "conformity pack",
                      "article 43", "notified body", "ai act pack")
    pack_hit = any(kw in low for kw in _PACK_KEYWORDS)
    if pack_hit or "report" in low or "generate" in low or "export" in low or ".pdf" in low or "activity log" in low or "audit log" in low or "audit trail" in low:
        out["intent"] = "report_request"
        if pack_hit:
            out["report_type"] = "eu_ai_act_pack"
        elif "rbi" in low:
            out["report_type"] = "rbi_quarterly"
        elif "eu ai" in low or "eu_ai" in low:
            out["report_type"] = "eu_ai_act"
        elif "gdpr" in low:
            out["report_type"] = "gdpr"
        elif "owasp" in low:
            out["report_type"] = "owasp_llm_top_10"
        elif "nist" in low:
            out["report_type"] = "nist_ai_rmf"
        elif "vuln" in low or "vulnerability" in low:
            out["report_type"] = "vuln"
        elif "dpia" in low:
            out["report_type"] = "dpia"
        elif "bcp" in low:
            out["report_type"] = "bcp"
        elif "audit" in low or "activity log" in low:
            out["report_type"] = "audit"
        # Onboarding id — accepts "onboarding 42" or "onboarding onb_abc123"
        m = re.search(r"onboarding\s*#?\s*([a-z0-9_]+)", low)
        if m:
            out["onboarding_id"] = m.group(1)
        # Agent identifier — best-effort regex for common patterns.
        # Catches: "for agent X", "for the agent X", "report for X"
        # where X is a code (NAV-01) or a dashy slug (data-processor-1).
        for pat in (
            r"for\s+(?:the\s+)?agent\s+([A-Za-z][\w\-]{1,80})",
            r"agent\s+code\s+([A-Za-z][\w\-]{1,80})",
            r"agent\s+named\s+([A-Za-z][\w\-]{1,80})",
            r"vuln(?:erability)?\s+report\s+for\s+([A-Za-z][\w\-]{1,80})",
            # "for the lending agent" / "for the loan agent" — X-then-agent
            r"for\s+(?:the\s+)?([A-Za-z][\w\-]{1,80})\s+agent\b",
            # "(pack|conformity|report) for credit-bot" / "for NAV-001"
            r"(?:pack|conformity|notified[\s\-]?body|article\s*43|report)\s+for\s+(?:the\s+)?(?!agent\b)([A-Za-z][\w\-]{1,80})",
        ):
            mm = re.search(pat, text, re.IGNORECASE)
            if mm and mm.group(1).lower() not in ("onboarding", "the", "a", "an", "agent"):
                out["agent_id"] = mm.group(1)
                break
        return out
    # v56.3 — "what have you learned?" gets its own intent so we can
    # answer with the live evolution + feedback stats.
    if any(kw in low for kw in _LEARNED_KEYWORDS):
        out["intent"] = "learned_question"
        return out
    # v58.5 — "have we seen this before?" → recall over past alerts.
    if any(kw in low for kw in _RECALL_KEYWORDS):
        out["intent"] = "recall_question"
        return out
    # v59.3.4 — "any threats / CVEs / MCP advisories Q knows about?" gets a
    # deterministic intent that returns the curated threat intel JSON
    # without calling the SLM. Reliable + instant — Gemma on B2s would need
    # 2 minutes for a 47 KB context, so we just structure the answer ourselves.
    if any(kw in low for kw in _THREAT_INTEL_KEYWORDS):
        out["intent"] = "threat_intel_question"
        return out
    if any(kw in low for kw in _OPERATOR_KEYWORDS) or re.search(r"\bq\d{1,2}\b", low):
        out["intent"] = "operator_question"
        return out
    # v59.3.8: definitional / explanatory questions go to operator_question
    # (guide-aware narration), NOT sql_question (data query). Earlier the
    # SQL_TRIGGERS list grabbed everything starting with "what is the" or
    # mentioning "incident" — dragging "What is Incident Management?" into
    # the SQL builder, which can't answer it. Routing rule: if the question
    # is shaped like an explanation request, prefer the guide path.
    _DEFINITIONAL_TRIGGERS = (
        "what is ", "what's ", "what are ",
        "how does ", "how do ", "how can i use ", "how to use ",
        "explain ", "describe ", "tell me about ", "tell me what ",
        "what does ",
    )
    if any(w in low for w in _DEFINITIONAL_TRIGGERS):
        out["intent"] = "operator_question"
        return out
    # SQL builder — kept narrow now. Drops "what is the" / "what are the" /
    # "incident(s)" since those usually want explanations, not COUNTs.
    _SQL_TRIGGERS = (
        "how many", "how much", "count",
        "list", "show me", "show all", "show the",
        "which agents", "which agent", "which bu", "which incidents",
        "breach", "over budget", "pending",
    )
    if any(w in low for w in _SQL_TRIGGERS):
        out["intent"] = "sql_question"
        return out
    return out


# ── v59.3.4 — "Any threats Q knows about?" dispatcher ────────────────────
#
# Returns a curated answer from seed/ai_threat_intel.json — no SLM call,
# instant, always works regardless of Ollama/Groq availability. Filters
# the 16 advisories by keyword hints in the user's question (mcp / owasp /
# supply chain / vendor name) so the operator gets a focused list.

def _dispatch_threat_intel(text: str) -> dict:
    intel_path = Path(__file__).parent / "seed" / "ai_threat_intel.json"
    if not intel_path.exists():
        return {
            "intent": "threat_intel_question",
            "answer": "I don't have my threat intel library loaded — check `/cyber-risk/threat-intel`.",
            "artifacts": [{"label": "Open threat intel", "href": "/cyber-risk/threat-intel"}],
        }
    try:
        data = json.loads(intel_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        logger.warning("threat_intel_question: load failed: %s", e)
        return {
            "intent": "threat_intel_question",
            "answer": "Couldn't open my threat intel library — try `/cyber-risk/threat-intel`.",
            "artifacts": [{"label": "Open threat intel", "href": "/cyber-risk/threat-intel"}],
        }
    advisories = data.get("advisories", [])
    low = (text or "").lower()
    # Filter by topical hints in the question. If none match, return all.
    def _matches(a: dict) -> bool:
        cat = (a.get("category") or "").lower()
        title = (a.get("title") or "").lower()
        summary = (a.get("summary") or "").lower()
        aid = (a.get("id") or "").lower()
        haystack = f"{cat} {title} {summary} {aid}"
        # Hint priority: explicit ID > vendor > category > generic
        for hint, marker in [
            ("mcp", "mcp"),
            ("owasp", "owasp"),
            ("supply chain", "supply"),
            ("supply-chain", "supply"),
            ("litellm", "litellm"),
            ("langchain", "langchain"),
            ("hidden layer", "hiddenlayer"),
            ("hiddenlayer", "hiddenlayer"),
            ("lakera", "lakera"),
            ("protect ai", "protectai"),
            ("protectai", "protectai"),
        ]:
            if hint in low and marker in haystack:
                return True
        return False
    matched = [a for a in advisories if _matches(a)]
    chosen = matched if matched else advisories
    # Sort severity then newest-first (same key as endpoint + Q's guide).
    severity_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    chosen = sorted(
        chosen,
        key=lambda a: (
            severity_rank.get(a.get("severity", "LOW"), 99),
            tuple(-int(p) for p in (a.get("published") or "0000-00-00").split("-")),
        ),
    )
    if matched:
        word = "advisory" if len(matched) == 1 else "advisories"
        header = (
            f"Yes — {len(matched)} {word} match your question. "
            f"Sorted critical-first, newest-first within severity:"
        )
    else:
        header = (
            f"My threat intel library has {len(advisories)} curated advisories. "
            f"Top entries (critical-first, newest-first):"
        )
    lines = [header, ""]
    for a in chosen[:8]:  # cap so the answer fits on screen
        lines.append(
            f"- **[{a.get('severity', '?')}] {a.get('id', '?')}** "
            f"({a.get('published', '?')}): {a.get('title', '?')} — "
            f"mitigated by `{a.get('acp_control', '—')}`"
        )
    if len(chosen) > 8:
        lines.append(f"\n…and {len(chosen) - 8} more — full list at /cyber-risk/threat-intel.")
    lines.append("")
    lines.append(
        "Each advisory maps to the ACP control that catches it. If any of your "
        "agents touches an affected component, I'll surface a HIGH alert in the "
        "Watch tab (and v59.4 will optionally pause the agent if "
        "`ACP_THREAT_AUTO_PAUSE=1` is set)."
    )
    return {
        "intent": "threat_intel_question",
        "answer": "\n".join(lines),
        "artifacts": [{"label": "Open full threat library", "href": "/cyber-risk/threat-intel"}],
    }


# ── v56.3 — "What have you learned?" dispatcher ──────────────────────────

def _dispatch_learned() -> dict:
    """Build the chat answer for ``intent=learned_question``. Reads
    the same data the ``/ai/mascot/learning-summary`` endpoint exposes
    and shapes it into a friendly two-paragraph reply.

    Fail-quiet: any DB hiccup falls back to a generic "I'm still warming
    up" message so the chat stays alive."""
    try:
        from datetime import datetime as _dt, timedelta as _td
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from db import EvolutionRunModel, MascotConfigModel
        from mascot_feedback import stats_window
        engine = _get_reader_engine()
        if engine is None:
            return {
                "intent": "learned_question",
                "answer": "I can't reach my evolution history right now — try again in a sec.",
                "artifacts": [],
            }
        Session = sessionmaker(bind=engine, future=True)
        with Session() as s:
            last_run = (
                s.query(EvolutionRunModel)
                .filter(EvolutionRunModel.agent_name == "mascot")
                .order_by(EvolutionRunModel.id.desc())
                .first()
            )
            since_30d = _dt.utcnow() - _td(days=30)
            n_runs_30d = (
                s.query(EvolutionRunModel.id)
                .filter(EvolutionRunModel.agent_name == "mascot")
                .filter(EvolutionRunModel.started_at >= since_30d)
                .count()
            )
            since_7d = _dt.utcnow() - _td(days=7)
            fb_stats = stats_window(s, since=since_7d)
            active = (
                s.query(MascotConfigModel)
                .filter(MascotConfigModel.is_active.is_(True))
                .order_by(MascotConfigModel.version.desc())
                .first()
            )
    except Exception as e:  # noqa: BLE001
        logger.warning("_dispatch_learned failed: %s", e)
        return {
            "intent": "learned_question",
            "answer": "I'm still warming up — no evolution history yet. Ask me again later.",
            "artifacts": [],
        }

    parts: list[str] = []
    if active and active.version > 0:
        promoted = "auto-promoted" if (active.promoted_by or "").startswith("auto") else "operator-approved"
        parts.append(
            f"I'm running on genome v{active.version} ({promoted})."
        )
    else:
        parts.append("I'm still on the seed genome — no evolution promoted yet.")

    if last_run and last_run.started_at:
        age = _dt.utcnow() - last_run.started_at
        days = int(age.total_seconds() // 86400)
        hours = int((age.total_seconds() % 86400) // 3600)
        ago = (
            f"{days}d {hours}h ago" if days else
            f"{hours}h ago" if hours else "just now"
        )
        parts.append(
            f"Last evolution run was {ago} (trigger: {last_run.trigger}); "
            f"best fitness {last_run.best_fitness:.3f}, "
            f"{last_run.safety_violations} safety violation(s) caught."
        )
    if n_runs_30d:
        parts.append(f"I've run {n_runs_30d} evolution(s) in the last 30 days.")

    if fb_stats and fb_stats.get("total"):
        avg = fb_stats.get("average_reward", 0)
        parts.append(
            f"In the last 7 days I learned from {fb_stats['total']} operator signal(s) "
            f"(+{fb_stats.get('positive_signals', 0)} / -{fb_stats.get('negative_signals', 0)}, "
            f"avg reward {avg:+.2f})."
        )
    else:
        parts.append("I've had no operator feedback in the last 7 days.")

    return {
        "intent": "learned_question",
        "answer": " ".join(parts),
        "artifacts": [
            {"label": "View evolution history", "href": "/ai-policy"},
        ],
    }


# ── v58.5 — "Have we seen this before?" dispatcher ──────────────────────

def _dispatch_recall(query: str) -> dict:
    """Build the chat answer for ``intent=recall_question``. Uses
    ``mascot_memory.recall`` to find the most-similar past mascot_alerts
    and pack them into a friendly reply.

    Fail-quiet: any DB / embedder hiccup falls back to "no memory yet"
    so the chat stays alive."""
    try:
        from sqlalchemy.orm import sessionmaker
        from mascot_memory import recall
        engine = _get_reader_engine()
        if engine is None:
            return {
                "intent": "recall_question",
                "answer": "I can't reach my memory right now — try again in a sec.",
                "artifacts": [],
            }
        Session = sessionmaker(bind=engine, future=True)
        with Session() as s:
            results = recall(s, query=query, limit=5)
    except Exception as e:  # noqa: BLE001
        logger.warning("_dispatch_recall failed: %s", e)
        return {
            "intent": "recall_question",
            "answer": "I'm still building up memory — no similar past alerts found.",
            "artifacts": [],
        }

    if not results:
        return {
            "intent": "recall_question",
            "answer": (
                "Nothing similar in the last 90 days of my Watch tab. Either this "
                "really is new, or my memory is still warming up — embeddings get "
                "filled in as new alerts land."
            ),
            "artifacts": [{"label": "Open Watch tab", "href": "/governance-map"}],
        }

    lines = [f"I found {len(results)} similar past alert(s):"]
    artifacts: list[dict] = []
    for i, r in enumerate(results, 1):
        a = r.get("alert", {})
        title = (a.get("title") or "")[:80]
        sev = a.get("severity") or "?"
        when = a.get("created_at") or ""
        score = r.get("score", 0)
        lines.append(f"{i}. [{sev}] {title} ({when[:10]}) — similarity {score:.2f}")
        artifacts.append({
            "label": f"Open #{i}",
            "href": f"/governance-map?alert_id={a.get('id', '')}",
        })

    return {
        "intent": "recall_question",
        "answer": " ".join(lines[:1]) + "\n" + "\n".join(lines[1:]),
        "artifacts": artifacts[:3],
    }


# ── Public entrypoint ─────────────────────────────────────────────────────
def ask(text: str, conversation_id: str | None = None) -> dict:
    """Main assistant entry. Returns {intent, answer, data?, artifacts?, sql?}."""
    text = (text or "").strip()
    if not text:
        return {
            "intent": "general_chat",
            "answer": "Ask me anything — reports, counts, or how a control works.",
            "artifacts": [],
        }

    # 1. Classify intent. Trust the heuristic when it fires with a strong
    # signal — SLM classifiers tend to over-generalise "report"-adjacent
    # words (e.g. "list incidents" was being bucketed as report_request).
    # Fall back to SLM only when the heuristic says "general_chat".
    heuristic = _heuristic_intent(text)
    if heuristic["intent"] != "general_chat":
        entities = heuristic
    else:
        entities = _slm_json(_CLASSIFIER_SYSTEM, text) or heuristic

    intent = entities.get("intent", "general_chat")

    # 2. Dispatch
    if intent == "report_request":
        result = _dispatch_report(entities)
        return {
            "intent": "report_request",
            "answer": result.get("answer", ""),
            "artifacts": result.get("artifacts", []),
        }

    if intent == "sql_question":
        sql_raw = _slm_text(
            _SQL_SYSTEM_TEMPLATE.format(schema=_schema_text[:12000]),
            text,
            max_tokens=400,
        )
        sql = _scrub_sql(sql_raw)
        if not sql:
            return {
                "intent": "sql_question",
                "answer": "I couldn't build a safe SQL for that. Try asking in simpler terms.",
                "artifacts": [],
            }
        ok, reason = _sql_is_safe(sql)
        if not ok:
            return {
                "intent": "sql_question",
                "answer": f"I blocked that query ({reason}). Try rephrasing as a read-only question.",
                "sql": sql,
                "artifacts": [],
            }
        sql = _ensure_limit(sql)
        exec_result = _run_sql(sql)
        if exec_result.get("error"):
            return {
                "intent": "sql_question",
                "answer": f"Query didn't work: {exec_result['error']}",
                "sql": sql,
                "artifacts": [],
            }
        # 3. Summarize result
        summary_user = json.dumps({
            "question": text,
            "sql": sql,
            "row_count": exec_result.get("row_count", 0),
            "sample_rows": exec_result.get("rows", [])[:10],
        }, default=str)
        summary = _slm_text(_SUMMARIZE_SYSTEM, summary_user, max_tokens=200) or (
            f"Got {exec_result.get('row_count', 0)} rows."
        )
        return {
            "intent": "sql_question",
            "answer": summary,
            "sql": sql,
            "data": {
                "columns": exec_result.get("columns", []),
                "rows": exec_result.get("rows", []),
                "row_count": exec_result.get("row_count", 0),
                "truncated": exec_result.get("truncated", False),
            },
            "artifacts": [],
        }

    if intent == "learned_question":
        return _dispatch_learned()

    if intent == "recall_question":
        return _dispatch_recall(text)

    if intent == "threat_intel_question":
        return _dispatch_threat_intel(text)

    if intent == "operator_question":
        if not _guide_text:
            return {
                "intent": "operator_question",
                "answer": "I don't have my operator guide loaded — check /guide on the dashboard.",
                "artifacts": [{"label": "Open guide", "href": "/guide"}],
            }
        # v59.3.7: cap at 35 KB. Groq free-tier is 12000 TPM; the full 51 KB
        # guide pushes us to ~13.5 K tokens and triggers 413 rate_limit_exceeded.
        # 35 KB ≈ 10 K tokens leaves headroom for the user msg + response.
        # The trimmed tail is the CISO talking-points / RBI Rec table / MITRE
        # ATLAS — operator chat doesn't need those (they live on /guide).
        answer = _slm_text(
            _OPERATOR_SYSTEM_TEMPLATE.format(guide=_guide_text[:35000]),
            text,
            max_tokens=260,
        ) or "I don't have that in my guide — check /guide on the dashboard."
        return {
            "intent": "operator_question",
            "answer": answer,
            "artifacts": [{"label": "Open full guide", "href": "/guide"}],
        }

    # general_chat — inject the compact guide so Q can explain any Q-control.
    # v59.3.7: 30 KB cap (was 40 KB) for Groq free-tier TPM safety.
    chat_system = _CHAT_SYSTEM_TEMPLATE.format(guide=_guide_text[:30000] or "(no guide loaded)")

    # v60.0 — license-gate awareness. When the gate is non-allow, append a
    # short context block to the SLM prompt so Q can naturally mention it
    # if the operator's question touches agent execution / onboarding.
    # Q is also primed with a hard fast-path: if the user's text contains
    # known "why aren't agents running" markers AND the gate blocks
    # heartbeats, return a deterministic answer immediately (faster than
    # waiting for the SLM and operator-actionable).
    try:
        import license_gate as _gate
        from sqlalchemy.orm import sessionmaker
        engine = _get_reader_engine()
        if engine is not None:
            Session = sessionmaker(bind=engine, future=True)
            with Session() as s:
                gate_decision = _gate.check_action(s, "heartbeat")
            if gate_decision.state != "allow":
                gate_block = (
                    f"\n\nIMPORTANT — license enforcement gate is currently "
                    f"in state '{gate_decision.state}': {gate_decision.reason}. "
                    f"days_remaining={gate_decision.days_remaining}, "
                    f"agents_used={gate_decision.agents_used}, "
                    f"agents_remaining={gate_decision.agents_remaining}. "
                    f"If the operator asks about agents not running, onboarding "
                    f"failures, or 423 errors, mention this gate state and direct "
                    f"them to /license to renew."
                )
                chat_system = chat_system + gate_block
                # Fast path — if the question is clearly about agents not
                # running and the gate blocks heartbeats, answer directly
                # without the SLM round-trip.
                lower = (text or "").lower()
                blocked_markers = (
                    "why aren", "why isn", "not running", "stopped working",
                    "423", "kill_grace", "license", "agents down",
                )
                if (
                    not gate_decision.allows_heartbeat
                    and any(m in lower for m in blocked_markers)
                ):
                    return {
                        "intent": "general_chat",
                        "answer": (
                            f"I have the answer right here — the license "
                            f"enforcement gate is currently in '{gate_decision.state}'. "
                            f"{gate_decision.reason} "
                            f"Existing agents return 423 on heartbeat until the "
                            f"gate clears. Renew at /license; the gate refreshes "
                            f"within 60 seconds of a successful renewal."
                        ),
                        "artifacts": [{"label": "Open license page", "href": "/license"}],
                    }
    except Exception as e:  # noqa: BLE001
        logger.debug("license-gate awareness skipped: %s", e)
    # v59.3.2: cap chat tokens at 150 — Gemma 3 4B on B2s does ~470 ms/token,
    # so 150 tokens ≈ 70 s, fits under the 90 s Ollama timeout. Operator can
    # ask follow-ups for more depth instead of one giant answer.
    answer = _slm_text(chat_system, text, max_tokens=150) or (
        "I am Q — your governance Continuum companion. I watch 36 controls "
        "(Q1-Q36) across 8 frameworks. (My SLM is offline right now — set "
        "ACP_OLLAMA_URL or GROQ_API_KEY to give me my voice back.)"
    )
    return {
        "intent": "general_chat",
        "answer": answer,
        "artifacts": [],
    }


def idle_status_message(summary: dict) -> str:
    """Generate a short ambient idle message from a dashboard-summary dict.

    v59.3.1: don't early-return on missing Groq — _slm_text now tries Ollama
    first, so a prod with ACP_OLLAMA_URL set still gets a narrated line even
    when Groq is absent.
    """
    user = "Dashboard snapshot: " + json.dumps(summary, default=str)
    narrated = _slm_text(
        "You are Q (Star-Trek-style mascot, not a Q-control). Write ONE cheerful ambient status line (max 90 chars) summarising this snapshot. First person. No emojis.",
        user,
        max_tokens=60,
    )
    if narrated:
        return narrated
    agents = summary.get("total_agents", 0)
    return f"Watching {agents} agents across 36 controls — all quiet."
