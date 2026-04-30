"""Article PDF generators.

Public surface::

    generate_article(article_id, agent, evidence, scorecard_row) -> bytes

Maps article IDs (str like "9", "10", "11", ...) to render functions.
"""
from __future__ import annotations

from typing import Any, Callable

from .composites import generate_executive_summary, generate_gap_analysis
from .documentation_articles import (
    generate_article_11,
    generate_article_13,
    generate_article_17,
    generate_article_43,
)
from .runtime_articles import (
    generate_article_09,
    generate_article_10,
    generate_article_12,
    generate_article_14,
    generate_article_15,
    generate_article_72,
    generate_article_73,
)


_REGISTRY: dict[str, Callable[..., bytes]] = {
    "9": generate_article_09,
    "10": generate_article_10,
    "11": generate_article_11,
    "12": generate_article_12,
    "13": generate_article_13,
    "14": generate_article_14,
    "15": generate_article_15,
    "17": generate_article_17,
    "43": generate_article_43,
    "72": generate_article_72,
    "73": generate_article_73,
}


def generate_article(article_id: str, agent: dict, evidence: dict,
                     scorecard_row: dict | None = None) -> bytes:
    fn = _REGISTRY.get(str(article_id))
    if fn is None:
        raise ValueError(f"unknown article id: {article_id}")
    return fn(agent, evidence, scorecard_row or {})


def article_filename(article_id: str) -> str:
    """Map article ID to its position-prefixed zip filename (per plan)."""
    return _FILENAMES[str(article_id)]


_FILENAMES = {
    "9": "01_risk_management_plan.pdf",
    "10": "02_data_governance_record.pdf",
    "11": "03_technical_documentation.pdf",
    "12": "04_record_keeping_summary.pdf",  # CSV files go in 04_record_keeping/
    "13": "05_transparency_notices.pdf",
    "14": "06_human_oversight_protocol.pdf",
    "15": "07_accuracy_robustness_report.pdf",
    "17": "08_quality_mgmt_system.pdf",
    "43": "09_conformity_checklist.pdf",
    "72": "10_post_market_monitoring.pdf",
    "73": "11_incident_register.pdf",
}


__all__ = [
    "generate_article",
    "article_filename",
    "generate_executive_summary",
    "generate_gap_analysis",
]
