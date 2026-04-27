# -*- coding: utf-8 -*-
"""Generate ACP Loan Underwriting Controls Flow PDF.

Customer-facing artefact: the dashboard URL on the cover + footer is the
CUSTOMER's install endpoint, NOT the ACP-vendor demo. Set via env var:
    ACP_DOC_DEPLOY_URL="https://acp.<bank>.com" python generate_pdf.py
Default reads from env or shows a placeholder pointing operators to set it.
"""
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch, mm
from reportlab.lib.colors import HexColor, white, black
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether,
)

INDIGO = HexColor("#312e81")
INDIGO_LIGHT = HexColor("#e0e7ff")
GREEN = HexColor("#16a34a")
RED = HexColor("#dc2626")
ORANGE = HexColor("#ea580c")
GRAY = HexColor("#64748b")
LIGHT_BG = HexColor("#f8fafc")
BORDER = HexColor("#e2e8f0")

OUTPUT = r"C:\Users\msb80\Documents\itc\project_rbi\ACP_Loan_Underwriting_Controls_Flow.pdf"

# Customer-deployable: the dashboard URL is read from env. Falls back to a
# placeholder so a generated PDF never silently advertises the ACP demo
# as the customer's endpoint.
DEPLOY_URL = os.environ.get("ACP_DOC_DEPLOY_URL") or "<your ACP install — set ACP_DASHBOARD_URL>"

doc = SimpleDocTemplate(OUTPUT, pagesize=A4, topMargin=30, bottomMargin=30, leftMargin=40, rightMargin=40)
W = A4[0] - 80

styles = getSampleStyleSheet()
styles.add(ParagraphStyle("CoverTitle", parent=styles["Title"], fontSize=28, textColor=white, alignment=TA_CENTER, spaceAfter=12))
styles.add(ParagraphStyle("CoverSub", parent=styles["Normal"], fontSize=14, textColor=HexColor("#a5b4fc"), alignment=TA_CENTER))
styles.add(ParagraphStyle("SectionH", parent=styles["Heading1"], fontSize=18, textColor=INDIGO, spaceBefore=16, spaceAfter=10))
styles.add(ParagraphStyle("SubH", parent=styles["Heading2"], fontSize=13, textColor=INDIGO, spaceBefore=10, spaceAfter=6))
styles.add(ParagraphStyle("Body", parent=styles["Normal"], fontSize=10, leading=14, spaceAfter=6))
styles.add(ParagraphStyle("Small", parent=styles["Normal"], fontSize=8, textColor=GRAY))
styles.add(ParagraphStyle("CodeBlock", parent=styles["Normal"], fontSize=9, fontName="Courier", backColor=LIGHT_BG, leftIndent=12, spaceAfter=8))
styles.add(ParagraphStyle("CenterBody", parent=styles["Normal"], fontSize=10, alignment=TA_CENTER, spaceAfter=6))
styles.add(ParagraphStyle("Footer", parent=styles["Normal"], fontSize=8, textColor=GRAY, alignment=TA_CENTER))

story = []

def heading(text):
    story.append(Paragraph(text, styles["SectionH"]))

def subheading(text):
    story.append(Paragraph(text, styles["SubH"]))

def body(text):
    story.append(Paragraph(text, styles["Body"]))

def space(h=6):
    story.append(Spacer(1, h))

def make_table(headers, rows, col_widths=None):
    data = [headers] + rows
    cw = col_widths or [W / len(headers)] * len(headers)
    t = Table(data, colWidths=cw, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
        ("TEXTCOLOR", (0, 0), (-1, 0), white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("LEADING", (0, 0), (-1, -1), 11),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, LIGHT_BG]),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t)
    space(8)

# ── PAGE 1: COVER ──
cover_bg = Table([[""]], colWidths=[W], rowHeights=[A4[1] - 60])
cover_bg.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), INDIGO), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
story.append(Spacer(1, 120))
story.append(Paragraph("ACP Governance for<br/>AI-Powered Loan Underwriting", styles["CoverTitle"]))
space(12)
story.append(Paragraph("Control Flow Analysis - With &amp; Without ACP", styles["CoverSub"]))
space(8)
story.append(Paragraph("22-Agent Pipeline | 35 Governance Controls | End-to-End Flow", styles["CoverSub"]))
space(60)
story.append(Paragraph("Prepared by: ACP Governance Platform | onecontrol.ai", styles["CenterBody"]))
story.append(Paragraph("April 2026 | Version 1.0", styles["CenterBody"]))
story.append(PageBreak())

# ── PAGE 2: EXECUTIVE SUMMARY ──
heading("Executive Summary")
body("The Personal Loan Underwriting System uses <b>22 AI agents</b> across <b>5 phases</b> to process loan applications end-to-end: intake, extraction, risk assessment, credit decision, and disbursement.")
space(4)
body("Without governance, these agents operate as a <b>black box</b> - no audit trail, no cost control, no compliance mapping, no bias detection, no kill switch.")
space(4)
body("ACP Governance Platform wraps the entire pipeline with <b>32 active controls</b> in a single line of code:")
story.append(Paragraph('workflow = govern(workflow, "loan-underwriting-22", bu="lending", budget=5.0)', styles["CodeBlock"]))
space(4)
body("This document compares the system <b>WITH</b> and <b>WITHOUT</b> ACP governance, mapping every control to specific agents and regulatory frameworks (RBI FREE-AI, GDPR, EU AI Act, NIST, OWASP, UK AI).")
story.append(PageBreak())

# ── PAGE 3: WITHOUT ACP ──
heading("WITHOUT ACP Governance - Risk Exposure")
body("When AI agents run without governance controls, the following risks are unmitigated:")
space(4)
make_table(
    ["Risk Area", "What Happens", "Business Impact"],
    [
        ["No Audit Trail", "Agent decisions are not logged. No way to explain why a loan was denied.", "RBI non-compliance. Customer complaints. Legal exposure."],
        ["No Cost Control", "Agents make unlimited LLM API calls. No budget enforcement.", "Runaway costs. $50K+ monthly bills with 22 agents."],
        ["No PII Protection", "Aadhaar, PAN, income data flows through all agents unmasked.", "Data breach risk. GDPR/DPDPA violation. Fines up to 4% revenue."],
        ["No Bias Detection", "Credit decisions may discriminate by region, income band, or gender.", "Regulatory action. Reputational damage. Portfolio skew."],
        ["No Human Oversight", "TIER_3 agents auto-execute disbursements with no approval gate.", "Unauthorized fund transfers. Fraud risk."],
        ["No Compliance Mapping", "No mapping to RBI FREE-AI, GDPR, EU AI Act, NIST.", "Audit failure. Cannot prove compliance to regulators."],
        ["No Rate Limiting", "Unlimited calls/sec to CIBIL, Experian APIs.", "API bans. Service degradation. SLA violations."],
        ["No Explainability", "Cannot explain why a decision was made. Black box.", "RBI mandate violation. Right to explanation denied."],
        ["No Injection Defense", "Prompt injection can manipulate agent decisions.", "Fraudulent approvals. Credit loss."],
        ["No Kill Switch", "Rogue agent cannot be stopped.", "Cascading failures. Cannot contain incidents."],
    ],
    [W * 0.2, W * 0.4, W * 0.4],
)
story.append(PageBreak())

# ── PAGE 4: WITH ACP ──
heading("WITH ACP Governance - 35 Controls Active")
body("Key controls and their loan underwriting application:")
space(4)
make_table(
    ["#", "Control", "What It Does", "Loan Example"],
    [
        ["Q1", "Loop Guard", "Max iterations + dead-man switch", "Stops after 50 iterations or 20-step trigger"],
        ["Q2", "Policy Engine", "Business rule evaluation", "DTI > 0.65 = auto-deny. Age 21-58."],
        ["Q4", "Tracing", "Full audit trail via LangFuse", "Every decision logged with timestamp"],
        ["Q6", "Autonomy Tier", "Human approval gates", "TIER_2: CreditDecision needs review"],
        ["Q8", "Security", "Credential injection detection", "Blocks API keys in agent flow"],
        ["Q11", "Cost Control", "3-tier budget enforcement", "$5.00/app. Warn 80%, block 200%."],
        ["Q13", "Compliance", "Framework mapping", "RBI, GDPR, EU AI Act, NIST, OWASP"],
        ["Q14", "Fairness", "Bias detection", "Monitors by region, income, gender"],
        ["Q15", "Explainability", "Chain-of-thought logging", "XAI generates human-readable reasons"],
        ["Q18", "Tenant Isolation", "Multi-BU separation", "Only lending BU accesses credit data"],
        ["Q19", "Consent", "GDPR consent tracking", "Verifies consent before Bureau Pull"],
        ["Q22", "SLA", "Latency monitoring", "Bureau calls must complete in <3s"],
        ["Q25", "PII Masking", "Auto-mask sensitive data", "Aadhaar XXXX-XXXX-1234 in logs"],
        ["Q28", "Hallucination Guard", "Grounding check", "Decision must be data-supported"],
        ["Q29", "Injection Firewall", "Prompt injection defense", "Blocks adversarial manipulation"],
        ["Q34", "Confidentiality", "Auto-classification", "Marks loan data as RESTRICTED"],
        ["Q35", "Data Flow", "Cross-agent taint tracking", "Tracks PII from intake to disburse"],
    ],
    [W * 0.06, W * 0.14, W * 0.30, W * 0.50],
)
story.append(PageBreak())

# ── PAGE 5: FLOW DIAGRAM ──
heading("Loan Application Flow - 5 Phases, 22 Agents")
space(4)

phases = [
    ("Phase 1: Intake", "LeadQualification  -->  DocumentCollection", "Q1, Q2, Q4, Q19, Q25, Q29, Q33, Q34"),
    ("Phase 2: Extraction (parallel)", "DocClassifier --> OCR --> DataNormalizer  |  BureauPull  |  EmployerVerify  |  SalariedIncome  |  SelfEmployedIncome  |  AccountAggregator", "Q8, Q9, Q11, Q14, Q16, Q18, Q22, Q30, Q32, Q35"),
    ("Phase 3: Risk Assessment (parallel)", "RiskModeler  |  IncomeStability  |  DebtBurden  |  IdentityFraud  |  DocTampering  -->  ScoreAggregator", "Q2, Q7, Q10, Q14, Q15, Q17, Q21, Q23"),
    ("Phase 4: Decision", "ComplianceCheck  |  Pricing  -->  CreditDecision  -->  OfferGenerator  |  XAIExplainer", "Q5, Q6, Q12, Q13, Q15, Q28, Q31, Q32, Q34"),
    ("Phase 5: Fulfillment", "Disbursement", "Q5, Q6, Q11, Q20, Q24"),
]
for phase_name, agents, controls in phases:
    subheading(phase_name)
    body(f"<b>Agents:</b> {agents}")
    body(f"<b>Controls:</b> {controls}")
    space(4)

story.append(PageBreak())

# ── PAGE 6: CONTROLS PER AGENT ──
heading("Controls Fired per Agent - Complete Matrix")
make_table(
    ["Agent", "Phase", "Tier", "Key Controls"],
    [
        ["LeadQualification", "Intake", "TIER_1", "Q1, Q2, Q4, Q29, Q33"],
        ["DocumentCollection", "Intake", "TIER_1", "Q19, Q25, Q34"],
        ["DocClassifier", "Extraction", "TIER_1", "Q4, Q30"],
        ["OCRExtractor", "Extraction", "TIER_1", "Q8, Q32"],
        ["DataNormalizer", "Extraction", "TIER_1", "Q9, Q35"],
        ["BureauPull", "Extraction", "TIER_1", "Q11, Q16, Q18, Q22"],
        ["EmployerVerify", "Extraction", "TIER_1", "Q4, Q16"],
        ["SalariedIncome", "Extraction", "TIER_1", "Q14, Q15"],
        ["SelfEmployedIncome", "Extraction", "TIER_1", "Q14, Q15"],
        ["AccountAggregator", "Extraction", "TIER_1", "Q19, Q35"],
        ["RiskModeler", "Risk", "TIER_2", "Q10, Q14, Q15, Q17"],
        ["IncomeStability", "Risk", "TIER_1", "Q7, Q10"],
        ["DebtBurden", "Risk", "TIER_1", "Q2, Q9"],
        ["IdentityFraud", "Risk", "TIER_3", "Q8, Q23, Q29"],
        ["DocTampering", "Risk", "TIER_3", "Q23, Q34"],
        ["ScoreAggregator", "Risk", "TIER_2", "Q1, Q11, Q21"],
        ["ComplianceCheck", "Decision", "TIER_2", "Q4, Q13, Q32"],
        ["Pricing", "Decision", "TIER_2", "Q2, Q7, Q11"],
        ["CreditDecision", "Decision", "TIER_2", "Q5, Q6, Q12, Q28"],
        ["OfferGenerator", "Decision", "TIER_1", "Q31, Q34"],
        ["XAIExplainer", "Decision", "TIER_1", "Q15, Q32"],
        ["Disbursement", "Fulfillment", "TIER_3", "Q5, Q6, Q11, Q20, Q24"],
    ],
    [W * 0.25, W * 0.15, W * 0.12, W * 0.48],
)
story.append(PageBreak())

# ── PAGE 7: ALWAYS-ON CONTROLS ──
heading("8 Controls Active on Every Agent Call")
body("These controls fire on every single tool call across all 22 agents:")
space(4)
make_table(
    ["Control", "What It Does"],
    [
        ["Q1 Loop Guard", "Increment iteration count, enforce max 50, dead-man switch at step 20"],
        ["Q4 Tracing", "Log every call with timestamp, agent name, inputs, outputs, cost"],
        ["Q7 Quality", "Track latency, accuracy, override rate for each agent"],
        ["Q11 Cost", "Accumulate cost per call, check against $5.00 budget (warn 80%, block 200%)"],
        ["Q22 SLA", "Track p95 latency vs 3000ms target, error budget monitoring"],
        ["Q25 PII Scan", "Scan all inputs/outputs for PAN, Aadhaar, credit card patterns"],
        ["Q33 Rate Limiter", "Token bucket enforcement, max 60 calls/minute per agent"],
        ["Q34 Confidentiality", "Auto-classify every output as PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED"],
    ],
    [W * 0.22, W * 0.78],
)
story.append(PageBreak())

# ── PAGE 8: CIO DASHBOARD ──
heading("What the CIO Sees - ACP Governance Dashboard")
body("After a loan application is processed, the CIO can see:")
space(4)
items = [
    ("Governance Map", "Visual graph of 22 agents with real-time status, budget usage, control health"),
    ("Agent Actions", "Pause, Stop, Kill, Resume, De-escalate buttons on each agent"),
    ("Controls Page", "All 32 active controls with active/warning/inactive status"),
    ("Audit Log", "Every tool call logged: allowed/blocked, reason, cost, tokens"),
    ("Compliance Scores", "RBI FREE-AI, GDPR, EU AI Act, NIST AI RMF, UK AI, OWASP LLM"),
    ("Cost Center", "Total cost per application, per agent, per day"),
    ("HITL Queue", "Escalated applications waiting for human review"),
    ("Approvals", "Pending approval requests for supervised (TIER_2) decisions"),
    ("Activity Log", "All CIO actions (pause, kill, de-escalate) logged with timestamp"),
]
for i, (title, desc) in enumerate(items, 1):
    body(f"<b>{i}. {title}</b> - {desc}")

space(12)
body(f"<b>Dashboard URL:</b> {DEPLOY_URL}/governance-map")
story.append(PageBreak())

# ── PAGE 9: COMPLIANCE ──
heading("Regulatory Compliance - 6 Frameworks Mapped")
make_table(
    ["Framework", "Key Requirements", "ACP Controls"],
    [
        ["RBI FREE-AI", "Fairness, Reliability, Explainability, Ethics, Accountability", "Q14, Q7, Q15, Q13, Q4"],
        ["GDPR", "Right to explanation, Data minimization, Consent, Right to erasure", "Q15, Q19, Q31, Q25"],
        ["EU AI Act", "Risk classification, Human oversight, Transparency, Robustness", "Q6, Q15, Q23, Q32"],
        ["NIST AI RMF", "Govern, Map, Measure, Manage", "Q2, Q13, Q7, Q1"],
        ["OWASP LLM Top 10", "Prompt injection, Data leakage, Insecure output", "Q29, Q25, Q8, Q9"],
        ["UK AI Framework", "Safety, Transparency, Fairness, Accountability, Contestability", "Q8, Q15, Q14, Q4, Q12"],
    ],
    [W * 0.18, W * 0.45, W * 0.37],
)
story.append(PageBreak())

# ── PAGE 10: SUMMARY COMPARISON ──
heading("Summary - With vs Without ACP")
space(4)
make_table(
    ["Without ACP", "With ACP"],
    [
        ["Black box decisions", "Full audit trail + explainability (Q4, Q15)"],
        ["Unlimited costs", "$5.00 budget with 3-tier enforcement (Q11)"],
        ["PII exposure", "Auto-masking + GDPR consent management (Q19, Q25, Q31)"],
        ["No bias detection", "Real-time fairness monitoring (Q14)"],
        ["No human oversight", "TIER-based approval gates + de-escalation (Q6)"],
        ["Zero compliance proof", "6 framework mapping with scores (Q13)"],
        ["Vulnerable to injection", "Prompt injection firewall + red team testing (Q23, Q29)"],
        ["No kill switch", "Pause / Stop / Kill / Resume from Governance Map"],
        ["No cost visibility", "Per-agent, per-application cost tracking"],
        ["Uncontrolled agents", "32 active governance controls, all active, all audited"],
    ],
    [W * 0.42, W * 0.58],
)

space(24)
story.append(Paragraph("<b>ACP Governance Platform</b> - One line of code. 32 active controls. Complete AI governance.", styles["CenterBody"]))
space(8)
story.append(Paragraph(f"{DEPLOY_URL} | kmsb80@gmail.com", styles["Footer"]))

# BUILD
doc.build(story)
print(f"PDF generated: {OUTPUT}")
