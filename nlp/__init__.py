"""Lightweight NLP helpers for policy-topic suggestions and source checks."""
from nlp.policy_classifier import (
    POLICY_CATEGORIES,
    classify,
    classify_policies,
    classify_policy,
    classify_policy_text,
    classify_text,
    classify_with_scores,
    describe,
    extract_policy_categories,
    suggest,
    suggest_categories,
    suggest_policy_categories,
    suggestion_payload,
)
from nlp.text_processor import (
    clean_text,
    extract_keywords,
    split_sentences,
    tokenize,
)
from nlp.source_verifier import verify, verify_source
from nlp.llm_source_review import (
    llm_status,
    verify_source_hybrid,
    verify_source_with_ai,
)

get_keywords = extract_keywords
normalise_text = clean_text
normalize_text = clean_text

__all__ = [
    "POLICY_CATEGORIES",
    "classify",
    "classify_policies",
    "classify_policy",
    "classify_policy_text",
    "classify_text",
    "classify_with_scores",
    "clean_text",
    "describe",
    "extract_keywords",
    "extract_policy_categories",
    "get_keywords",
    "llm_status",
    "normalise_text",
    "normalize_text",
    "split_sentences",
    "suggest",
    "suggest_categories",
    "suggest_policy_categories",
    "suggestion_payload",
    "tokenize",
    "verify",
    "verify_source",
    "verify_source_hybrid",
    "verify_source_with_ai",
]
