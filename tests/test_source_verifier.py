"""Tests for the transparent rule-based source-verification assistant."""
from nlp.source_verifier import verify_source


def test_blank_source_is_not_verifiable():
    result = verify_source("")
    assert result["suggested_status"] == "unverified"
    assert result["score"] == 0
    assert result["signals"] == []


def test_official_url_with_document_and_date_looks_verifiable():
    result = verify_source(
        "https://plmun.edu.ph/records/2025/leadership-report.pdf",
        "Led a 40-member volunteer drive.",
    )
    assert result["is_url"] is True
    assert result["domain"] == "plmun.edu.ph"
    assert result["suggested_status"] == "verified"
    assert result["verdict"] == "Looks verifiable"
    assert any("trusted-source" in signal["detail"] for signal in result["signals"])


def test_placeholder_or_fictional_source_can_never_be_verified():
    result = verify_source("Demo: fictional class report 2025")
    assert result["suggested_status"] == "unverified"
    assert result["verdict_level"] == "bad"
    assert any(signal["label"] == "Placeholder or fictional wording" for signal in result["signals"])


def test_social_media_reference_is_flagged_and_not_verified():
    result = verify_source("screenshot of a facebook post")
    assert result["suggested_status"] == "unverified"
    assert any(signal["label"] == "Informal or unverifiable source" for signal in result["signals"])


def test_named_office_record_with_reference_is_partially_checkable():
    result = verify_source(
        "Registrar office record, reference no. 2025-114, issued 2025",
        "Registered as a student leader.",
    )
    assert result["suggested_status"] in ("verified", "unverified")
    assert result["score"] > 0
    labels = {signal["label"] for signal in result["signals"]}
    assert "Named office or body" in labels
    assert "Dated reference" in labels
