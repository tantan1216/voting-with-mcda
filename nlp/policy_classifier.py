"""Rule-based policy-topic suggestions for administrator-entered statements.

The classifier is intentionally transparent: each policy category has a small
vocabulary of related words. A category is suggested when at least one of its
words appears. Categories discussed in more sentences are ranked higher; ties
are broken by where the topic first appears, so a sentence that lists topics in
order keeps that order in the suggestions.
"""
from nlp.text_processor import (clean_text, extract_keywords, split_sentences,
                                tokenize)

POLICY_CATEGORIES = [
    "Student Welfare",
    "Education and Academic Support",
    "Campus Facilities",
    "Student Representation",
    "Transparency",
    "Environmental Sustainability",
    "Student Activities",
]

POLICY_KEYWORDS = {
    "Student Welfare": {
        "welfare", "health", "healthy", "mental", "counselling", "counseling",
        "wellness", "wellbeing", "well-being", "financial", "aid", "scholarship",
        "scholarships", "food", "hunger", "medical", "clinic", "support",
        "stress", "disability", "disabled", "housing", "dorm", "dormitory",
        "insurance", "safety", "harassment", "inclusive", "inclusion",
    },
    "Education and Academic Support": {
        "education", "educational", "academic", "academics", "tutor", "tutors",
        "tutoring", "learning", "course", "courses", "curriculum", "exam",
        "exams", "grade", "grades", "research", "teaching", "teacher", "faculty",
        "study", "studying", "resources", "advising", "mentoring", "mentorship",
        "lecture", "lectures", "syllabus",
    },
    "Campus Facilities": {
        "facility", "facilities", "campus", "wifi", "internet", "classroom",
        "classrooms", "building", "buildings", "infrastructure", "repair",
        "repairs", "maintenance", "laboratory", "laboratories", "lab", "labs",
        "computer", "computers", "library", "libraries", "space", "spaces",
        "parking", "lighting", "sanitation", "canteen", "cafeteria", "water",
        "electricity", "aircon", "airconditioning", "comfort", "room",
    },
    "Student Representation": {
        "representation", "representative", "representatives", "voice", "council",
        "committee", "committees", "feedback", "consultation", "participate",
        "participation", "governance", "meeting", "meetings", "decision",
        "decision-making", "advocacy", "advocate", "student government",
        "studentgov", "election", "policy", "policies", "petition",
    },
    "Transparency": {
        "transparency", "transparent", "accountability", "accountable", "report",
        "reports", "reporting", "publish", "publishing", "published", "disclosure",
        "disclose", "open", "openness", "budget", "budgets", "fund", "funds",
        "funding", "audit", "corruption", "expenditure", "expenses", "public",
        "records", "minutes", "receipts",
    },
    "Environmental Sustainability": {
        "environment", "environmental", "sustainability", "sustainable", "green",
        "recycling", "recycle", "waste", "climate", "energy", "carbon", "plastic",
        "plastics", "tree", "trees", "solar", "pollution", "conservation",
        "renewable", "compost", "emissions",
    },
    "Student Activities": {
        "activity", "activities", "club", "clubs", "organization", "organizations",
        "organisation", "organisations", "event", "events", "sports", "sport",
        "culture", "cultural", "arts", "art", "intramurals", "festival",
        "festivals", "recreation", "org", "orgs", "competition", "competitions",
        "workshop", "workshops", "performance", "performances",
    },
}

# Some ideas are clearer as phrases than as individual words.
POLICY_PHRASES = {
    "Student Welfare": ("student welfare", "mental health", "financial aid", "student support"),
    "Education and Academic Support": (
        "academic support", "peer tutoring", "study group", "learning resource",
    ),
    "Campus Facilities": ("campus facilities", "study space", "computer lab", "wi fi"),
    "Student Representation": (
        "student representation", "student voice", "student council", "student government",
    ),
    "Transparency": ("public report", "fund report", "open meeting", "open budget"),
    "Environmental Sustainability": (
        "climate change", "waste reduction", "green campus", "renewable energy",
    ),
    "Student Activities": ("student activities", "student events", "sports funding", "club funding"),
}


def _signals(text):
    """Return per-category sentence hits, keyword hits and first token index."""
    cleaned = clean_text(text)
    tokens = cleaned.split()
    token_positions = {}
    for index, token in enumerate(tokens):
        token_positions.setdefault(token, index)

    sentences = [clean_text(sentence) for sentence in split_sentences(text)]
    sentences = [sentence for sentence in sentences if sentence] or ([cleaned] if cleaned else [])

    results = {}
    for order, category in enumerate(POLICY_CATEGORIES):
        words = POLICY_KEYWORDS[category]
        phrase_list = POLICY_PHRASES.get(category, ())

        first_index = None
        keyword_hits = 0
        for index, token in enumerate(tokens):
            if token in words:
                keyword_hits += 1
                if first_index is None:
                    first_index = index

        for phrase in phrase_list:
            position = cleaned.find(phrase)
            if position >= 0:
                keyword_hits += 1
                token_index = len(cleaned[:position].split())
                if first_index is None or token_index < first_index:
                    first_index = token_index

        sentence_hits = 0
        for sentence in sentences:
            sentence_tokens = set(sentence.split())
            if sentence_tokens & words:
                sentence_hits += 1
                continue
            if any(phrase in sentence for phrase in phrase_list):
                sentence_hits += 1

        if keyword_hits:
            results[category] = {
                "name": category,
                "keywords": keyword_hits,
                "sentences": sentence_hits,
                "first_index": first_index if first_index is not None else len(tokens),
                "order": order,
            }
    return results


def classify_with_scores(text):
    """Return matching policy categories with transparent relevance signals."""
    matches = list(_signals(text).values())
    matches.sort(key=lambda item: (-item["sentences"], item["first_index"], item["order"]))
    return matches


def classify_text(text):
    """Return suggested policy-category names (most relevant first)."""
    return [item["name"] for item in classify_with_scores(text)]


# Friendly aliases: the rest of the app and small scripts can use whichever reads best.
def classify(text):
    return classify_text(text)


def classify_policies(text):
    return classify_text(text)


def classify_policy_text(text):
    return classify_text(text)


def suggest_policy_categories(text):
    return classify_text(text)


def suggest(text):
    return classify_text(text)


def classify_policy(text):
    return classify_text(text)


def suggest_categories(text):
    return classify_text(text)


def extract_policy_categories(text):
    return classify_text(text)


def suggestion_payload(text):
    """A JSON-friendly result for the administrator suggestion tool."""
    cleaned = clean_text(text)
    return {
        "cleaned_text": cleaned,
        "keywords": extract_keywords(text),
        "matches": classify_with_scores(text),
        "categories": classify_text(text),
    }


def describe(text):
    """A short human-readable summary for a plain HTML response."""
    categories = classify_text(text)
    keywords = extract_keywords(text, limit=6)
    if not categories:
        return "No policy topics were detected. Try adding a sentence about a specific student issue."
    topics = ", ".join(categories)
    if keywords:
        return f"Suggested policy topics: {topics}. Key words: {', '.join(keywords)}."
    return f"Suggested policy topics: {topics}."


__all__ = [
    "POLICY_CATEGORIES",
    "POLICY_KEYWORDS",
    "classify",
    "classify_policies",
    "classify_policy",
    "classify_policy_text",
    "classify_text",
    "classify_with_scores",
    "describe",
    "extract_policy_categories",
    "suggest",
    "suggest_categories",
    "suggest_policy_categories",
    "suggestion_payload",
    "tokenize",
]
