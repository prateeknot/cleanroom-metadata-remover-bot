"""Privacy scoring tests."""

from __future__ import annotations

from bot.core.models import Category, Finding, RiskLevel
from bot.core.scorer import (
    category_scores,
    compute_score,
    grade_for,
    risk_color,
    score_band,
    score_color,
    score_label,
    summarize_risks,
)


def finding(key, category, weight, risk=RiskLevel.HIGH):
    return Finding(key, category, key, "value", risk, weight)


def test_empty_findings_score_zero():
    assert compute_score([]) == 0
    assert grade_for(0) == "A+"
    assert score_band(0) == "clean"


def test_gps_alone_is_fifty_points():
    score = compute_score([finding("gps", Category.LOCATION, 50, RiskLevel.CRITICAL)])
    assert score == 50
    assert grade_for(50) == "D"


def test_category_takes_only_the_strongest_finding():
    findings = [
        finding("gps1", Category.LOCATION, 50, RiskLevel.CRITICAL),
        finding("gps2", Category.LOCATION, 10, RiskLevel.MEDIUM),
        finding("gps3", Category.LOCATION, 8, RiskLevel.LOW),
    ]
    assert compute_score(findings) == 50
    assert category_scores(findings)[Category.LOCATION] == 50


def test_category_caps_are_enforced():
    findings = [
        finding("serial", Category.DEVICE, 999, RiskLevel.CRITICAL),
        finding("xmp", Category.OTHER, 999, RiskLevel.HIGH),
    ]
    assert category_scores(findings)[Category.DEVICE] == 25
    assert category_scores(findings)[Category.OTHER] == 15
    assert compute_score(findings) == 40


def test_total_is_capped_at_hundred():
    findings = [
        finding("gps", Category.LOCATION, 50, RiskLevel.CRITICAL),
        finding("serial", Category.DEVICE, 25, RiskLevel.CRITICAL),
        finding("artist", Category.IDENTITY, 15, RiskLevel.MEDIUM),
        finding("timestamp", Category.TIMESTAMP, 12, RiskLevel.MEDIUM),
        finding("xmp", Category.OTHER, 15, RiskLevel.HIGH),
        finding("thumb", Category.EMBEDDED, 12, RiskLevel.HIGH),
        finding("software", Category.SOFTWARE, 8, RiskLevel.LOW),
    ]
    assert compute_score(findings) == 100


def test_informational_findings_do_not_score():
    findings = [
        finding("settings", Category.TECHNICAL, 0, RiskLevel.INFO),
        finding("icc", Category.COLOR, 5, RiskLevel.INFO),
    ]
    assert compute_score(findings) == 0
    assert grade_for(0) == "A+"


def test_grade_thresholds():
    expected = {
        0: "A+",
        1: "A",
        9: "A",
        10: "B",
        24: "B",
        25: "C",
        44: "C",
        45: "D",
        64: "D",
        65: "E",
        84: "E",
        85: "F",
        100: "F",
    }
    for score, grade in expected.items():
        assert grade_for(score) == grade


def test_bands_labels_and_colors():
    assert score_band(10) == "low"
    assert score_band(30) == "moderate"
    assert score_band(50) == "high"
    assert score_band(90) == "severe"
    assert score_label(0) == "CLEAN"
    assert score_label(90) == "SEVERE EXPOSURE"
    assert score_color(0) == "#34D399"
    assert score_color(100) == "#F87171"
    assert risk_color(RiskLevel.CRITICAL) == "#F87171"
    assert risk_color(RiskLevel.INFO) == "#94A3B8"


def test_summarize_risks_ignores_informational():
    summary = summarize_risks(
        [
            finding("a", Category.LOCATION, 50, RiskLevel.CRITICAL),
            finding("b", Category.DEVICE, 20, RiskLevel.HIGH),
            finding("c", Category.TECHNICAL, 0, RiskLevel.INFO),
        ]
    )
    assert summary[RiskLevel.CRITICAL] == 1
    assert summary[RiskLevel.HIGH] == 1
    assert summary[RiskLevel.INFO] == 0
