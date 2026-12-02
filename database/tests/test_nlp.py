"""Tests for the small NLP helper used by the policy suggestion tool."""
from nlp.policy_classifier import (
    classify_text,
    classify_with_scores,
    suggestion_payload,
)
from nlp.text_processor import clean_text, extract_keywords, split_sentences, tokenize


def test_clean_text_removes_urls_punctuation_and_extra_spaces():
    assert clean_text("Visit https://x.y/z NOW!!!  Fix   wifi.") == "visit now fix wifi"


def test_clean_text_handles_empty_values():
    assert clean_text("") == ""
    assert clean_text(None) == ""


def test_tokenize_uses_cleaned_words():
    assert tokenize("Better Wi-Fi, please!") == ["better", "wi", "fi", "please"]


def test_extract_keywords_ignores_stopwords_and_urls():
    keywords = extract_keywords("We will improve campus wifi and campus safety https://x.y/z")
    assert keywords[:3] == ["campus", "wifi", "safety"]
    assert "https" not in keywords


def test_split_sentences():
    assert split_sentences("One. Two! Three?\nFour") == ["One", "Two", "Three", "Four"]


def test_classify_policy_topics_keeps_mention_order():
    text = ("Students need better mental health support, upgraded campus facilities "
            "like wifi and libraries, and transparent spending reports.")
    assert classify_text(text) == ["Student Welfare", "Campus Facilities", "Transparency"]


def test_classify_multiple_sentences_ranks_topic_discussed_most():
    text = ("We need transparent budgets. We will publish a public report every term. "
            "We also support student welfare.")
    assert classify_text(text)[0] == "Transparency"


def test_classify_returns_empty_list_without_policy_words():
    assert classify_text("Hello and welcome to the orientation.") == []


def test_classify_with_scores_is_transparent():
    matches = classify_with_scores("Fix campus wifi and publish transparent reports")
    assert [m["name"] for m in matches] == ["Campus Facilities", "Transparency"]
    assert all(m["keywords"] >= 1 for m in matches)
    assert all(m["first_index"] >= 0 for m in matches)


def test_suggestion_payload_shape():
    payload = suggestion_payload("Improve student welfare and campus wifi")
    assert set(payload) == {"cleaned_text", "keywords", "matches", "categories"}
    assert "Student Welfare" in payload["categories"]
    assert "Campus Facilities" in payload["categories"]
