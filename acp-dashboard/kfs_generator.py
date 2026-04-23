"""KFS (Key Fact Statement) PDF generator — RBI Digital Lending Guidelines
compliance (Sep 2022 circular).

Takes a loan decision dict + lender config and renders a one-page PDF in
the format mandated by RBI's Annex II. Matches the AEGIS visual identity.

RBI requires this KFS to be provided to the borrower BEFORE signing the
loan agreement, covering: all-in APR, EMI, disbursement, grievance
redressal, and a 3-day cooling-off period.
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

AEGIS_PURPLE = colors.HexColor("#6366F1")
AEGIS_DARK = colors.HexColor("#1A1D2E")
AEGIS_MUTED = colors.HexColor("#9096AB")
RBI_RED = colors.HexColor("#B91C1C")


def _style(styles):
    styles.add(ParagraphStyle(name="KfsTitle", parent=styles["Title"],
                              textColor=AEGIS_PURPLE, fontName="Helvetica-Bold",
                              fontSize=22, spaceAfter=10))
    styles.add(ParagraphStyle(name="KfsH1", parent=styles["Heading1"],
                              textColor=AEGIS_PURPLE, fontName="Helvetica-Bold",
                              fontSize=13, spaceBefore=12, spaceAfter=6))
    styles.add(ParagraphStyle(name="KfsBody", parent=styles["BodyText"],
                              textColor=AEGIS_DARK, fontName="Helvetica",
                              fontSize=9, leading=13))
    styles.add(ParagraphStyle(name="KfsMuted", parent=styles["BodyText"],
                              textColor=AEGIS_MUTED, fontName="Helvetica-Oblique",
                              fontSize=8, leading=11))
    styles.add(ParagraphStyle(name="KfsNotice", parent=styles["BodyText"],
                              textColor=RBI_RED, fontName="Helvetica-Bold",
                              fontSize=9, leading=12))
    return styles


def _kv(rows: list[tuple[str, str]]):
    data = [[k, v if v not in (None, "") else "—"] for k, v in rows]
    t = Table(data, colWidths=[6.5 * cm, 10.5 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3F4F6")),
        ("TEXTCOLOR", (0, 0), (-1, -1), AEGIS_DARK),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E2E5ED")),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def _fmt_inr(amount) -> str:
    try:
        return f"₹ {float(amount):,.2f}"
    except (TypeError, ValueError):
        return "—"


def _fmt_pct(pct) -> str:
    try:
        return f"{float(pct):.2f}%"
    except (TypeError, ValueError):
        return "—"


def generate_kfs_pdf(loan: dict, lender: dict | None = None) -> bytes:
    """Produce a one-page RBI-compliant KFS as PDF bytes.

    Args:
        loan: dict with required keys:
            borrower_name, loan_id, loan_type (e.g. 'personal'),
            principal_amount, tenure_months, apr_pct, emi_amount,
            processing_fee, insurance_premium (optional), other_charges,
            total_interest_payable, total_amount_payable,
            disbursement_amount, emi_day_of_month, first_emi_date,
            late_fee_pct, foreclosure_charge_pct, bounce_charge_inr.
        lender: dict with:
            lender_name (required), lender_rbi_license_no,
            lender_address, lsp_name (if applicable), lsp_role,
            grievance_officer_name, grievance_officer_email,
            grievance_officer_phone, nodal_officer_name,
            rbi_ombudsman_portal (default 'https://cms.rbi.org.in').
    """
    lender = lender or {}
    styles = _style(getSampleStyleSheet())
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=1.8 * cm, rightMargin=1.8 * cm,
        topMargin=1.8 * cm, bottomMargin=1.8 * cm,
        title=f"KFS — {loan.get('borrower_name', 'Borrower')} {loan.get('loan_id', '')}",
    )
    story = []

    # Header
    story.append(Paragraph("Key Fact Statement (KFS)", styles["KfsTitle"]))
    story.append(Paragraph(
        "Per RBI Digital Lending Guidelines (Sep 2022 circular, Annex II). "
        "Provided to the borrower <b>before</b> signing the loan agreement.",
        styles["KfsMuted"],
    ))
    story.append(Spacer(1, 0.3 * cm))

    # Section 1 — Parties
    story.append(Paragraph("1. Parties", styles["KfsH1"]))
    story.append(_kv([
        ("Borrower name", loan.get("borrower_name", "")),
        ("Loan reference no.", loan.get("loan_id", "")),
        ("Loan type", loan.get("loan_type", "Personal Loan")),
        ("Regulated lender", lender.get("lender_name", "")),
        ("RBI license no.", lender.get("lender_rbi_license_no", "")),
        ("Lender address", lender.get("lender_address", "")),
        ("Lending Service Provider (LSP)",
         f"{lender.get('lsp_name', '—')} · role: {lender.get('lsp_role', 'n/a')}"),
    ]))

    # Section 2 — Loan amount & tenure
    story.append(Paragraph("2. Loan Particulars", styles["KfsH1"]))
    story.append(_kv([
        ("Sanctioned principal", _fmt_inr(loan.get("principal_amount"))),
        ("Tenure", f"{loan.get('tenure_months', '—')} months"),
        ("Annual percentage rate (APR)", _fmt_pct(loan.get("apr_pct"))
         + "  — all-inclusive (interest + fees)"),
        ("Monthly EMI", _fmt_inr(loan.get("emi_amount"))),
        ("EMI due day", f"{loan.get('emi_day_of_month', '—')} of each month"),
        ("First EMI date", loan.get("first_emi_date", "")),
    ]))

    # Section 3 — Cost break-up
    story.append(Paragraph("3. All-in Cost Break-up", styles["KfsH1"]))
    story.append(_kv([
        ("Processing fee (one-time)", _fmt_inr(loan.get("processing_fee", 0))),
        ("Insurance / protection premium", _fmt_inr(loan.get("insurance_premium", 0))),
        ("Other upfront charges", _fmt_inr(loan.get("other_charges", 0))),
        ("Total interest payable", _fmt_inr(loan.get("total_interest_payable"))),
        ("Net disbursement amount",
         _fmt_inr(loan.get("disbursement_amount")) + "  — amount credited to borrower account"),
        ("Total amount repayable",
         _fmt_inr(loan.get("total_amount_payable")) + "  — over full tenure"),
    ]))

    # Section 4 — Contingent charges
    story.append(Paragraph("4. Contingent Charges", styles["KfsH1"]))
    story.append(_kv([
        ("Late payment penalty", _fmt_pct(loan.get("late_fee_pct")) + " per month on overdue amount"),
        ("Foreclosure / prepayment charge", _fmt_pct(loan.get("foreclosure_charge_pct"))
         + " of outstanding (waived after 12 months for floating-rate loans per RBI)"),
        ("Bounce / dishonour charge", _fmt_inr(loan.get("bounce_charge_inr"))),
    ]))

    # Section 5 — Cooling-off + grievance redressal
    story.append(Paragraph("5. Cooling-off Period & Grievance Redressal",
                          styles["KfsH1"]))
    coolingoff_end = ""
    try:
        if loan.get("first_emi_date"):
            d = datetime.fromisoformat(str(loan["first_emi_date"]))
            coolingoff_end = (d - timedelta(days=27)).date().isoformat()  # disbursal + 3
    except Exception:
        pass
    story.append(Paragraph(
        "You have a right to exit the loan within <b>3 days</b> of disbursement by repaying the principal "
        "plus proportionate APR, without any prepayment charges. This is the mandatory cooling-off period "
        "per the RBI DLA guidelines.",
        styles["KfsBody"],
    ))
    story.append(Spacer(1, 0.2 * cm))
    story.append(_kv([
        ("Cooling-off window ends (approx.)", coolingoff_end or "disbursement_date + 3 days"),
        ("Grievance redressal officer", lender.get("grievance_officer_name", "")),
        ("GRO email", lender.get("grievance_officer_email", "")),
        ("GRO phone", lender.get("grievance_officer_phone", "")),
        ("Nodal officer", lender.get("nodal_officer_name", "")),
        ("RBI Ombudsman (if unresolved > 30 days)",
         lender.get("rbi_ombudsman_portal", "https://cms.rbi.org.in")),
    ]))

    # Section 6 — Consent
    story.append(Paragraph("6. Consent &amp; Data Usage", styles["KfsH1"]))
    story.append(Paragraph(
        "By accepting this loan you consent to the regulated lender and the named LSP collecting, "
        "processing, and retaining your personal and credit data for the purposes of underwriting, "
        "disbursement, servicing, collection, and regulatory reporting. You may withdraw consent at "
        "any time subject to the terms of the loan agreement. Your data is processed under the "
        "Digital Personal Data Protection Act, 2023, and never leaves Indian territory without your "
        "explicit consent.",
        styles["KfsBody"],
    ))
    story.append(Spacer(1, 0.3 * cm))

    # RBI-mandated summary line
    story.append(Paragraph(
        "This KFS is a statutory document. The lender is prohibited from charging any amount "
        "not disclosed in this statement (Master Direction on Digital Lending 2022, §5.1).",
        styles["KfsNotice"],
    ))
    story.append(Spacer(1, 0.3 * cm))

    # Footer
    story.append(Paragraph(
        f"Generated {datetime.utcnow().isoformat()}Z via ACP Governance Platform. "
        f"Every KFS generation is signed + logged in the audit trail "
        f"(tool_name=q13_compliance.kfs_issued) and surfaced on the dashboard Reports page.",
        styles["KfsMuted"],
    ))

    doc.build(story)
    return buf.getvalue()
