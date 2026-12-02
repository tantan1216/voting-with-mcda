"""Small, dependency-free text helpers used by the policy suggestion tool.

The project deliberately avoids a heavy NLP pipeline: the demonstration only
needs predictable keyword extraction and policy-topic suggestions that can run
anywhere Python runs.
"""
import re
from collections import Counter

URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
NON_WORD_RE = re.compile(r"[^a-z0-9\s]")
SPACE_RE = re.compile(r"\s+")
SENTENCE_RE = re.compile(r"[.!?;]+|\n+")

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "also", "am",
    "an", "and", "any", "are", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "both", "but", "by", "can", "could", "did",
    "do", "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "get", "got", "had", "has", "have", "having", "he", "her",
    "here", "hers", "herself", "him", "himself", "his", "how", "i", "if",
    "in", "into", "is", "it", "its", "itself", "just", "me", "more", "most",
    "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once",
    "only", "or", "other", "our", "ours", "ourselves", "out", "over", "own",
    "same", "she", "should", "so", "some", "such", "than", "that", "the",
    "their", "theirs", "them", "themselves", "then", "there", "these", "they",
    "this", "those", "through", "to", "too", "under", "until", "up", "very",
    "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
    "yourselves", "shall", "may", "might", "must", "make", "made", "take",
    "want", "need", "needs", "help", "improve", "improving", "ensure",
}


def clean_text(text):
    """Lower-case, strip URLs and punctuation, and collapse whitespace.

    >>> clean_text("Visit https://x.y/z NOW!!!  Fix   wifi.")
    'visit now fix wifi'
    """
    if not text:
        return ""
    value = str(text).lower()
    value = URL_RE.sub(" ", value)
    value = NON_WORD_RE.sub(" ", value)
    return SPACE_RE.sub(" ", value).strip()


def tokenize(text):
    """Return cleaned word tokens (punctuation and URLs removed)."""
    cleaned = clean_text(text)
    return cleaned.split() if cleaned else []


def extract_keywords(text, limit=12):
    """Return the most useful keywords, most frequent first then first seen."""
    tokens = [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 2]
    if not tokens:
        return []
    counts = Counter(tokens)
    first_seen = {}
    for index, token in enumerate(tokens):
        first_seen.setdefault(token, index)
    ordered = sorted(counts, key=lambda token: (-counts[token], first_seen[token]))
    return ordered[:limit]


def split_sentences(text):
    """Split raw text into non-empty sentences without losing original words."""
    if not text:
        return []
    return [part.strip() for part in SENTENCE_RE.split(str(text)) if part.strip()]


def keyword_set(text):
    """Convenience wrapper returning tokens as a set."""
    return set(tokenize(text))
