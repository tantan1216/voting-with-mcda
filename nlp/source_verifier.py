"""Transparent rule-based source verification for administrator evidence.

This is a local, explainable "AI" assistant. It does not fetch the web and it
does not prove that a document exists. Instead it reviews the source text the
administrator entered and flags whether the reference is specific, checkable,
and likely to be authoritative, or whether it looks vague, opinion-based, or
fictional. Every point is reported as a signal so the administrator can see
why a status was suggested.
"""
import re
from urllib.parse import urlparse

OFFICIAL_SUFFIXES = (".gov.ph", ".edu.ph", ".gov", ".edu", ".mil", ".ac.uk", ".org.ph")
TRUSTED_DOMAINS = {
    "plmun.edu.ph", "plmun.edu", "ched.gov.ph", "deped.gov.ph",
    "comelec.gov.ph", "pna.gov.ph", "inquirer.net", "rappler.com",
    "gmanetwork.com", "philstar.com", "mb.com.ph", "businessworld.com.ph",
}

DOCUMENT_WORDS = (
    "report", "minutes", "certificate", "certification", "record", "records",
    "log", "ledger", "memo", "memorandum", "resolution", "receipt", "roster",
    "transcript", "survey", "audit", "inventory", "policy", "archive",
    "publication", "notice", "register", "attendance", "clearance", "journal",
    "masthead", "summary", "flyer", "programme", "program", "agenda",
)
OFFICE_WORDS = (
    "office", "registrar", "department", "committee", "council", "commission",
    "secretary", "treasurer", "adviser", "advisor", "dean", "faculty",
    "administration", "university", "college", "student affairs",
)
VAGUE_WORDS = (
    "n/a", "na", "none", "unknown", "unspecified", "various", "somewhere",
    "someone", "somebody", "everyone knows", "common knowledge", "trust me",
    "no source", "no reference", "not sure", "unverified",
)
SOCIAL_WORDS = (
    "screenshot", "facebook", "fb post", "instagram", "tiktok", "twitter",
    "x post", "social media", "group chat", "word of mouth", "heard from",
    "friend said", "rumor", "rumour", "anonymous message",
)
PLACEHOLDER_WORDS = (
    "demo", "fictional", "sample", "placeholder", "example only", "test data",
    "lorem", "dummy", "make-believe", "make believe",
)
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "has",
    "have", "had", "their", "they", "them", "his", "her", "our", "your", "you",
    "not", "but", "are", "been", "being", "into", "over", "under", "than",
    "then", "there", "these", "those", "will", "would", "could", "should",
    "about", "after", "before", "during", "while", "where", "when", "what",
    "which", "who", "how", "why", "all", "any", "can", "may", "also", "more",
    "most", "such", "only", "very", "just", "per", "via",
}


def _has_word(text, word):
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def _hits(text, words):
    return sorted({word for word in words if _has_word(text, word)})


def _words(text):
    return {
        word for word in re.findall(r"[a-z0-9]+", text.lower())
        if len(word) > 2 and word not in STOPWORDS
    }


def _add(signals, level, label, detail):
    signals.append({"level": level, "label": label, "detail": detail})


def verify_source(source, claim=""):

    source = (source or "").strip()
    claim = (claim or "").strip()
    lower = source.lower()
    signals = []
    score = 0

    if not source:
        return {
            "score": 0,
            "verdict": "No source provided",
            "verdict_level": "bad",
            "suggested_status": "unverified",
            "summary": (
                "Enter a document title, office record, URL, or file reference "
                "before running the source check."
            ),
            "signals": [],
            "is_url": False,
            "domain": "",
        }

    placeholder_hits = _hits(lower, PLACEHOLDER_WORDS)
    critical = bool(placeholder_hits)
    if placeholder_hits:
        score -= 55
        _add(
            signals, "bad", "Placeholder or fictional wording",
            "The reference contains “" + "”, “".join(placeholder_hits) + "”. "
            "Demo or fictional evidence cannot be verified.",
        )

    url_match = re.search(r"https?://[^\s]+", source, re.IGNORECASE)
    is_url = bool(url_match)
    domain = ""
    if url_match:
        parsed = urlparse(url_match.group(0))
        domain = (parsed.netloc or "").lower().removeprefix("www.")
        if url_match.group(0).lower().startswith("https://"):
            score += 10
            _add(signals, "good", "Secure link", "The reference uses HTTPS.")
        else:
            score -= 5
            _add(signals, "warn", "Insecure link", "The reference uses HTTP instead of HTTPS.")
        if domain in TRUSTED_DOMAINS:
            score += 45
            _add(signals, "good", "Recognised domain",
                 f"{domain} is on the trusted-source list.")
        elif domain.endswith(OFFICIAL_SUFFIXES):
            score += 35
            _add(signals, "good", "Official domain",
                 f"{domain} ends with an official government or education suffix.")
        else:
            score += 12
            _add(signals, "warn", "Unrecognised domain",
                 f"{domain or 'This domain'} is not on the trusted-source list; "
                 "check it manually.")
    else:
        _add(signals, "warn", "No direct link",
             "This is a text reference, so it should name a specific document or office.")

    document_hits = _hits(lower, DOCUMENT_WORDS)
    if document_hits:
        score += 20
        _add(signals, "good", "Document reference",
             "Mentions " + ", ".join(document_hits[:4]) + ".")
    else:
        _add(signals, "warn", "No document named",
             "The reference does not name a report, record, certificate, or similar document.")

    office_hits = _hits(lower, OFFICE_WORDS)
    if office_hits:
        score += 15
        _add(signals, "good", "Named office or body",
             "Mentions " + ", ".join(office_hits[:4]) + ".")
    else:
        _add(signals, "warn", "No office named",
             "The reference does not name the office, committee, or body that issued it.")

    if re.search(r"\b(19|20)\d{2}\b", source):
        score += 8
        _add(signals, "good", "Dated reference", "Includes a year, which helps locate the record.")
    else:
        _add(signals, "warn", "No date", "Adding the date or school year makes the source easier to check.")

    if re.search(r"(?:no\.?|ref(?:erence)?|id|control)\s*[:#-]?\s*[a-z0-9-]{3,}", lower):
        score += 8
        _add(signals, "good", "Reference number", "Includes a document or reference number.")

    if len(source.split()) >= 3:
        score += 6
        _add(signals, "good", "Specific description",
             "The reference is more than a single vague word.")

    claim_words = _words(claim)
    source_words = _words(source)
    overlap = claim_words & source_words
    if len(overlap) >= 2:
        score += 10
        _add(signals, "good", "Matches the claim",
             "Shares key terms with the explanation: " + ", ".join(sorted(overlap)[:5]) + ".")
    elif claim_words:
        _add(signals, "warn", "Little claim overlap",
             "The source shares few key terms with the explanation; confirm it supports the claim.")

    vague_hits = _hits(lower, VAGUE_WORDS)
    if vague_hits:
        score -= 20
        _add(signals, "warn", "Vague wording",
             "Contains “" + "”, “".join(vague_hits) + "”, which weakens the reference.")

    social_hits = _hits(lower, SOCIAL_WORDS)
    if social_hits:
        score -= 25
        _add(signals, "warn", "Informal or unverifiable source",
             "Contains “" + "”, “".join(social_hits) + "”. Prefer an official document or office record.")

    score = max(0, min(100, score))

    if critical:
        verdict, level = "Placeholder or fictional source", "bad"
        suggested = "unverified"
    elif score >= 70:
        verdict, level = "Looks verifiable", "good"
        suggested = "verified"
    elif score >= 45:
        verdict, level = "Partially checkable", "warn"
        suggested = "unverified"
    else:
        verdict, level = "Weak or vague source", "bad"
        suggested = "unverified"

    summary = (
        "This rule-based check reviews the reference text only; it does not fetch "
        "the web or prove that the document exists. Review the original before "
        "marking it verified."
    )
    return {
        "score": score,
        "verdict": verdict,
        "verdict_level": level,
        "suggested_status": suggested,
        "summary": summary,
        "signals": signals,
        "is_url": is_url,
        "domain": domain,
    }


# Friendly alias for callers that prefer a verb-first name.
verify = verify_source
