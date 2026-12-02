import re

from nlp.llm_source_review import rule_only_details
from nlp.source_verifier import verify_source

ACTION_WORDS = (
    "led", "managed", "organized", "organised", "coordinated", "created",
    "built", "implemented", "delivered", "published", "hosted", "trained",
    "mentored", "supervised", "facilitated", "launched", "completed", "ran",
    "established", "founded", "represented", "negotiated", "volunteered",
    "tutored", "conducted", "produced", "maintained", "resolved",
)
OUTCOME_WORDS = (
    "result", "results", "outcome", "outcomes", "improved", "increased",
    "reduced", "saved", "achieved", "successful", "success", "deficit",
    "turnout", "participants", "beneficiaries", "award", "awards", "honor",
    "honours", "cum laude", "dean's list", "won", "ranked", "recognized",
    "recognised", "certified", "graduated",
)
ROLE_WORDS = (
    "office", "adviser", "advisor", "dean", "committee", "council",
    "department", "registrar", "faculty", "administration", "university",
    "college", "chair", "chairperson", "president", "officer", "captain",
    "treasurer", "secretary", "coordinator", "manager", "supervisor",
)
OPINION_WORDS = (
    "good", "great", "excellent", "hardworking", "hard-working", "passionate",
    "trustworthy", "friendly", "kind", "nice", "popular", "best", "amazing",
    "helpful", "dedicated", "reliable", "strong", "better", "able",
)

CRITERION_KEYWORDS = {
    "Integrity": (
        "integrity", "honest", "honesty", "ethics", "ethical", "transparent",
        "transparency", "audit", "audited", "liquidation", "liquidated",
        "disclose", "disclosed", "disclosure", "conflict of interest",
        "good standing", "clearance", "disciplinary", "compliance", "compliant",
        "receipt", "receipts",
    ),
    "Competence": (
        "competence", "competent", "skill", "skills", "expertise", "trained",
        "training", "certified", "certificate", "degree", "gpa", "honors",
        "honours", "award", "managed", "budget", "project", "delivered",
        "implemented", "coordinated", "technical", "experience", "portfolio",
    ),
    "Leadership Ability": (
        "led", "lead", "leader", "leadership", "captain", "chair", "chairperson",
        "president", "officer", "coordinated", "organized", "organised", "team",
        "committee", "mentor", "supervised", "managed", "volunteers", "initiative",
    ),
    "Public Service Record": (
        "volunteer", "volunteering", "outreach", "community", "service", "served",
        "program", "programme", "beneficiaries", "tutoring", "clean-up", "cleanup",
        "donation", "advocacy", "hours", "clinic", "feeding", "literacy",
    ),
    "Accountability": (
        "accountable", "accountability", "report", "reported", "reporting",
        "liquidation", "liquidated", "audit", "audited", "receipt", "receipts",
        "published", "transparent", "disclosed", "minutes", "response",
        "explained", "responsible", "public update", "monthly update",
    ),
    "Communication Skills": (
        "communication", "communicate", "speech", "spoke", "speaker", "debate",
        "forum", "podcast", "article", "published", "presentation", "workshop",
        "listened", "feedback", "hosted", "emcee", "writer", "writing",
        "consultation", "public speaking",
    ),
    "Policy and Vision": (
        "policy", "platform", "plan", "vision", "timeline", "budget", "cost",
        "feasibility", "implementation", "monitoring", "goal", "target",
        "proposal", "position paper", "strategy", "program", "programme",
    ),
}

GENERIC_KEYWORDS = (
    "report", "record", "certificate", "minutes", "audit", "budget", "project",
    "program", "programme", "office", "committee", "award", "training",
    "volunteer", "activity", "survey", "evaluation", "policy", "plan",
)


def _has_word(text, word):
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def _hits(text, words):
    return sorted({word for word in words if _has_word(text, word)})


def _signal(signals, level, label, detail):
    signals.append({"level": level, "label": label, "detail": detail})


def _word_count(text):
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.,/%-]*", text))


def _detail_score(explanation):
    """Score how specific and useful the explanation is (0-100)."""
    text = explanation.lower()
    words = _word_count(explanation)
    score = 0
    signals = []

    if words >= 25:
        score += 30
        _signal(signals, "good", "Detailed explanation",
                f"The explanation is {words} words long and gives context.")
    elif words >= 15:
        score += 24
        _signal(signals, "good", "Explained clearly",
                f"The explanation is {words} words long.")
    elif words >= 8:
        score += 16
        _signal(signals, "warn", "Brief explanation",
                "Add a little more context: what was done, when, and with what result.")
    elif words >= 4:
        score += 8
        _signal(signals, "warn", "Very brief explanation",
                "A short phrase is not enough to justify a high score.")
    elif words:
        score += 2
        _signal(signals, "bad", "Too short",
                "Add a factual sentence before relying on this score.")

    if re.search(r"\b\d[\d,.]*\b|%|percent|php|₱", text):
        score += 20
        _signal(signals, "good", "Numbers or amounts",
                "The explanation includes a measurable detail.")

    action_hits = _hits(text, ACTION_WORDS)
    if action_hits:
        score += min(30, 10 * len(action_hits))
        _signal(signals, "good", "Actions described",
                "Mentions " + ", ".join(action_hits[:4]) + ".")

    outcome_hits = _hits(text, OUTCOME_WORDS)
    if outcome_hits:
        score += min(24, 8 * len(outcome_hits))
        _signal(signals, "good", "Outcomes described",
                "Mentions " + ", ".join(outcome_hits[:4]) + ".")

    role_hits = _hits(text, ROLE_WORDS)
    if role_hits:
        score += 8
        _signal(signals, "good", "Named role or office",
                "Mentions " + ", ".join(role_hits[:4]) + ".")

    if re.search(r"\b(19|20)\d{2}\b", text):
        score += 5
        _signal(signals, "good", "Dated activity",
                "The explanation includes a year.")

    opinion_hits = _hits(text, OPINION_WORDS)
    if opinion_hits and not action_hits and not re.search(r"\b\d[\d,.]*\b", text):
        score -= 15
        _signal(signals, "warn", "Opinion without facts",
                "Words such as “" + "”, “".join(opinion_hits[:3]) +
                "” need a documented fact beside them.")

    return max(0, min(100, score)), signals


def _relevance_score(criterion_name, text):
    """Score whether the evidence text is relevant to a specific criterion."""
    keywords = CRITERION_KEYWORDS.get(criterion_name)
    if not keywords:
        keywords = GENERIC_KEYWORDS
    hits = _hits(text.lower(), keywords)
    if not hits:
        return 20, []
    score = min(100, 20 + 25 * len(hits))
    return score, hits


def _score_label(score):
    if score >= 9:
        return "Excellent, well-documented evidence", "good"
    if score >= 7:
        return "Strong evidence", "good"
    if score >= 4:
        return "Partial evidence", "warn"
    return "Weak evidence", "bad"


def suggest_score(criterion_name, explanation, source):
    """Suggest a 1-10 score from the explanation and evidence source."""
    criterion_name = (criterion_name or "").strip()
    explanation = (explanation or "").strip()
    source = (source or "").strip()
    combined = " ".join(part for part in (explanation, source) if part)

    source_result = rule_only_details(verify_source(source, explanation))
    source_quality = source_result["score"]

    detail_quality, signals = _detail_score(explanation)
    relevance_quality, relevance_hits = _relevance_score(criterion_name, combined)

    if relevance_hits:
        _signal(signals, "good", "Relevant to this criterion",
                "Mentions " + ", ".join(relevance_hits[:5]) + ".")
    elif combined:
        _signal(signals, "warn", "Limited criterion wording",
                "The text does not mention ideas usually tied to this criterion. "
                "Check that the evidence actually supports it.")

    fraction = (
        0.40 * (source_quality / 100)
        + 0.45 * (detail_quality / 100)
        + 0.15 * (relevance_quality / 100)
    )
    score = 1 + (9 * fraction)

    # Honest limits: a score cannot outrun the evidence that supports it.
    if not explanation and not source:
        score = 1
    elif not source:
        score = min(score, 5)
        _signal(signals, "warn", "No evidence source",
                "The score is capped at 5 until a document, office record, or URL is added.")
    if not explanation:
        score = min(score, 6)
        _signal(signals, "warn", "No documented reason",
                "The score is capped at 6 until the evidence is described.")
    if source and source_result["verdict_level"] == "bad":
        score = min(score, 6)
        _signal(signals, "warn", "Weak source",
                "The source looks vague, informal, or fictional, so the score is capped at 6.")
    if _word_count(explanation) < 4:
        score = min(score, 4)

    score = max(1, min(10, int(round(score))))
    label, level = _score_label(score)

    if not combined:
        confidence = "low"
    elif explanation and source and source_quality >= 45 and detail_quality >= 40:
        confidence = "high"
    elif explanation and source:
        confidence = "medium"
    else:
        confidence = "low"

    factors = [
        {
            "label": "Source quality",
            "value": source_quality,
            "detail": source_result["verdict"] if source else "No source provided",
        },
        {
            "label": "Evidence detail",
            "value": detail_quality,
            "detail": "Actions, numbers, dates and outcomes in the explanation",
        },
        {
            "label": "Criterion relevance",
            "value": relevance_quality,
            "detail": (
                "Matches " + ", ".join(relevance_hits[:4])
                if relevance_hits
                else "No strong criterion wording found"
            ),
        },
    ]

    return {
        "score": score,
        "label": label,
        "label_level": level,
        "confidence": confidence,
        "summary": (
            f"Suggested {score}/10 from the evidence text. This is a starting point — "
            "review the original document and adjust the score if needed."
        ),
        "factors": factors,
        "signals": signals,
        "source_check": source_result,
    }
