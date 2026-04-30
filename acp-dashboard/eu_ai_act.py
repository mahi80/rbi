"""EU AI Act Compliance Pack — Sprint 1 (data + classification wizard).

Source of truth for:
  * EU_AI_ACT_ARTICLES  — 11 high-risk articles mapped to ACP Q-controls
  * ANNEX_III_CATEGORIES — the 8 high-risk use-case buckets in Annex III
  * PROHIBITED_USE_CASES — Article 5 prohibited categories (block onboarding)
  * RISK_TIERS          — the 5 tiers of EU AI Act risk classification
  * classify_from_answers() — derive a risk tier from the wizard answers

Sprint 2 will layer pack generation on top of this. Sprint 3 will add Q chat
grounding + mascot detector. This module is the foundation both depend on.

Schema for article entries — mirrors RBI_SUB_CONTROLS in app.py:
    {
        "article": str,           # "9", "10", "11", ...
        "title": str,             # short human label
        "summary": str,           # one-liner
        "acp_controls": list[str], # ACP Q-controls satisfying this article
        "coverage_pct": int,      # rough % out-of-the-box coverage (Sprint 2 refines)
        "applicable_to": list[str], # which risk tiers must comply
        "pack_artifact": str,     # filename in the zip (Sprint 2)
    }
"""
from __future__ import annotations

from typing import Any


# ── Risk tiers (the spine of the framework) ────────────────────────────

RISK_TIER_PROHIBITED = "prohibited"
RISK_TIER_HIGH = "high_risk"
RISK_TIER_LIMITED = "limited_risk"
RISK_TIER_MINIMAL = "minimal_risk"
RISK_TIER_GPAI = "gpai_provider"

RISK_TIERS = [
    RISK_TIER_PROHIBITED,
    RISK_TIER_HIGH,
    RISK_TIER_LIMITED,
    RISK_TIER_MINIMAL,
    RISK_TIER_GPAI,
]

RISK_TIER_LABELS = {
    RISK_TIER_PROHIBITED: "Prohibited (Art. 5)",
    RISK_TIER_HIGH: "High-risk (Annex III)",
    RISK_TIER_LIMITED: "Limited risk (Art. 50 transparency)",
    RISK_TIER_MINIMAL: "Minimal risk (no obligations)",
    RISK_TIER_GPAI: "GPAI provider (Art. 53/55)",
}


# ── Annex III high-risk categories (Article 6 + Annex III) ─────────────

ANNEX_III_CATEGORIES: list[dict[str, str]] = [
    {"id": "biometric",
     "title": "Biometric identification & categorization",
     "description": "Remote biometric ID (non-real-time public spaces), categorization based on sensitive attributes, emotion recognition outside workplace/education."},
    {"id": "critical_infrastructure",
     "title": "Critical infrastructure",
     "description": "Safety components in management/operation of digital infra, road traffic, supply of water, gas, heating, electricity."},
    {"id": "education",
     "title": "Education and vocational training",
     "description": "Determining access, admission, assignment to institutions; evaluation of learning outcomes; assessing test cheating."},
    {"id": "employment",
     "title": "Employment, workers management, self-employment access",
     "description": "Recruitment, selection, advertising vacancies, screening applications; making decisions on terms of work, promotion, termination, task allocation, performance monitoring."},
    {"id": "essential_services",
     "title": "Access to essential private/public services & benefits",
     "description": "Eligibility for public assistance benefits; creditworthiness scoring (excluding fraud detection); risk assessment in life/health insurance; emergency call dispatching."},
    {"id": "law_enforcement",
     "title": "Law enforcement",
     "description": "Risk assessment of victims becoming victims of criminal offences; polygraphs/emotion detection in interviews; evaluating evidence reliability; recidivism risk; profiling."},
    {"id": "migration",
     "title": "Migration, asylum, border control",
     "description": "Polygraphs/emotion detection at borders; risk assessment of migrants; verifying authenticity of travel documents; assisting examination of asylum applications."},
    {"id": "justice",
     "title": "Administration of justice & democratic processes",
     "description": "Assisting judicial authorities in researching/interpreting facts and law; influencing election outcomes / voting behavior."},
]

# Sub-categories that are EXEMPT from high-risk classification under Article 6(3).
# Listed for the wizard to flag — agent may self-declare exemption with rationale.
ANNEX_III_EXEMPTIONS = [
    "Performs a narrow procedural task (no human evaluation)",
    "Improves the result of a previously completed human activity (no decision impact)",
    "Detects decision-making patterns or deviations without replacing human assessment",
    "Performs preparatory task to an assessment relevant for Annex III purposes",
]


# ── Article 5 prohibited use cases ─────────────────────────────────────

PROHIBITED_USE_CASES: list[dict[str, str]] = [
    {"id": "social_scoring",
     "title": "Social scoring by public or private actors",
     "description": "Evaluation/classification of natural persons over time based on social behavior leading to detrimental treatment in unrelated contexts."},
    {"id": "subliminal_manipulation",
     "title": "Subliminal techniques distorting behavior",
     "description": "Subliminal techniques beyond a person's consciousness, or purposefully manipulative/deceptive techniques, that cause significant harm."},
    {"id": "exploit_vulnerabilities",
     "title": "Exploitation of vulnerabilities (age, disability, socio-economic)",
     "description": "Exploiting vulnerabilities of specific groups in a way that causes significant harm."},
    {"id": "biometric_categorization_sensitive",
     "title": "Biometric categorization on sensitive attributes",
     "description": "Categorization based on race, political opinions, trade union membership, religion, sex life, sexual orientation."},
    {"id": "biometric_realtime_public",
     "title": "Real-time remote biometric ID in publicly accessible spaces",
     "description": "Real-time remote biometric identification in public for law-enforcement (narrow exceptions only)."},
    {"id": "emotion_workplace_education",
     "title": "Emotion recognition in workplace or education",
     "description": "Inferring emotions in workplace or education institutions (medical/safety reasons exempted)."},
    {"id": "predictive_policing_individual",
     "title": "Predictive policing on individual profiling alone",
     "description": "Risk assessment of natural persons committing criminal offences based solely on profiling/personality traits."},
    {"id": "facial_scraping_untargeted",
     "title": "Untargeted scraping of facial images",
     "description": "Creating/expanding facial recognition databases through untargeted scraping from internet or CCTV."},
]


# ── The articles map (the spine of the pack) ───────────────────────────

EU_AI_ACT_ARTICLES: list[dict[str, Any]] = [
    {
        "article": "9",
        "title": "Risk management system",
        "summary": "Continuous risk-management process across the AI lifecycle covering identification, estimation, evaluation, and mitigation of foreseeable risks.",
        "acp_controls": ["Q9", "Q14", "Q23"],
        "coverage_pct": 80,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "01_risk_management_plan.pdf",
    },
    {
        "article": "10",
        "title": "Data and data governance",
        "summary": "Training/validation/testing datasets meet quality criteria; relevant, sufficiently representative; bias examined; data-governance practices documented.",
        "acp_controls": ["Q25", "Q10", "Q14"],
        "coverage_pct": 90,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "02_data_governance_record.pdf",
    },
    {
        "article": "11",
        "title": "Technical documentation",
        "summary": "Technical documentation drawn up before placing on the market; demonstrates compliance with Section 2 requirements; updated throughout lifecycle.",
        "acp_controls": [],  # purely artifact — generated from agent metadata
        "coverage_pct": 100,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "03_technical_documentation.pdf",
    },
    {
        "article": "12",
        "title": "Record-keeping (logs)",
        "summary": "Automatic logging of events ('logs') over the system's lifetime; ensure traceability of functioning appropriate to intended purpose.",
        "acp_controls": ["Q4"],
        "coverage_pct": 100,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "04_record_keeping/audit_log.csv",
    },
    {
        "article": "13",
        "title": "Transparency and provision of information to deployers",
        "summary": "AI system designed/developed transparently so deployers can interpret outputs and use appropriately; instructions for use accompany the system.",
        "acp_controls": ["Q5"],
        "coverage_pct": 70,
        "applicable_to": [RISK_TIER_HIGH, RISK_TIER_LIMITED],
        "pack_artifact": "05_transparency_notices.pdf",
    },
    {
        "article": "14",
        "title": "Human oversight",
        "summary": "Effective oversight by natural persons during the period the system is in use; human can decide not to use, override, or reverse the output.",
        "acp_controls": ["Q5"],
        "coverage_pct": 95,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "06_human_oversight_protocol.pdf",
    },
    {
        "article": "15",
        "title": "Accuracy, robustness, cybersecurity",
        "summary": "Appropriate level of accuracy, robustness, cybersecurity throughout lifecycle; resilient against errors, faults, inconsistencies; data-poisoning/adversarial-example resistant.",
        "acp_controls": ["Q1", "Q10", "Q23", "Q29", "Q36"],
        "coverage_pct": 100,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "07_accuracy_robustness_report.pdf",
    },
    {
        "article": "17",
        "title": "Quality management system",
        "summary": "Provider establishes a QMS ensuring compliance — strategy, design control, data management, post-market monitoring, communication with authorities.",
        "acp_controls": [],  # process artifact, not runtime
        "coverage_pct": 20,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "08_quality_mgmt_system.pdf",
    },
    {
        "article": "43",
        "title": "Conformity assessment",
        "summary": "Conformity assessment procedure based on internal control (most Annex III) or third-party (notified body — biometric, critical infra).",
        "acp_controls": [],  # checklist artifact
        "coverage_pct": 50,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "09_conformity_checklist.pdf",
    },
    {
        "article": "72",
        "title": "Post-market monitoring",
        "summary": "Provider establishes/documents post-market monitoring system; collects/analyzes data on performance throughout lifetime; reports to deployers.",
        "acp_controls": ["Q10"],
        "coverage_pct": 90,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "10_post_market_monitoring.pdf",
    },
    {
        "article": "73",
        "title": "Reporting of serious incidents",
        "summary": "Provider reports any serious incident to the market surveillance authorities of Member States where it occurred — within 15 days (or shorter for critical infra/widespread infringement).",
        "acp_controls": [],  # uses existing IncidentModel
        "coverage_pct": 85,
        "applicable_to": [RISK_TIER_HIGH],
        "pack_artifact": "11_incident_register.pdf",
    },
]


# ── Public surface ─────────────────────────────────────────────────────


def classify_from_answers(answers: dict[str, Any]) -> dict[str, Any]:
    """Derive a risk tier from wizard answers.

    Expected ``answers`` shape::

        {
            "prohibited_uses": ["social_scoring", ...],   # IDs from PROHIBITED_USE_CASES
            "annex_iii_categories": ["employment", ...],  # IDs from ANNEX_III_CATEGORIES
            "claims_exemption": bool,                     # Article 6(3) exemption claim
            "exemption_rationale": str,                   # required if claims_exemption
            "is_chatbot_or_generative": bool,             # Article 50 (limited risk)
            "is_gpai_provider": bool,                     # Article 53/55
        }

    Returns::

        {
            "tier": str,               # one of RISK_TIERS
            "rationale": str,          # human-readable explanation
            "applicable_articles": list[str],  # subset of EU_AI_ACT_ARTICLES "article" values
            "answers": dict,           # echo of inputs (audit trail)
        }
    """
    prohibited = answers.get("prohibited_uses") or []
    annex_iii = answers.get("annex_iii_categories") or []
    claims_exemption = bool(answers.get("claims_exemption"))
    is_chatbot = bool(answers.get("is_chatbot_or_generative"))
    is_gpai = bool(answers.get("is_gpai_provider"))

    # Article 5 — hard gate
    if prohibited:
        return {
            "tier": RISK_TIER_PROHIBITED,
            "rationale": (
                f"Agent self-declares {len(prohibited)} Article 5 prohibited use case(s): "
                + ", ".join(prohibited)
                + ". Cannot be placed on EU market."
            ),
            "applicable_articles": [],
            "answers": answers,
        }

    # Annex III — high-risk unless valid exemption claimed
    if annex_iii and not claims_exemption:
        return {
            "tier": RISK_TIER_HIGH,
            "rationale": (
                f"Annex III high-risk: {', '.join(annex_iii)}. "
                "Articles 9-15, 17, 43, 72, 73 apply."
            ),
            "applicable_articles": _articles_for_tier(RISK_TIER_HIGH),
            "answers": answers,
        }

    if annex_iii and claims_exemption:
        return {
            "tier": RISK_TIER_HIGH,
            "rationale": (
                f"Annex III categories {', '.join(annex_iii)} but Article 6(3) exemption claimed. "
                "Provider must document rationale in technical documentation; conformity assessment "
                "may still apply if exemption is contested by a market surveillance authority."
            ),
            "applicable_articles": _articles_for_tier(RISK_TIER_HIGH),
            "answers": answers,
        }

    # GPAI provider track
    if is_gpai:
        return {
            "tier": RISK_TIER_GPAI,
            "rationale": (
                "Provider of a general-purpose AI model. Articles 53 (transparency, training-data "
                "summary, copyright) and 55 (systemic-risk model evaluations) apply if model meets "
                "the systemic-risk threshold."
            ),
            "applicable_articles": [],  # GPAI articles handled separately in Sprint 2+
            "answers": answers,
        }

    # Article 50 — limited risk transparency
    if is_chatbot:
        return {
            "tier": RISK_TIER_LIMITED,
            "rationale": (
                "Generative or human-interaction AI. Article 50 transparency obligations apply: "
                "users must be informed they are interacting with AI, and synthetic content must "
                "be machine-readable as such."
            ),
            "applicable_articles": [a["article"] for a in EU_AI_ACT_ARTICLES
                                    if RISK_TIER_LIMITED in a["applicable_to"]],
            "answers": answers,
        }

    # Default — minimal risk
    return {
        "tier": RISK_TIER_MINIMAL,
        "rationale": (
            "No prohibited use cases, not on Annex III, not generative/chatbot, not a GPAI provider. "
            "Voluntary best-practice tracking only — no EU AI Act obligations."
        ),
        "applicable_articles": [],
        "answers": answers,
    }


def compute_scorecard(
    tier: str,
    enabled_controls: set[str] | None = None,
) -> dict[str, Any]:
    """Compute per-article coverage + an overall score for an agent.

    ``enabled_controls`` is the set of ACP Q-control codes the agent currently
    runs (e.g., {"Q1", "Q4", "Q10", "Q14", ...}). When None, scoring assumes
    all controls listed in articles are enabled (best-case rendering).

    Returns::

        {
            "tier": str,
            "articles": [
                {"article": "9", "title": "...", "score": 0.8,
                 "controls_required": ["Q9","Q14","Q23"],
                 "controls_present": ["Q9","Q14"],
                 "controls_missing": ["Q23"],
                 "coverage_pct": 80,
                 "weighted_score": 0.53},  # score * (coverage_pct/100)
                ...
            ],
            "overall_score": 0.74,    # mean of weighted_score across applicable articles
            "applicable_count": 11,
            "fully_satisfied_count": 4,
        }
    """
    applicable = [a for a in EU_AI_ACT_ARTICLES if tier in a["applicable_to"]]
    enabled = enabled_controls if enabled_controls is not None else None

    rows: list[dict[str, Any]] = []
    for a in applicable:
        required = list(a["acp_controls"])
        if not required:
            # Pure-artifact articles (11, 17, 43, 73 partially) — score by
            # coverage_pct as the rendered-template ceiling.
            score = 1.0 if a["coverage_pct"] >= 80 else (a["coverage_pct"] / 100)
            present: list[str] = []
            missing: list[str] = []
        elif enabled is None:
            score = 1.0
            present = required
            missing = []
        else:
            present = [c for c in required if c in enabled]
            missing = [c for c in required if c not in enabled]
            score = (len(present) / len(required)) if required else 1.0

        weighted = score * (a["coverage_pct"] / 100)
        rows.append({
            "article": a["article"],
            "title": a["title"],
            "score": round(score, 2),
            "controls_required": required,
            "controls_present": present,
            "controls_missing": missing,
            "coverage_pct": a["coverage_pct"],
            "weighted_score": round(weighted, 2),
            "pack_artifact": a["pack_artifact"],
        })

    overall = (sum(r["weighted_score"] for r in rows) / len(rows)) if rows else 0.0
    fully_satisfied = sum(1 for r in rows if r["score"] >= 1.0 and not r["controls_missing"])

    return {
        "tier": tier,
        "tier_label": RISK_TIER_LABELS.get(tier, tier),
        "articles": rows,
        "overall_score": round(overall, 2),
        "applicable_count": len(rows),
        "fully_satisfied_count": fully_satisfied,
    }


def _articles_for_tier(tier: str) -> list[str]:
    return [a["article"] for a in EU_AI_ACT_ARTICLES if tier in a["applicable_to"]]
