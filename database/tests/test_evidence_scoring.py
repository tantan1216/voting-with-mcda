"""Unit tests for the transparent evidence auto-scoring assistant."""
from nlp.evidence_scorer import suggest_score


def test_no_evidence_scores_one():
    result = suggest_score("Integrity", "", "")
    assert result["score"] == 1
    assert result["confidence"] == "low"


def test_detailed_documented_evidence_scores_high():
    result = suggest_score(
        "Competence",
        "Managed a P50,000 events budget without deficit over two terms and delivered "
        "12 events with zero audit findings.",
        "Office of Student Affairs, Events Office Financial Report, Ref. OSA-2025-0142, "
        "12 May 2025, https://plmun.edu.ph/reports/osa-2025",
    )
    assert result["score"] >= 8
    assert result["label_level"] == "good"
    assert result["confidence"] == "high"


def test_missing_source_caps_the_score():
    result = suggest_score(
        "Competence",
        "Managed a P50,000 events budget without deficit over two terms and delivered 12 events.",
        "",
    )
    assert result["score"] <= 5


def test_opinion_only_evidence_scores_low():
    result = suggest_score("Integrity", "Good and hardworking.", "Facebook post")
    assert result["score"] <= 3
    assert result["label_level"] == "bad"


def test_more_detail_does_not_lower_the_suggestion():
    short = suggest_score("Leadership Ability", "Led a team.", "Club record, 2025")
    detailed = suggest_score(
        "Leadership Ability",
        "Led a 40-member volunteer drive and coordinated 6 committees for the 2025 "
        "campus clean-up, with 600 student participants.",
        "Student Affairs Office volunteer roster, Ref. OSA-2025-004, 2025",
    )
    assert detailed["score"] >= short["score"]
