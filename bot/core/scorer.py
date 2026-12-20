"""Privacy exposure scoring.

Each finding carries a weight. Within one category only the strongest finding
counts (so ten GPS tags do not outweigh the fact that the photo has GPS), then
category scores are summed and capped at 100.
"""

from __future__ import annotations

from collections.abc import Iterable

from bot.core.models import Category, Finding, RiskLevel

CATEGORY_CAPS: dict[Category, int] = {
    Category.LOCATION: 50,
    Category.DEVICE: 25,
    Category.IDENTITY: 15,
    Category.TIMESTAMP: 12,
    Category.SOFTWARE: 8,
    Category.EMBEDDED: 12,
    Category.OTHER: 15,
    Category.COLOR: 0,
    Category.TECHNICAL: 0,
}

GRADE_THRESHOLDS: tuple[tuple[int, str], ...] = (
    (0, "A+"),
    (9, "A"),
    (24, "B"),
    (44, "C"),
    (64, "D"),
    (84, "E"),
    (100, "F"),
)


def category_scores(findings: Iterable[Finding]) -> dict[Category, int]:
    strongest: dict[Category, int] = {}
    for finding in findings:
        cap = CATEGORY_CAPS.get(finding.category, 0)
        weight = max(0, min(finding.weight, cap))
        if weight > strongest.get(finding.category, 0):
            strongest[finding.category] = weight
    return strongest


def compute_score(findings: Iterable[Finding]) -> int:
    total = sum(category_scores(findings).values())
    return max(0, min(100, total))


def grade_for(score: int) -> str:
    for ceiling, grade in GRADE_THRESHOLDS:
        if score <= ceiling:
            return grade
    return "F"


def score_band(score: int) -> str:
    if score == 0:
        return "clean"
    if score < 25:
        return "low"
    if score < 45:
        return "moderate"
    if score < 65:
        return "high"
    return "severe"


def score_color(score: int) -> str:
    """Hex accent used by the report card for a given exposure score."""
    if score == 0:
        return "#34D399"
    if score < 25:
        return "#60A5FA"
    if score < 45:
        return "#FBBF24"
    if score < 65:
        return "#FB923C"
    return "#F87171"


def risk_color(risk: RiskLevel) -> str:
    return {
        RiskLevel.CRITICAL: "#F87171",
        RiskLevel.HIGH: "#FB923C",
        RiskLevel.MEDIUM: "#FBBF24",
        RiskLevel.LOW: "#60A5FA",
        RiskLevel.INFO: "#94A3B8",
    }[risk]


def summarize_risks(findings: Iterable[Finding]) -> dict[RiskLevel, int]:
    summary = {level: 0 for level in RiskLevel}
    for finding in findings:
        if finding.weight > 0:
            summary[finding.risk] += 1
    return summary


def score_label(score: int) -> str:
    return {
        "clean": "CLEAN",
        "low": "LOW EXPOSURE",
        "moderate": "MODERATE",
        "high": "HIGH EXPOSURE",
        "severe": "SEVERE EXPOSURE",
    }[score_band(score)]
